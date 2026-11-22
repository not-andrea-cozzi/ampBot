#!/usr/bin/env python3
# var.py
# -*- coding: utf-8 -*-
"""Pipeline download + tagging per album Various Artists.

Uso:
    python var.py <ytmusic_url> --collection-id 6812476961
    python var.py <ytmusic_url> --collection-id 6812476961 --force-various
    python var.py <ytmusic_url> --collection-id 6812476961 --no-enrich
    python var.py <ytmusic_url> --collection-id 6812476961 --dry-run

La pipeline:
1. carica l'album e le tracce dal DB locale (read-only, nessuna scrittura);
2. scarica l'album/playlist YouTube Music con il Downloader esistente;
3. mappa ogni traccia scaricata alla traccia DB (track_number, posizione, titolo);
4. applica i metadati DB a Song.meta (artista di traccia, album, numerazione, ISRC,
   copertina, copyright, label, UPC, ...);
5. forza aART = "Various Artists" e cpil = True solo se il DB dice che l'album
   artist e' Various Artists (oppure con --force-various);
6. arricchisce con la pipeline esistente solo i campi mancanti (genre/year/cover),
   senza scrivere sul DB;
7. scrive i tag e rinomina il file con il SongProcessor della pipeline esistente
   (stessa cascata copertine, stesso naming).

Le tracce Apple Music devono essere gia' presenti nel database: var.py non
importa nulla da Apple Music e non fa scraping.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from bot.config.loader import AppConfig, ConfigLoader
from bot.config.logging_setup import LoggerSetup
from bot.database.services.album import AlbumService
from bot.events import EventSink, Stage
from bot.matching.best_match import strip_parenthetical
from bot.matching.patterns import MusicPatterns
from bot.matching.text_cleaner import TextCleaner
from bot.models.song import Song
from bot.models.song_meta import SongMeta
from bot.models.tag_writer import SongMetaWriter
from bot.orchestrator import BotOrchestrator, RunResources, SongPipelineFactory


# ---------------------------------------------------------------------------
# Snapshot read-only dell'album e delle tracce dal DB
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class DbTrack:
    track_id: int
    artist_id: Optional[int]
    artist_name: str
    track_name: str
    collection_artist_name: str
    track_number: int
    disc_number: int
    disc_count: int
    isrc: str
    composer_name: str
    preview_url: str
    artwork_url: str
    track_explicitness: str
    content_advisory_rating: str
    track_time_millis: Optional[int]
    has_lyrics: Optional[bool]
    amp_metadata: dict


@dataclass(frozen=True)
class DbAlbum:
    collection_id: int
    artist_name: str
    collection_name: str
    collection_explicitness: str
    track_count: int
    country: str
    release_date: Optional[datetime]
    primary_genre_name: str
    copyright: str
    record_label: str
    upc: str
    is_compilation: Optional[bool]
    is_single: Optional[bool]
    amp_metadata: dict
    tracks: tuple[DbTrack, ...]
    total_discs: int
    is_various: bool


def _clean(value: object) -> str:
    return str(value).strip() if value is not None else ""


async def _load_album(session: AsyncSession, collection_id: int) -> DbAlbum:
    """Legge album + tracce dal DB senza scrivere nulla."""
    album = await AlbumService.get(session, collection_id, with_tracks=True)
    if album is None:
        raise SystemExit(
            f"Album collection_id={collection_id} non trovato nel database."
        )

    orm_tracks = sorted(
        album.tracks or [],
        key=lambda t: (t.disc_number or 1, t.track_number or 0),
    )
    if not orm_tracks:
        raise SystemExit(
            f"Album collection_id={collection_id} presente, ma senza tracce nel database."
        )

    tracks = tuple(
        DbTrack(
            track_id=int(t.track_id),
            artist_id=t.artist_id,
            artist_name=_clean(t.artist_name),
            track_name=_clean(t.track_name),
            collection_artist_name=_clean(t.collection_artist_name),
            track_number=int(t.track_number or 0),
            disc_number=int(t.disc_number or 1),
            disc_count=int(t.disc_count or 1),
            isrc=_clean(t.isrc),
            composer_name=_clean(t.composer_name),
            preview_url=_clean(t.preview_url),
            artwork_url=_clean(t.artwork_url),
            track_explicitness=_clean(t.track_explicitness),
            content_advisory_rating=_clean(t.content_advisory_rating),
            track_time_millis=t.track_time_millis,
            has_lyrics=t.has_lyrics,
            amp_metadata=dict(t.amp_metadata or {}),
        )
        for t in orm_tracks
    )

    artist_name = _clean(album.artist_name)
    is_various = TextCleaner.normalize(artist_name) in MusicPatterns.VARIOUS_ARTISTS
    total_discs = max((t.disc_count for t in tracks), default=1) or 1

    return DbAlbum(
        collection_id=int(album.collection_id),
        artist_name=artist_name,
        collection_name=_clean(album.collection_name),
        collection_explicitness=_clean(album.collection_explicitness),
        track_count=int(album.track_count or len(tracks)),
        country=_clean(album.country),
        release_date=album.release_date,
        primary_genre_name=_clean(album.primary_genre_name),
        copyright=_clean(album.copyright),
        record_label=_clean(album.record_label),
        upc=_clean(album.upc),
        is_compilation=album.is_compilation,
        is_single=album.is_single,
        amp_metadata=dict(album.amp_metadata or {}),
        tracks=tracks,
        total_discs=total_discs,
        is_various=is_various,
    )


# ---------------------------------------------------------------------------
# Mapping tracce scaricate -> tracce DB
# ---------------------------------------------------------------------------

def _title_similarity(song: Song, track: DbTrack) -> float:
    """Similarita' titolo YT vs titolo DB, ignorando le parentesi comuni."""
    raw_title = song.raw.get("title") or song.meta.title or ""
    a_norm = TextCleaner.normalize(raw_title)
    b_norm = TextCleaner.normalize(track.track_name)
    if not a_norm or not b_norm:
        return 0.0

    full = TextCleaner.title_similarity(a_norm, b_norm)
    a_core = TextCleaner.normalize(strip_parenthetical(a_norm))
    b_core = TextCleaner.normalize(strip_parenthetical(b_norm))
    core = (
        TextCleaner.title_similarity(a_core, b_core)
        if a_core and b_core
        else 0.0
    )
    return max(full, core)


def _pick_track(
    song: Song,
    album: DbAlbum,
    used: set[int],
    index: int,
    total_songs: int,
) -> Optional[DbTrack]:
    """Sceglie la traccia DB per una song scaricata.

    Ordine di priorita':
    1. track_number fornito da yt-dlp (se univoco tra le tracce non usate);
    2. posizione nella playlist, se il numero di tracce coincide;
    3. miglior similarita' di titolo tra le tracce non ancora usate.
    """
    # 1) track_number esplicito da yt-dlp / YouTube Music
    raw_tn = song.raw.get("track_number")
    if raw_tn is not None and str(raw_tn).isdigit():
        tn = int(raw_tn)
        candidates = [
            t for t in album.tracks
            if t.track_number == tn and t.track_id not in used
        ]
        if len(candidates) == 1:
            # Guardia minima sul titolo: il numero da solo non basta se la
            # playlist YouTube non segue l'ordine dell'album.
            if _title_similarity(song, candidates[0]) >= 0.30:
                return candidates[0]

    # 2) stessa cardinalita': la posizione nella playlist e' affidabile,
    #    ma la validiamo con il titolo per evitare mapping sbagliati.
    if total_songs == len(album.tracks):
        candidate = album.tracks[index]
        if candidate.track_id not in used and _title_similarity(song, candidate) >= 0.55:
            return candidate

    # 3) fallback: miglior similarita' di titolo
    best: Optional[DbTrack] = None
    best_score = 0.0
    for track in album.tracks:
        if track.track_id in used:
            continue
        score = _title_similarity(song, track)
        if score > best_score:
            best, best_score = track, score

    if best is not None and best_score >= 0.75:
        return best
    return None


def _match_songs(
    songs: Sequence[Song],
    album: DbAlbum,
    logger: logging.Logger,
) -> list[tuple[Song, Optional[DbTrack]]]:
    used: set[int] = set()
    pairs: list[tuple[Song, Optional[DbTrack]]] = []

    for index, song in enumerate(songs):
        track = _pick_track(song, album, used, index, len(songs))
        if track is not None:
            used.add(track.track_id)
        else:
            logger.warning(
                f"[var] Nessuna traccia DB per '{song.raw.get('title') or song.meta.title}' "
                f"(video_id={song.video_id})"
            )
        pairs.append((song, track))

    return pairs


# ---------------------------------------------------------------------------
# Applicazione metadati DB -> SongMeta
# ---------------------------------------------------------------------------

def _date_parts(value: Optional[datetime]) -> tuple[str, str]:
    if value is None:
        return "", ""
    if isinstance(value, datetime):
        return str(value.year), value.strftime("%Y-%m-%d")
    text = str(value)
    year = text[:4] if len(text) >= 4 else ""
    date = text[:10] if len(text) >= 10 else ""
    return year, date


def _apply_db_meta(
    song: Song,
    album: DbAlbum,
    track: DbTrack,
    force_various: bool = False,
) -> None:
    """Sovrascrive Song.meta con i dati autorevoli del DB.

    Non tocca mai l'artista di traccia con "Various Artists": quel valore
    appartiene solo ad album_artist (aART).
    """
    m = song.meta
    force_va = album.is_various or force_various

    # --- Titolo e artista della SINGOLA traccia ---
    m.title = track.track_name or m.title
    track_artist = track.artist_name or ""
    if not track_artist or TextCleaner.normalize(track_artist) in MusicPatterns.VARIOUS_ARTISTS:
        track_artist = m.artist or ""
    if not track_artist or TextCleaner.normalize(track_artist) in MusicPatterns.VARIOUS_ARTISTS:
        track_artist = _clean(song.raw.get("artist"))
    m.artist = track_artist or m.artist
    m.artist_collection = track_artist or m.artist_collection
    m.raw_artist_name = track_artist or m.raw_artist_name

    # --- Album artist e compilation ---
    if force_va:
        m.album_artist = "Various Artists"
        m.compilation = True
        m.amp_is_compilation = True
    else:
        m.album_artist = (
            album.artist_name
            or track.collection_artist_name
            or m.album_artist
        )
        compilation = album.is_compilation
        if compilation is None:
            # DB senza flag esplicito: la compilation si deduce dal
            # collection artist della traccia (es. "Various Artists").
            compilation = (
                TextCleaner.normalize(track.collection_artist_name)
                in MusicPatterns.VARIOUS_ARTISTS
            )
        m.compilation = bool(compilation)
        if album.is_compilation is not None:
            m.amp_is_compilation = bool(album.is_compilation)

    # --- Album e numerazione ---
    m.album = album.collection_name or m.album
    m.track_number = track.track_number or 0
    m.disc_number = track.disc_number or 1
    m.total_tracks = album.track_count or len(album.tracks)
    m.total_discs = album.total_discs

    # --- Data, genere, label, copyright ---
    year, release_date = _date_parts(album.release_date)
    m.year = year or m.year
    m.release_date = release_date or m.release_date
    m.genre = album.primary_genre_name or m.genre
    m.label = album.record_label or m.label
    m.copyright = album.copyright or m.copyright
    m.upc = album.upc or m.upc
    m.country = album.country or m.country

    # --- Copertina e identificativi ---
    m.cover_url = track.artwork_url or m.cover_url
    m.isrc = track.isrc or m.isrc
    m.itunes_track_id = str(track.track_id)
    m.itunes_artist_id = str(track.artist_id or "")
    m.itunes_collection_id = str(album.collection_id)
    m.composer = track.composer_name or m.composer
    m.preview_url = track.preview_url or m.preview_url
    m.duration_ms = track.track_time_millis or m.duration_ms

    # --- Explicit / advisory ---
    advisory = track.content_advisory_rating.strip().lower()
    explicitness = track.track_explicitness.strip().lower()
    m.explicit = advisory == "explicit" or explicitness == "explicit"
    m.content_advisory_rating = track.content_advisory_rating
    m.collection_explicitness = album.collection_explicitness
    m.is_single = album.is_single
    m.media_type = 1

    # --- Crediti AMP (se presenti nella riga traccia) ---
    credits = track.amp_metadata.get("credit-artists")
    if isinstance(credits, dict):
        m.credit_artists = credits
    m.has_lyrics = track.has_lyrics

    # --- Metadati editoriali AMP (non scritti come atomi MP4, ma disponibili) ---
    album_md = album.amp_metadata or {}
    notes = album_md.get("editorialNotes")
    if isinstance(notes, dict):
        m.description = _clean(notes.get("short")) or m.description
        m.editorial_notes = _clean(notes.get("standard")) or m.editorial_notes
    traits = album_md.get("audioTraits")
    if isinstance(traits, list):
        m.amp_audio_traits = [str(t) for t in traits if t]

    # --- Sort fields e stato ---
    m.sort_title = Song.build_sort_name(m.title)
    m.sort_artist = Song.build_sort_name(
        TextCleaner.primary_artist(m.artist) or m.artist
    )
    m.sort_album = Song.build_sort_name(m.album)
    m.sort_album_artist = Song.build_sort_name(m.album_artist)
    m.matched = True
    song.matched = True

    # --- Seed "trusted" per l'eventuale arricchimento remoto ---
    song.raw.update({
        "trusted_metadata": True,
        "title": m.title,
        "artist": m.artist,
        "album": m.album,
        "album_artist": m.album_artist,
        "track_number": m.track_number,
        "disc_number": m.disc_number,
        "total_tracks": m.total_tracks,
        "total_discs": m.total_discs,
        "release_date": m.release_date,
        "release_year": m.year,
        "isrc": m.isrc,
        "thumbnail": m.cover_url,
    })


# ---------------------------------------------------------------------------
# Arricchimento (solo campi mancanti) e scrittura
# ---------------------------------------------------------------------------

def _needs_enrichment(meta: SongMeta) -> bool:
    """True solo se mancano i campi principali che il DB non ha fornito."""
    return not (meta.genre and meta.year and meta.cover_url)


async def _enrich_song(
    song: Song,
    factory: SongPipelineFactory,
    logger: logging.Logger,
) -> None:
    """Esegue la pipeline esistente senza sessione DB (nessuna scrittura)."""
    try:
        await factory.run(song)
    except Exception as exc:
        logger.warning(f"[var] Arricchimento fallito per {song.video_id}: {exc}")


async def _write_song(
    song: Song,
    orchestrator: BotOrchestrator,
    resources: RunResources,
    logger: logging.Logger,
) -> None:
    """Scrive tag e rinomina con il SongProcessor della pipeline esistente.

    Riusare il processor garantisce la stessa cascata di copertine
    (CoverManager, ridimensionamento) e le stesse regole di naming.
    """
    if not song.path_current or not os.path.isfile(song.path_current):
        raise FileNotFoundError(f"File non trovato: {song.path_current!r}")

    processor = orchestrator._make_processor(resources)
    try:
        await processor._write_and_rename(song)
    finally:
        await processor.close()

    if not song.path_final or not os.path.isfile(song.path_final):
        raise RuntimeError(song.error or "scrittura tag/rinomina fallita")
    logger.info(f"[var] Scritto: {os.path.basename(song.path_final)}")


async def _process_pair(
    song: Song,
    track: Optional[DbTrack],
    album: DbAlbum,
    factory: SongPipelineFactory,
    orchestrator: BotOrchestrator,
    resources: RunResources,
    force_various: bool,
    enrich: bool,
    logger: logging.Logger,
    semaphore: asyncio.Semaphore,
) -> bool:
    async with semaphore:
        if track is None:
            orchestrator._emit(song, Stage.WRITE, "error", "nessuna traccia DB")
            return False
        try:
            _apply_db_meta(song, album, track, force_various=force_various)

            if enrich and _needs_enrichment(song.meta):
                logger.info(
                    f"[var] Campi mancanti per '{song.meta.title}', "
                    f"arricchimento remoto..."
                )
                await _enrich_song(song, factory, logger)
                # I provider remoti non devono mai sovrascrivere i dati DB.
                _apply_db_meta(song, album, track, force_various=force_various)

            await _write_song(song, orchestrator, resources, logger)
            orchestrator._emit(song, Stage.WRITE, "done")
            return True
        except Exception as exc:
            logger.error(
                f"[var] Errore su '{song.raw.get('title') or song.video_id}': {exc}",
                exc_info=True,
            )
            orchestrator._emit(song, Stage.WRITE, "error", str(exc))
            return False


# ---------------------------------------------------------------------------
# Esecuzione
# ---------------------------------------------------------------------------

async def _run(
    args: argparse.Namespace,
    config: AppConfig,
    logger: logging.Logger,
    on_event: Optional[EventSink] = None,
) -> int:
    if not config.database.enabled:
        logger.error(
            "DATABASE_URL non impostato: var.py richiede il DB con le tracce Apple Music."
        )
        return 2

    orchestrator = BotOrchestrator(config=config, logger=logger, on_event=on_event)
    await asyncio.to_thread(orchestrator._ensure_dirs)

    resources = await orchestrator._open_resources()
    try:
        if resources.session_factory is None:
            logger.error("DB non disponibile: impossibile caricare l'album.")
            return 2

        async with resources.session_factory() as session:
            album = await _load_album(session, args.collection_id)

        logger.info(
            f"[var] Album DB: '{album.collection_name}' "
            f"({album.collection_id}) — {len(album.tracks)} tracce, "
            f"album artist={album.artist_name!r}, "
            f"is_compilation={album.is_compilation}, "
            f"various={album.is_various}"
        )

        if args.dry_run:
            for track in album.tracks:
                logger.info(
                    f"  {track.disc_number}-{track.track_number:02d} "
                    f"{track.artist_name} — {track.track_name}"
                )
            return 0

        logger.info(f"[var] Download YouTube Music: {args.url}")
        songs = await orchestrator._download_all([args.url])
        if not songs:
            logger.error("Nessun file scaricato da YouTube Music.")
            return 1

        pairs = _match_songs(songs, album, logger)
        matched = sum(1 for _, track in pairs if track is not None)
        logger.info(f"[var] Match DB: {matched}/{len(pairs)} tracce.")

        # Pipeline remota senza sessione DB: usata solo per i campi mancanti.
        factory = SongPipelineFactory(
            config=config,
            logger=logger,
            itunes_http=resources.itunes_http,
            mb_http=resources.mb_http,
            deezer_http=resources.deezer_http,
            session_factory=None,
        )

        semaphore = asyncio.Semaphore(max(1, config.app.tag_workers))
        results = await asyncio.gather(
            *(
                _process_pair(
                    song=song,
                    track=track,
                    album=album,
                    factory=factory,
                    orchestrator=orchestrator,
                    resources=resources,
                    force_various=args.force_various,
                    enrich=not args.no_enrich,
                    logger=logger,
                    semaphore=semaphore,
                )
                for song, track in pairs
            )
        )

        written = sum(1 for result in results if result)
        skipped = len(pairs) - written
        logger.info(
            f"[var] Completato: {written}/{len(pairs)} tracce scritte, "
            f"{skipped} saltate/fallite."
        )

        # Report esplicito delle tracce non mappate sul DB (policy: salta e riporta).
        unmatched = [
            (song.raw.get("title") or song.meta.title or song.video_id, song.video_id)
            for song, track in pairs
            if track is None
        ]
        if unmatched:
            logger.warning(f"[var] Tracce senza corrispondenza nel DB ({len(unmatched)}):")
            for title, video_id in unmatched:
                logger.warning(f"  - {title} (video_id={video_id})")

        return 0 if written else 1

    finally:
        await resources.aclose()
        await asyncio.to_thread(SongMetaWriter.close_cover_client)
        await asyncio.to_thread(orchestrator._cleanup_temp_dir)


# Alias pubblico per la GUI; `_run` resta per compatibilità.
run = _run


def _parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python var.py",
        description=(
            "Scarica un album/playlist YouTube Music e scrive i tag M4A usando "
            "le tracce Apple Music gia' presenti nel database. Per gli album "
            "Various Artists forza aART='Various Artists' e cpil=True."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "url",
        help="URL album/playlist YouTube Music da scaricare",
    )
    parser.add_argument(
        "--collection-id",
        type=int,
        required=True,
        help="collection_id Apple Music dell'album gia' presente nel DB",
    )
    parser.add_argument(
        "--force-various",
        action="store_true",
        help=(
            "forza aART='Various Artists' e cpil=True anche se il DB non "
            "indica Various Artists (es. JACKBOYS)"
        ),
    )
    parser.add_argument(
        "--no-enrich",
        action="store_true",
        help="non chiamare i provider remoti per i campi mancanti",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="mostra album e tracce dal DB senza scaricare ne' scrivere",
    )
    parser.add_argument(
        "-d", "--debug",
        action="store_true",
        help="log a livello DEBUG",
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parse_args(argv)
    config = ConfigLoader().load()
    logger = LoggerSetup.configure(
        config.logging,
        debug_mode=args.debug or config.app.debug,
    )
    try:
        return asyncio.run(_run(args, config, logger))
    except KeyboardInterrupt:
        logger.warning("Esecuzione interrotta dall'utente.")
        return 130
    finally:
        LoggerSetup.shutdown()


if __name__ == "__main__":
    sys.exit(main())
