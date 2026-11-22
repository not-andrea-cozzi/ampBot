# bot/orchestrator.py
from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import dataclass, field
from typing import List, Optional
from urllib.parse import urlparse

import httpx
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from bot.config.loader import AppConfig, ConfigLoader
from bot.config.logging_setup import LoggerSetup
from bot.core.cover_manager import CoverManager
from bot.core.downloader import Downloader
from bot.events import EventSink, SongEvent, Stage
from bot.matching.text_cleaner import TextCleaner
from bot.database.session import create_engine, create_session_factory
from bot.models.file_manager import SongFileManager
from bot.models.song import Song, SongStatus
from bot.models.tag_writer import SongMetaWriter
from bot.pipeline.metadata_cache import MetadataCache
from bot.pipeline.pipeline import MetadataPipeline
from bot.pipeline.song_processor import SongProcessor
from bot.providers.deezer.provider import DeezerProvider
from bot.providers.itunes.provider import ITunesProvider
from bot.providers.musicbrainz import MusicBrainzApiRequstor
from bot.providers.spotify import SpotifyProvider

# ── Risorse condivise da tutto il run ────────────────────────────────────────

@dataclass
class RunResources:
    """
    Client HTTP, cache copertine ed engine DB condivisi da tutte le song del run.

    In v1 ogni song apriva 3 client httpx + un engine DB dedicato: qui si
    crea una sola volta, così il pool di connessioni (e il pool MySQL)
    vengono riusati per l'intero batch.
    """

    itunes_http: httpx.AsyncClient
    mb_http: httpx.AsyncClient
    deezer_http: httpx.AsyncClient
    cover_http: httpx.AsyncClient
    cover_manager: CoverManager
    db_engine: Optional[AsyncEngine] = None
    session_factory: Optional[async_sessionmaker[AsyncSession]] = None
    _closed: bool = field(default=False, repr=False)

    async def aclose(self) -> None:
        if self._closed:
            return
        self._closed = True

        # CoverManager non possiede il client (iniettato): il close() qui è un no-op
        # esplicito, la chiusura reale è nel loop sottostante.
        await self.cover_manager.close()

        for client in (self.itunes_http, self.mb_http, self.deezer_http, self.cover_http):
            try:
                await client.aclose()
            except Exception:
                pass

        if self.db_engine is not None:
            try:
                await self.db_engine.dispose()
            except Exception:
                pass


class SongPipelineFactory:
    """
    Crea provider e pipeline isolati per la singola song, condividendo client
    HTTP, cache ed engine DB.

    L'isolamento per song resta necessario perché alcuni provider mantengono
    stato per-brano (es. `ITunesProvider.country`, la cache collection_id, i
    matcher): così si evita ogni race condition tra song concorrenti.
    """

    def __init__(
        self,
        config,
        logger: logging.Logger,
        *,
        itunes_http: httpx.AsyncClient,
        mb_http: httpx.AsyncClient,
        deezer_http: httpx.AsyncClient,
        session_factory: Optional[async_sessionmaker[AsyncSession]] = None,
    ) -> None:
        self.config = config
        self.logger = logger
        self.itunes_http = itunes_http
        self.mb_http = mb_http
        self.deezer_http = deezer_http
        self.session_factory = session_factory

    async def run(self, song: Song) -> Song:
        db_session = self.session_factory() if self.session_factory else None
        if db_session is None:
            self.logger.debug(
                f"[DB-FIRST] Nessuna sessione DB disponibile per {song.video_id}"
            )
        else:
            self.logger.debug(
                f"[DB-FIRST] Sessione DB aperta per {song.video_id}"
            )
        try:
            itunes = ITunesProvider(
                session=self.itunes_http,
                logger=self.logger,
                country=self.config.app.country,
                prefer_album=self.config.scoring.itunes_prefer_album,
                min_request_interval=self.config.network.itunes_min_interval,
                prefer_explicit=self.config.scoring.itunes_prefer_explicit,
                db_session=db_session,
                retries=self.config.network.retries,
            )

            mb_api = MusicBrainzApiRequstor(
                client=self.mb_http, logger=self.logger,
                retries=self.config.network.retries,
            )
            deezer = DeezerProvider(
                client=self.deezer_http, logger=self.logger,
                timeout=float(self.config.network.timeout),
                retries=self.config.network.retries,
            )
            spotify = self._build_spotify()

            pipeline = MetadataPipeline(
                itunes=itunes,
                mb=mb_api,
                deezer=deezer,
                logger=self.logger,
                spotify=spotify,
                use_mb=self.config.pipeline.use_mb,
                use_spotify=self.config.pipeline.use_spotify,
                db_session=db_session,
                call_timeout=float(self.config.network.timeout),
            )

            return await pipeline.run(song)
        finally:
            # La sessione vive quanto la singola song: chiuderla libera la
            # connessione verso il pool condiviso dell'engine.
            if db_session is not None:
                try:
                    await db_session.rollback()
                except Exception:
                    self.logger.debug(
                        "[DB-FIRST] rollback sessione prima della chiusura fallito", exc_info=True
                    )
                await db_session.close()

    def _build_spotify(self) -> SpotifyProvider | None:
        # Il provider è inutile (e costoso) se la fase Spotify è spenta.
        if not self.config.pipeline.use_spotify:
            return None

        sp_id = self.config.api.spotify_client_id
        sp_secret = self.config.api.spotify_client_secret
        if not (sp_id and sp_secret):
            return None
        try:
            return SpotifyProvider(client_id=sp_id, client_secret=sp_secret, logger=self.logger)
        except Exception as exc:
            self.logger.warning(f"[SongPipelineFactory] Spotify init fallita: {exc}")
            return None

    async def aclose(self) -> None:
        """I client sono condivisi: la chiusura è delegata a RunResources."""
        return None


class BotOrchestrator:

    def __init__(
        self,
        config: Optional[AppConfig] = None,
        logger: Optional[logging.Logger] = None,
        on_event: Optional[EventSink] = None,
    ) -> None:
        # Il CLI passa una config già validata e un logger già configurato;
        # l'API diretta (`BotOrchestrator().run()`) ricade sui default da .env.
        self.config = config or ConfigLoader().load()
        self.logger = logger or LoggerSetup.configure(
            self.config.logging, debug_mode=self.config.app.debug
        )
        # Sink opzionale per il progresso per-traccia (GUI). None = nessun
        # cambiamento rispetto al comportamento storico.
        self._on_event = on_event

        self.output_dir = self.config.app.output_dir
        self.temp_dir = os.path.join(self.output_dir, ".temp_download")

        self.downloader = Downloader(
            self.temp_dir, self.logger, ytdlp_settings=self.config.ytdlp
        )
        # Cache per-run dei metadati già risolti (riuso tra song duplicate).
        self.metadata_cache = MetadataCache()

    def _emit(
        self,
        song: Song,
        stage: Stage,
        status: str,
        error: Optional[str] = None,
    ) -> None:
        """Notifica il sink di progresso, se presente.

        Un'eccezione del sink non deve mai interrompere il run: viene loggata
        a livello DEBUG e ignorata.
        """
        if self._on_event is None:
            return
        try:
            meta = getattr(song, "meta", None)
            title = (meta.title if meta is not None else "") or ""
            if not title:
                title = song.raw.get("title", "") or ""
            self._on_event(
                SongEvent(
                    song_id=song.song_id,
                    video_id=song.video_id,
                    stage=stage,
                    status=status,
                    title=title,
                    error=error,
                )
            )
        except Exception:
            self.logger.debug("[events] sink fallito", exc_info=True)

    # ── run ──────────────────────────────────────────────────────────────────

    async def run(self) -> None:
        # La cache metadati vale per il singolo batch: un nuovo run riparte da zero.
        self.metadata_cache = MetadataCache()

        single_link = self.config.app.single_link
        if single_link:
            if not self._is_youtube_url(single_link):
                self.logger.error(f"URL non valida (non è YouTube): {single_link}")
                return
            urls = [single_link]
            self.logger.info(f"--- Link singolo: {single_link} ---")
        else:
            input_file = self.config.app.input_file
            if not os.path.exists(input_file):
                self.logger.error(f"File di input non trovato: {input_file}")
                return
            urls = await asyncio.to_thread(self._read_urls, input_file)
            if not urls:
                self.logger.info("Nessun URL da elaborare.")
                return

        await asyncio.to_thread(self._ensure_dirs)

        self.logger.info(f"--- Inizio download: {len(urls)} URL ---")
        unique_songs = await self._download_all(urls)
        if not unique_songs:
            self.logger.info("Nessun file scaricato.")
            await asyncio.to_thread(self._cleanup_temp_dir)
            return

        if len(unique_songs) < len(urls):
            self.logger.warning(
                f"[BotOrchestrator] {len(urls) - len(unique_songs)} URL non hanno "
                "prodotto file (vedi errori di download sopra)."
            )

        await self.process_songs(unique_songs)
        self.logger.info("Elaborazione completata con successo.")

    async def process_songs(self, songs: List[Song]) -> None:
        """Tagga e rinomina un lotto di song già presenti su disco.

        Usato sia dal flusso download sia dalla modalità registrazione Spotify:
        le risorse di rete/DB sono condivise e chiuse a fine lotto.
        """
        if not songs:
            return

        await asyncio.to_thread(os.makedirs, self.output_dir, exist_ok=True)
        resources = await self._open_resources()
        try:
            self.logger.info(f"--- Elaborazione tag: {len(songs)} file ---")
            await self._tag_all(songs, resources)

            self._log_run_summary(songs)
            self._log_missing_summary()
        finally:
            await resources.aclose()
            await asyncio.to_thread(SongMetaWriter.close_cover_client)
            await asyncio.to_thread(self._cleanup_temp_dir)

    # ── risorse ──────────────────────────────────────────────────────────────

    async def _open_resources(self) -> RunResources:
        """Crea una sola volta client HTTP, cache copertine ed engine DB del run."""
        net = self.config.network
        db_cfg = self.config.database

        limits = httpx.Limits(max_connections=64, max_keepalive_connections=32)
        user_agent = net.user_agent

        net_timeout = float(net.timeout)
        cover_timeout = float(net.cover_timeout)

        itunes_http = httpx.AsyncClient(timeout=net_timeout, limits=limits)
        mb_http = httpx.AsyncClient(
            headers={"User-Agent": user_agent}, timeout=net_timeout, limits=limits
        )
        deezer_http = httpx.AsyncClient(timeout=net_timeout, limits=limits)
        cover_http = httpx.AsyncClient(
            headers={"User-Agent": user_agent},
            timeout=cover_timeout,
            follow_redirects=True,
            limits=limits,
        )

        db_engine: Optional[AsyncEngine] = None
        session_factory = None
        if db_cfg.enabled:
            try:
                db_engine = create_engine(
                    db_cfg.url,
                    pool_size=max(5, db_cfg.pool_size),
                    max_overflow=max(5, db_cfg.max_overflow),
                )
                session_factory = create_session_factory(db_engine)
                self.logger.info(
                    f"[BotOrchestrator] DB locale abilitato: {db_cfg.url.split('@')[-1] if '@' in db_cfg.url else db_cfg.url}"
                )
            except Exception as exc:
                self.logger.warning(
                    f"[BotOrchestrator] Engine DB non creato: {exc}. "
                    f"Il DB locale sarà saltato (i tag verranno risolti solo da provider remoti)."
                )
                db_engine = None
                session_factory = None
        else:
            self.logger.info(
                "[BotOrchestrator] DATABASE_URL non impostato: DB locale disabilitato."
            )

        return RunResources(
            itunes_http=itunes_http,
            mb_http=mb_http,
            deezer_http=deezer_http,
            cover_http=cover_http,
            cover_manager=CoverManager(
                maxsize=200, timeout=cover_timeout, client=cover_http, logger=self.logger
            ),
            db_engine=db_engine,
            session_factory=session_factory,
        )

    def _make_processor(self, resources: RunResources) -> SongProcessor:
        """Crea un SongProcessor con provider isolati ma risorse condivise."""
        return SongProcessor(
            pipeline=SongPipelineFactory(
                config=self.config,
                logger=self.logger,
                itunes_http=resources.itunes_http,
                mb_http=resources.mb_http,
                deezer_http=resources.deezer_http,
                session_factory=resources.session_factory,
            ),
            file_manager=SongFileManager,
            cover_manager=resources.cover_manager,
            output_dir=self.output_dir,
            logger=self.logger,
            cover_timeout=self.config.network.cover_timeout,
            metadata_cache=(
                self.metadata_cache if self.config.pipeline.metadata_cache else None
            ),
        )

    async def _process_one(self, song: Song, resources: RunResources) -> None:
        """Elabora una singola song; ogni errore resta confinato alla song."""
        processor = self._make_processor(resources)
        try:
            await processor.process(song)
        finally:
            await processor.close()

    # ── step: input ──────────────────────────────────────────────────────────

    @classmethod
    def _is_youtube_url(cls, value: str) -> bool:
        """True se `value` è un URL http(s) di YouTube / YouTube Music."""
        try:
            parsed = urlparse(value)
        except ValueError:
            return False
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return False
        host = parsed.netloc.lower().split(":")[0]
        if host.startswith("www."):
            host = host[4:]
        return host == "youtu.be" or host == "youtube.com" or host.endswith(".youtube.com")

    def _read_urls(self, input_file: str) -> List[str]:
        """Legge le URL, saltando commenti e righe che non sono YouTube.

        Le intestazioni di sezione dei file `list-song/*.txt` non finiscono più
        a yt-dlp: vengono scartate qui con un WARNING.
        """
        urls: List[str] = []
        with open(input_file, encoding="utf-8") as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                if not self._is_youtube_url(line):
                    self.logger.warning(
                        f"[Input] riga ignorata (non è un URL YouTube): {line[:120]}"
                    )
                    continue
                urls.append(line)
        return urls

    def _ensure_dirs(self) -> None:
        os.makedirs(self.output_dir, exist_ok=True)
        os.makedirs(self.temp_dir, exist_ok=True)

    # ── step: download ───────────────────────────────────────────────────────

    async def _download_all(self, urls: List[str]) -> List[Song]:
        dl_workers = max(1, self.config.app.download_workers)
        dl_timeout = self.config.network.download_timeout
        semaphore = asyncio.Semaphore(dl_workers)

        async def _download_one(url: str) -> List[Song]:
            async with semaphore:
                try:
                    return await asyncio.wait_for(
                        self.downloader.download_url(url), timeout=dl_timeout
                    )
                except asyncio.TimeoutError:
                    self.logger.error(f"[Errore Download] {url}: timeout dopo {dl_timeout}s")
                except Exception as exc:
                    self.logger.error(f"[Errore Download] {url}: {exc}")
                return []

        batches = await asyncio.gather(*(_download_one(u) for u in urls))
        all_songs: List[Song] = [song for batch in batches for song in batch]
        unique_songs = await asyncio.to_thread(self._dedupe_songs, all_songs)
        for song in unique_songs:
            self._emit(song, Stage.DOWNLOAD, "done")
        return unique_songs

    @staticmethod
    def _dedupe_songs(songs: List[Song]) -> List[Song]:
        seen: set[str] = set()
        unique: List[Song] = []
        for song in songs:
            if not song.path_current:
                continue
            rp = os.path.realpath(song.path_current)
            if rp in seen:
                continue
            seen.add(rp)
            unique.append(song)
        return unique

    # ── step: tagging ────────────────────────────────────────────────────────

    @staticmethod
    def _normalize_album_batch(songs: List[Song]) -> None:
        """Guard di coerenza album-level (spec §5).

        Raggruppa le song per album (itunes_collection_id, altrimenti
        (normalized album, normalized album_artist)) e garantisce che tutte
        le tracce dello stesso album condividano lo stesso valore di
        compilation, propagando inoltre copyright, description,
        editorial_notes e is_single dalle tracce che li valorizzano a quelle
        che li mancano.
        """
        groups: dict = {}
        for song in songs:
            m = song.meta
            if m.itunes_collection_id:
                key = ("cid", m.itunes_collection_id)
            else:
                key = (
                    "na",
                    TextCleaner.normalize(m.album),
                    TextCleaner.normalize(m.album_artist),
                )
            groups.setdefault(key, []).append(song)

        various = ("various artists", "artisti vari", "aa.vv.")
        for group in groups.values():
            if len(group) <= 1:
                continue
            metas = [s.meta for s in group]
            album_artist_norm = TextCleaner.normalize(metas[0].album_artist)

            def _first_nonempty(attr: str):
                for m in metas:
                    v = getattr(m, attr, None)
                    if v not in (None, ""):
                        return v
                return None

            copyright_val = _first_nonempty("copyright")
            description_val = _first_nonempty("description")
            editorial_val = _first_nonempty("editorial_notes")
            is_single_val = next(
                (m.is_single for m in metas if m.is_single is not None), None
            )

            # Valore di compilation per l'intero gruppo.
            if album_artist_norm in various:
                compilation = True
            elif any(m.amp_is_compilation is not None for m in metas):
                compilation = any(m.amp_is_compilation is True for m in metas)
            else:
                compilation = False

            for m in metas:
                m.compilation = compilation
                if copyright_val and not m.copyright:
                    m.copyright = copyright_val
                if description_val and not m.description:
                    m.description = description_val
                if editorial_val and not m.editorial_notes:
                    m.editorial_notes = editorial_val
                if is_single_val is not None and m.is_single is None:
                    m.is_single = is_single_val

    async def _tag_all(self, songs: List[Song], resources: RunResources) -> None:
        tag_workers = max(1, self.config.app.tag_workers)
        tag_timeout = self.config.network.tag_timeout
        semaphore = asyncio.Semaphore(tag_workers)

        async def _resolve_one(song: Song) -> None:
            processor = self._make_processor(resources)
            self._emit(song, Stage.RESOLVE, "start")
            try:
                await asyncio.wait_for(
                    processor._resolve_metadata(song), timeout=tag_timeout
                )
            except asyncio.TimeoutError:
                message = f"Timeout dopo {tag_timeout}s"
                self.logger.error(
                    f"[SongProcessor] Timeout ({tag_timeout}s) per {song.video_id}"
                )
                song.mark_error(message)
                self._emit(song, Stage.RESOLVE, "error", message)
            except Exception as exc:
                self.logger.error(
                    f"[SongProcessor] Errore nell'elaborazione di {song.video_id}: {exc}"
                )
                self._emit(song, Stage.RESOLVE, "error", str(exc))
            else:
                self._emit(song, Stage.RESOLVE, "done")
            finally:
                await processor.close()

        # Fase 1: risoluzione metadati di tutte le song (concorrente).
        await asyncio.gather(*(_resolve_one(s) for s in songs))

        # Fase 2: guard di coerenza album-level PRIMA di scrivere i tag (spec §5).
        self._normalize_album_batch(songs)

        # Fase 3: scrittura tag + rinomina (concorrente).
        async def _write_one(song: Song) -> None:
            processor = self._make_processor(resources)
            self._emit(song, Stage.WRITE, "start")
            try:
                await asyncio.wait_for(
                    processor._write_and_rename(song), timeout=tag_timeout
                )
            except asyncio.TimeoutError:
                message = f"Timeout dopo {tag_timeout}s"
                self.logger.error(
                    f"[SongProcessor] Timeout ({tag_timeout}s) per {song.video_id}"
                )
                song.mark_error(message)
                self._emit(song, Stage.WRITE, "error", message)
            except Exception as exc:
                self.logger.error(
                    f"[SongProcessor] Errore nell'elaborazione di {song.video_id}: {exc}"
                )
                self._emit(song, Stage.WRITE, "error", str(exc))
            else:
                # _write_and_rename non solleva: segnala l'errore sulla song.
                if song.status is SongStatus.ERROR:
                    self._emit(
                        song, Stage.WRITE, "error", song.error or "errore scrittura"
                    )
                else:
                    self._emit(song, Stage.WRITE, "done")
            finally:
                await processor.close()

        await asyncio.gather(*(_write_one(s) for s in songs))

    # ── step: chiusura ───────────────────────────────────────────────────────

    def _cleanup_temp_dir(self) -> None:
        """Rimuove la cartella temp se vuota; segnala i file rimasti da un errore."""
        if not os.path.isdir(self.temp_dir):
            return
        try:
            leftovers = os.listdir(self.temp_dir)
            if not leftovers:
                os.rmdir(self.temp_dir)
            else:
                self.logger.warning(
                    f"La cartella temp contiene {len(leftovers)} file non elaborati; "
                    "eliminazione ignorata."
                )
        except Exception as exc:
            self.logger.warning(f"Impossibile eliminare la cartella temporanea vuota: {exc}")

    def _log_run_summary(self, songs: List[Song]) -> None:
        """Riepilogo finale: completate, fallite (con motivo) e totale."""
        failed = [song for song in songs if song.status is SongStatus.ERROR]
        done = len(songs) - len(failed)
        self.logger.info(
            f"[BotOrchestrator] Riepilogo: {done} completate, {len(failed)} con "
            f"errori, {len(songs)} totali."
        )
        for song in failed:
            label = song.video_id or song.path_original or song.song_id
            self.logger.warning(f"[BotOrchestrator] Errore su {label}: {song.error}")

        if self.config.pipeline.metadata_cache:
            self.logger.info(
                f"[BotOrchestrator] Cache metadati: {self.metadata_cache.hits} hit, "
                f"{self.metadata_cache.misses} miss, {len(self.metadata_cache)} voci."
            )

    def _log_missing_summary(self) -> None:
        miss_log = os.path.join(os.getcwd(), "itunes_miss.log")
        self.logger.info(
            f"[BotOrchestrator] Riepilogo completato. "
            f"Controlla {miss_log} e i log WARNING per i brani non trovati."
        )

    # ── alias pubblici (GUI e var.py) ───────────────────────────────────────
    # Evitano di dipendere dai metodi privati; la logica resta una sola.

    async def open_resources(self) -> RunResources:
        return await self._open_resources()

    def make_processor(self, resources: RunResources) -> SongProcessor:
        return self._make_processor(resources)

    def ensure_dirs(self) -> None:
        return self._ensure_dirs()

    def cleanup_temp_dir(self) -> None:
        return self._cleanup_temp_dir()

    async def download_all(self, urls: List[str]) -> List[Song]:
        return await self._download_all(urls)

    @classmethod
    def is_youtube_url(cls, value: str) -> bool:
        return cls._is_youtube_url(value)
