"""Stand-alone offline metadata writer.

Legge i file ``.m4a`` da una cartella, cerca la corrispondente risposta Apple
Music salvata come file ``.har`` in una cartella dedicata, estrae i metadati e
li scrive nei tag M4A **senza effettuare chiamate di rete**.

Convenzione file (opzione B):

    input_dir/Canzone.m4a
    har_dir/Canzone.m4a.har   (oppure har_dir/Canzone.har)

Il match tra canzone e risposta avviene per nome file, non per titolo, così
non si rischia di abbinare il JSON sbagliato a brani con titoli simili.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
from pathlib import Path
from typing import Optional

from bot.models.file_manager import SongFileManager
from bot.models.song import Song
from bot.models.song_meta import SongMeta
from bot.models.tag_writer import SongMetaWriter
from bot.matching.text_cleaner import TextCleaner

logger = logging.getLogger("bot.tools.metadata_offline")


# ---------------------------------------------------------------------------
# HAR parsing
# ---------------------------------------------------------------------------

def _extract_apple_music_json(har_path: str) -> Optional[dict]:
    """Estrae il corpo JSON della risposta da un file ``.har``.

    Cerca tra le ``log.entries`` la prima risposta HTTP 200 con
    ``content.mimeType`` contenente ``json`` e ne parsifica il ``content.text``.
    Se la struttura del tuo .har differisce, adatta qui l'estrazione.
    """
    try:
        with open(har_path, encoding="utf-8") as f:
            har = json.load(f)
    except Exception as exc:
        logger.warning(f"Impossibile leggere HAR {har_path}: {exc}")
        return None

    entries = har.get("log", {}).get("entries", [])
    for entry in entries:
        response = entry.get("response", {})
        if response.get("status") != 200:
            continue
        content = response.get("content", {})
        mime = content.get("mimeType", "")
        if "json" not in mime.lower():
            continue
        text = content.get("text", "")
        if not text:
            continue
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            continue

    logger.warning(f"Nessuna risposta JSON valida trovata in {har_path}")
    return None


# ---------------------------------------------------------------------------
# Mapping Apple Music Catalog -> campi SongMeta
# ---------------------------------------------------------------------------

def _map_apple_music_to_meta(raw: dict, default_title: str = "", default_artist: str = "") -> dict:
    """Traduce la risposta Apple Music Catalog in campi compatibili con ``SongMeta``.

    Il JSON atteso ha la struttura:

        {
          "data": [{
            "id": "...",
            "attributes": {
              "name": "...",
              "artistName": "...",
              "albumName": "...",
              "albumArtistName": "...",
              "trackNumber": 1,
              "discNumber": 1,
              "durationInMillis": 189739,
              "isrc": "...",
              "releaseDate": "2026-11-20",
              "genreNames": ["Soundtrack"],
              "composerName": "...",
              "artwork": {"url": "...{w}x{h}bb.{f}..."},
              "previews": [{"url": "..."}]
            },
            "relationships": {
              "albums": {"data": [{"id": "..."}]},
              "artists": {"data": [{"id": "..."}]}
            }
          }]
        }
    """
    data = raw.get("data", [])
    if not data:
        return {}

    song_obj = data[0]
    attrs = song_obj.get("attributes", {}) or {}

    # Artwork: sostituisci placeholder dimensioni
    cover_url = ""
    artwork = attrs.get("artwork", {}) or {}
    artwork_url = artwork.get("url", "")
    if artwork_url:
        cover_url = re.sub(r"\{w\}", "3000", artwork_url)
        cover_url = re.sub(r"\{h\}", "3000", cover_url)
        cover_url = re.sub(r"\{f\}", "jpg", cover_url)

    release_date = attrs.get("releaseDate", "") or ""
    year = release_date[:4] if release_date else ""

    genre_names = attrs.get("genreNames", []) or []
    genre = genre_names[0] if genre_names else ""

    # ID da relazioni
    itunes_track_id = str(song_obj.get("id", "") or "")
    rel = song_obj.get("relationships", {}) or {}
    albums_rel = rel.get("albums", {}).get("data", []) or []
    artists_rel = rel.get("artists", {}).get("data", []) or []
    itunes_collection_id = str(albums_rel[0].get("id", "") or "") if albums_rel else ""
    itunes_artist_id = str(artists_rel[0].get("id", "") or "") if artists_rel else ""

    # Previews
    previews = attrs.get("previews", []) or []
    preview_url = previews[0].get("url", "") if previews else ""

    duration_raw = attrs.get("durationInMillis")
    duration_ms = int(duration_raw) if duration_raw else None

    return {
        "title":            attrs.get("name", "") or default_title,
        "artist":           attrs.get("artistName", "") or default_artist,
        "album":            attrs.get("albumName", "") or "",
        "album_artist":     attrs.get("albumArtistName", "") or "",
        "track_number":     int(attrs.get("trackNumber") or 0),
        "disc_number":      int(attrs.get("discNumber") or 0),
        "duration_ms":      duration_ms,
        "isrc":             attrs.get("isrc", "") or "",
        "year":             year,
        "release_date":     release_date,
        "genre":            genre,
        "composer":         attrs.get("composerName", "") or "",
        "cover_url":        cover_url,
        "preview_url":      preview_url,
        "itunes_track_id":      itunes_track_id,
        "itunes_collection_id": itunes_collection_id,
        "itunes_artist_id":     itunes_artist_id,
        # Campi non presenti nella risposta HAR: lasciati vuoti / default
        "explicit":         False,
        "compilation":      True,   # <-- VINCOLO: sempre True
        "media_type":       1,
        "matched":          bool(itunes_track_id),
    }


# ---------------------------------------------------------------------------
# Seed minimale dal nome file
# ---------------------------------------------------------------------------

def _build_seed_from_filename(filename: str) -> dict:
    """Costruisce un seed minimo dal nome file .m4a (senza estensione).

    Serve come fallback per campi che il provider HAR non riporta.
    """
    name = Path(filename).stem
    if " - " in name:
        artist, title = name.split(" - ", 1)
    else:
        artist, title = "", name
    return {
        "title":             title.strip(),
        "artist":            artist.strip(),
        "_raw_artist_full":  artist.strip(),
        "_playlist_title":   "",
        "_playlist_id":      "",
        "is_ytmusic":        False,
        "trusted_metadata":  False,
    }


# ---------------------------------------------------------------------------
# Elaborazione directory
# ---------------------------------------------------------------------------

def process_directory(
    input_dir: str,
    har_dir: str,
    output_dir: str,
    dry_run: bool = False,
    rename: bool = False,
) -> int:
    """Elabora tutti i file .m4a in ``input_dir`` usando gli .har in ``har_dir``."""
    input_path = Path(input_dir)
    har_path = Path(har_dir)

    if not input_path.is_dir():
        logger.error(f"Input directory non trovata: {input_dir}")
        return 2

    m4a_files = sorted([p for p in input_path.iterdir() if p.suffix.lower() == ".m4a"])
    if not m4a_files:
        logger.warning(f"Nessun file .m4a trovato in {input_dir}")
        return 0

    logger.info(f"Trovati {len(m4a_files)} file .m4a da elaborare.")

    processed = 0
    skipped = 0

    for m4a in m4a_files:
        m4a_name = m4a.name

        # Convenzione B: har_json/Canzone.m4a.har (fallback: har_json/Canzone.har)
        har_file = har_path / f"{m4a_name}.har"
        if not har_file.exists():
            har_file = har_path / f"{m4a.stem}.har"

        if not har_file.exists():
            logger.warning(f"Nessun file .har per {m4a_name}, salto.")
            skipped += 1
            continue

        raw = _extract_apple_music_json(str(har_file))
        if raw is None:
            skipped += 1
            continue

        mapped = _map_apple_music_to_meta(raw)

        # Seed da nome file (fallback) poi dati HAR (prevalgono)
        seed = _build_seed_from_filename(m4a_name)

        song = Song(video_id=m4a.stem)
        song.path_original = str(m4a)
        song.set_path(str(m4a))
        song.raw = {**seed}

        song.meta.apply(seed)
        song.meta.apply(mapped, overwrite_keys=set(mapped.keys()))

        # VINCOLO OBBLIGATORIO: compilation sempre True
        song.meta.compilation = True

        # Sort name (se non già presenti)
        if not song.meta.sort_title:
            song.meta.sort_title = Song.build_sort_name(song.meta.title)
        if not song.meta.sort_artist:
            primary = TextCleaner.primary_artist(song.meta.artist) or song.meta.artist
            song.meta.sort_artist = Song.build_sort_name(primary)
        if not song.meta.sort_album:
            song.meta.sort_album = Song.build_sort_name(song.meta.album)
        if not song.meta.sort_album_artist:
            song.meta.sort_album_artist = Song.build_sort_name(song.meta.album_artist)

        song.matched = bool(song.meta.itunes_track_id or song.meta.isrc)

        if dry_run:
            logger.info(
                f"[DRY-RUN] {m4a_name}: '{song.meta.title}' - '{song.meta.artist}' "
                f"(album: '{song.meta.album}', compilation={song.meta.compilation})"
            )
            processed += 1
            continue

        # Scrittura tag M4A (offline: nessuna cover da scaricare)
        try:
            SongMetaWriter.write(
                path=song.path_current,
                meta=song.meta,
                cover_bytes=None,
                cover_url=song.meta.cover_url or None,
            )
        except Exception as exc:
            logger.error(f"Scrittura tag fallita per {m4a_name}: {exc}")
            song.mark_error(str(exc))
            skipped += 1
            continue

        # Rename opzionale
        final_path = song.path_current
        if rename:
            try:
                rename_meta = song.meta.to_dict()
                final_path = SongFileManager.rename_file(
                    song.path_current, rename_meta, output_dir
                )
            except Exception as exc:
                logger.warning(f"Rename fallito per {m4a_name}: {exc}")
                final_path = song.path_current

        song.finalize_path(final_path)
        song.meta.dump_meta(logger)
        logger.info(f"Completato: {m4a_name} -> {os.path.basename(final_path)}")
        processed += 1

    logger.info(
        f"Elaborazione terminata: {processed} completate, {skipped} saltate/fallite su {len(m4a_files)} totali."
    )
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m bot.tools.metadata_offline",
        description=(
            "Scrive tag M4A offline da risposte Apple Music salvate come .har, "
            "senza effettuare chiamate di rete."
        ),
    )
    parser.add_argument(
        "--input-dir", default="itunes_gta",
        help="cartella contenente i file .m4a (default: itunes_gta)",
    )
    parser.add_argument(
        "--har-dir", default="itunes_gta/har_json",
        help="cartella contenente i file .har (convenzione B: default itunes_gta/har_json)",
    )
    parser.add_argument(
        "--output-dir", default="",
        help="cartella destinazione file rinominati (default: uguale a --input-dir)",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="simula senza scrivere tag né rinominare file",
    )
    parser.add_argument(
        "--rename", action="store_true",
        help="rinomina i file in base ai metadati estratti dal .har",
    )
    parser.add_argument(
        "-d", "--debug", action="store_true",
        help="log a livello DEBUG",
    )

    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    output_dir = args.output_dir or args.input_dir

    return process_directory(
        input_dir=args.input_dir,
        har_dir=args.har_dir,
        output_dir=output_dir,
        dry_run=args.dry_run,
        rename=args.rename,
    )


if __name__ == "__main__":
    sys.exit(main())
