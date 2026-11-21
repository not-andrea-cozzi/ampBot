from __future__ import annotations

import asyncio
import logging
import os
import re
from typing import Optional, Protocol

from bot.core.cover_manager import CoverManager
from bot.matching.patterns import MusicPatterns
from bot.matching.regex_tokens import FakeAlbumSuffix
from bot.matching.text_cleaner import TextCleaner
from bot.models.file_manager import SongFileManager
from bot.models.song import Song
from bot.pipeline.metadata_cache import MetadataCache

_PRESERVE_SUFFIX_RE = re.compile(
    r'\((instrumental|interlude|acoustic|live|remaster(?:ed)?|extended)\)',
    re.IGNORECASE,
)
_GENERIC_CHANNEL_RE = re.compile(
    r'(vevo|topic|official|channel|music|lyrics|audio|video|mix|playlist|sounds?|records?|entertainment)$',
    re.IGNORECASE,
)
_PLAYLIST_NOISE_RE = re.compile(
    r'\b(?:mix|top|chart|hits|best|playlist|compilation|radio|'
    r'official|selected|collection|favorite|favourite|musica|music|'
    r'megamix|party|dance|workout|study|relax|sleep|'
    r'greatest\s+hits|best\s+of|power\s+hits|now\s+that)\b',
    re.IGNORECASE,
)
_ALBUM_FROM_PLAYLIST_RE = re.compile(r'^Album\s*[-–]\s*(.+)$', re.IGNORECASE)
_QUOTED_ALBUM_RE = re.compile(r"['\u2018\u2019\u02bc](.+?)['\u2018\u2019\u02bc]")
_COMPILATION_WORDS = (
    "compilation", "hits", "playlist", "best of", "greatest", "power hits",
)
_VARIOUS_ARTISTS_TOKENS = ("various artists", "aa.vv.", "artisti vari")


class PipelineLike(Protocol):
    """Contratto minimo usato da SongProcessor (pipeline per-song o factory)."""

    async def run(self, song: Song) -> Song: ...

    async def aclose(self) -> None: ...


class SongProcessor:

    def __init__(
        self,
        pipeline: PipelineLike,
        file_manager: type[SongFileManager],
        cover_manager: CoverManager,
        output_dir: str,
        logger: logging.Logger,
        cover_timeout: int = 30,
        metadata_cache: Optional[MetadataCache] = None,
    ) -> None:
        self.pipeline       = pipeline
        self.files          = file_manager
        self.covers         = cover_manager
        self.output_dir     = output_dir
        self.logger         = logger
        self.cover_timeout  = cover_timeout
        self.metadata_cache = metadata_cache

    # ── public ───────────────────────────────────────────────────────────────

    async def process(self, song: Song) -> None:
        try:
            await self._process_async(song)
        except Exception as exc:
            self.logger.error(f"[SongProcessor] {song.video_id}: {exc}", exc_info=True)
            song.mark_error(str(exc))

    # ── seed building ───────────────────────────────────────────────────────────

    def _build_seed(self, song: Song) -> dict:
        info       = song.raw
        raw_title  = info.get("title", "") or ""
        raw_artist = info.get("artist") or info.get("uploader", "") or ""
        is_ytmusic = bool(info.get("is_ytmusic"))
        # Metadati già puliti alla fonte (es. MPRIS di Spotify): non vanno
        # trattati come un titolo YouTube da cui estrarre artista/versione.
        trusted    = bool(info.get("trusted_metadata"))

        if is_ytmusic or trusted:
            raw_title = raw_title.strip()
            raw_artist = raw_artist.strip()
            clean_title = raw_title
            preserved = ""
            source = "YT Music" if is_ytmusic else "metadati attendibili"
            self.logger.debug(f"[Seed] Sorgente {source}, uso as-is: '{raw_title}' - '{raw_artist}'")
        else:
            if " - " in raw_title and not raw_artist:
                raw_artist, raw_title = raw_title.split(" - ", 1)
            else:
                raw_artist, raw_title = TextCleaner.extract_artist_from_title(raw_title, raw_artist)

            raw_title, raw_artist = TextCleaner.enrich_artist_from_title(raw_title, raw_artist)

            if raw_artist and _GENERIC_CHANNEL_RE.search(raw_artist):
                self.logger.debug(f"[Seed] Canale generico ignorato: {raw_artist!r}")
                raw_artist = ""

            preserved = ""
            if m := _PRESERVE_SUFFIX_RE.search(raw_title):
                preserved = f" ({m.group(1).capitalize()})"

            clean_title = TextCleaner.clean_title(raw_title, raw_artist)
            if preserved and preserved.lower() not in clean_title.lower():
                clean_title += preserved

        year_raw      = str(info.get("release_year") or (info.get("upload_date") or "")[:4] or "")
        release_date  = str(info.get("release_date") or "")
        if not year_raw and release_date:
            year_raw = release_date[:4]

        track_num_raw = info.get("track_number")
        track_number  = int(track_num_raw) if track_num_raw and str(track_num_raw).isdigit() else 0
        disc_num_raw  = info.get("disc_number")
        disc_number   = int(disc_num_raw) if disc_num_raw and str(disc_num_raw).isdigit() else 0
        total_raw     = info.get("track_total") or info.get("total_tracks")
        total_tracks  = int(total_raw) if total_raw and str(total_raw).isdigit() else 0
        total_discs_raw = info.get("disc_total") or info.get("total_discs")
        total_discs   = (
            int(total_discs_raw)
            if total_discs_raw and str(total_discs_raw).isdigit()
            else 0
        )
        duration_sec  = info.get("duration")
        duration_ms   = int(duration_sec * 1000) if duration_sec else None

        seed = {
            "title":             clean_title,
            "artist":            TextCleaner.primary_artist(raw_artist) if raw_artist else "",
            "album_artist":      info.get("album_artist") or "",
            "album":             info.get("album") or "",
            "year":              year_raw,
            "release_date":      release_date,
            "track_number":      track_number,
            "disc_number":       disc_number,
            "total_tracks":      total_tracks,
            "total_discs":       total_discs,
            "duration_ms":       duration_ms,
            "cover_url":         info.get("thumbnail") or "",
            "isrc":              info.get("isrc") or "",
            "video_id":          song.video_id,
            "_preserved_suffix": preserved,
            "_raw_artist_full":  raw_artist,
            "_playlist_title":   info.get("playlist_title", "") or "",
            "_playlist_id":      info.get("playlist_id", "") or "",
        }

        self._recover_album_from_playlist(seed, info)
        return seed

    @staticmethod
    def _recover_album_from_playlist(seed: dict, info: dict) -> None:
        playlist_title = info.get("playlist_title", "") or ""
        if not playlist_title:
            return

        if pt_match := _ALBUM_FROM_PLAYLIST_RE.match(playlist_title):
            playlist_album = pt_match.group(1).strip()
            current_album  = seed.get("album", "")
            if not current_album or (
                MusicPatterns.DELUXE_TAG_RE.search(playlist_album)
                and not MusicPatterns.DELUXE_TAG_RE.search(current_album)
            ):
                seed["album"] = playlist_album

        raw_album = seed.get("album", "")
        if raw_album and FakeAlbumSuffix.has(raw_album):
            if alb_match := _QUOTED_ALBUM_RE.search(playlist_title):
                recovered = alb_match.group(1).strip()
                if recovered and not FakeAlbumSuffix.has(recovered):
                    seed["album"] = recovered

    # ── post-process ─────────────────────────────────────────────────────────

    def _postprocess_meta(self, song: Song) -> None:
        m = song.meta
        m.clear_internals()

        primary_artist = TextCleaner.primary_artist(m.artist) if m.artist else m.artist
        m.album_artist = m.album_artist or primary_artist

        m.set_if_empty("sort_title",        Song.build_sort_name(m.title))
        m.set_if_empty("sort_artist",       Song.build_sort_name(primary_artist))
        m.set_if_empty("sort_album",        Song.build_sort_name(m.album))
        m.set_if_empty("sort_album_artist", Song.build_sort_name(m.album_artist))

        if not m.compilation:
            # Gerarchia deterministica per compilation (spec §4.B):
            # Various Artists prima, poi flag AMP, mai euristica per-traccia.
            norm_aa = TextCleaner.normalize(m.album_artist)
            if norm_aa in _VARIOUS_ARTISTS_TOKENS:
                m.compilation = True
            elif m.amp_is_compilation is not None:
                m.compilation = bool(m.amp_is_compilation)
            else:
                m.compilation = False

        m.set_if_empty("media_type", 1)


        m.matched = bool(
            m.itunes_track_id or m.mb_track_id or m.isrc or m._ytmusic_score >= 0.90
        )
        song.matched = m.matched

    # ── cover ────────────────────────────────────────────────────────────────

    async def _fetch_cover(self, song: Song) -> Optional[bytes]:
        """
        Recupera la copertina con la cascata async di CoverManager.

        Il timeout viene applicato con asyncio.wait_for: non serve più un
        ThreadPoolExecutor dedicato né un Future bloccante.
        """
        info = song.raw
        try:
            return await asyncio.wait_for(
                self.covers.fetch_cascade(
                    mbid=song.meta.mb_album_id,
                    rgid=song.meta.mb_release_group_id,
                    ytdlp_url=info.get("thumbnail", "") or "",
                    meta_cover_url=song.meta.cover_url,
                ),
                timeout=self.cover_timeout,
            )
        except asyncio.TimeoutError:
            self.logger.warning(
                f"[SongProcessor] Cover timeout ({self.cover_timeout}s) per {song.video_id}"
            )
            return None
        except Exception as exc:
            self.logger.warning(f"[SongProcessor] Cover fallita {song.video_id}: {exc}")
            return None

    # ── rename helper ────────────────────────────────────────────────────────

    def _build_rename_meta(self, song: Song) -> dict:
        """
        Se la song non è stata confermata da nessun provider (song.matched
        False), usa titolo/artista GREZZI (song.raw) per il rename invece
        del titolo "pulito"/arricchito in song.meta — così un match errato
        o assente non sovrascrive il nome file con dati inventati/sbagliati.
        """
        rename_meta = dict(song.meta.to_dict())
        if not song.matched:
            raw_title  = song.raw.get("title", "") or song.meta.title
            raw_artist = song.raw.get("artist", "") or song.meta.artist
            rename_meta["title"]  = raw_title
            rename_meta["artist"] = raw_artist
            self.logger.debug(
                f"[SongProcessor] Nessun match confermato, rename con titolo originale: {raw_title!r}"
            )
        return rename_meta

    # ── pipeline ─────────────────────────────────────────────────────────────

    async def _process_async(self, song: Song) -> None:
        """Esegue risoluzione metadati, poi scrittura tag e rinomina.

        Le due fasi sono separabili (vedi _resolve_metadata / _write_and_rename)
        per permettere all'orchestrator di applicare il guard di coerenza
        album-level (spec §5) tra la risoluzione di tutte le song e la
        scrittura dei tag.
        """
        await self._resolve_metadata(song)
        await self._write_and_rename(song)

    async def _resolve_metadata(self, song: Song) -> None:
        """Fase 1: build seed, applica cache, esegue pipeline, post-process meta.

        Non scrive nulla su disco: popola solo song.meta.
        """
        seed = self._build_seed(song)
        song.meta.apply(seed)

        # Cache per-run: se la stessa registrazione è già stata risolta,
        # si riusano i metadati e si salta la pipeline di rete.
        lookup_key = None
        cached = None
        if self.metadata_cache is not None:
            lookup_key = self.metadata_cache.key_for(
                isrc=seed.get("isrc", ""),
                title=seed.get("title", ""),
                artist=seed.get("artist", ""),
                album=seed.get("album", ""),
            )
            cached = self.metadata_cache.get(lookup_key)

        if cached is not None:
            song.meta.apply(cached, overwrite_keys=set(cached))
            self.logger.info(
                f"[MetadataCache] hit {lookup_key} per {song.video_id}: pipeline saltata"
            )
        else:
            try:
                await self.pipeline.run(song)
            except Exception as exc:
                self.logger.error(f"[SongProcessor] Pipeline fallita {song.video_id}: {exc}", exc_info=True)

        self._postprocess_meta(song)

        # Salva solo risoluzioni riuscite, sotto la chiave di lookup e sotto
        # quella calcolata sui metadati finali (l'ISRC può arrivare dalla pipeline).
        if self.metadata_cache is not None and cached is None and song.meta.matched:
            keys = {
                # chiave usata per il lookup (ISRC o testo del seed)
                lookup_key,
                # chiave testuale del seed: permette l'hit anche quando una
                # song successiva arriva senza ISRC nei dati di yt-dlp
                self.metadata_cache.key_for(
                    title=seed.get("title", ""),
                    artist=seed.get("artist", ""),
                    album=seed.get("album", ""),
                ),
                # chiave ISRC/testuale dei metadati finali (ISRC scoperto in pipeline)
                self.metadata_cache.key_for(
                    isrc=song.meta.isrc,
                    title=song.meta.title,
                    artist=song.meta.artist,
                    album=song.meta.album,
                ),
            }
            for key in keys:
                self.metadata_cache.put(key, song.meta)

    async def _write_and_rename(self, song: Song) -> None:
        """Fase 2: cover, scrittura tag (SongMetaWriter), rinomina su disco.

        Deve essere invocata DOPO _resolve_metadata (e, a livello di batch,
        DOPO il guard di coerenza album-level).
        """
        if not song.path_current or not os.path.isfile(song.path_current):
            song.mark_error(f"File non trovato: {song.path_current!r}")
            self.logger.error(f"[SongProcessor] {song.error}")
            return

        cover = await self._fetch_cover(song)

        try:
            # mutagen scrive su disco: operazione sincrona eseguita in un thread
            # dedicato per non bloccare l'event loop condiviso tra le song.
            await asyncio.to_thread(song.write_tags, cover_override=cover)
        except Exception as exc:
            song.mark_error(f"write_tags fallito: {exc}")
            self.logger.error(f"[SongProcessor] {song.error}")
            return

        try:
            rename_meta = self._build_rename_meta(song)
            final_path = await asyncio.to_thread(
                self.files.rename_file, song.path_current, rename_meta, self.output_dir
            )
        except Exception as exc:
            self.logger.warning(f"[SongProcessor] Rename fallito {song.video_id}: {exc}")
            final_path = song.path_current

        song.finalize_path(final_path)
        song.meta.dump_meta(self.logger)
        self.logger.info(f"[SongProcessor] Completato: {song.video_id}")

    # ── shutdown ─────────────────────────────────────────────────────────────

    async def close(self) -> None:
        """
        Chiude la pipeline della song. I client HTTP condivisi restano aperti:
        `BaseHttpClient.close()` è un no-op per i client iniettati.
        """
        try:
            if hasattr(self.pipeline, "aclose"):
                await self.pipeline.aclose()
        except Exception as exc:
            self.logger.debug(f"[SongProcessor] close(): {exc}")
