"""Caricamento e validazione della configurazione applicativa.

La configurazione arriva da `.env` (python-dotenv) con fallback sulle variabili
d'ambiente di sistema. `ConfigLoader.load()` restituisce un `AppConfig`
immutabile e tipizzato; gli override da riga di comando sono applicati dal CLI
con `dataclasses.replace`, così l'oggetto non viene mai mutato sul posto.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from typing import List, Tuple

from dotenv import load_dotenv

from bot import __version__


class ConfigError(Exception):
    """Configurazione non valida: il CLI la traduce in un errore chiaro."""


# ---------------------------------------------------------------------------
# Sezioni tipizzate
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AppSettings:
    """Parametri generali dell'applicazione."""

    name: str = "ScariMusicBot"
    version: str = __version__
    country: str = "US"
    debug: bool = False
    output_dir: str = "test_itunes"
    input_file: str = "input.txt"
    single_link: str = ""
    download_workers: int = 3
    tag_workers: int = 8


@dataclass(frozen=True)
class NetworkSettings:
    """Timeout, retry e rate limit dei client HTTP."""

    user_agent: str = "ScariMusicBot/5.0"
    timeout: int = 30
    retries: int = 3
    itunes_min_interval: float = 1.0
    itunes_fallback_countries: Tuple[str, ...] = ("GB", "CA")
    cover_timeout: int = 30
    download_timeout: int = 1000
    tag_timeout: int = 120
    musicbrainz_base: str = "https://musicbrainz.org/ws/2"


@dataclass(frozen=True)
class DatabaseSettings:
    """Cache PostgreSQL opzionale: URL vuoto = cache disabilitata."""

    url: str = "postgresql+psycopg://user:password@localhost:5432/songdb"
    pool_size: int = 5
    max_overflow: int = 5

    @property
    def enabled(self) -> bool:
        return bool(self.url.strip())


@dataclass(frozen=True)
class ApiSettings:
    """Credenziali delle API opzionali."""

    spotify_client_id: str = ""
    spotify_client_secret: str = ""
    acoustid_api_key: str = ""


@dataclass(frozen=True)
class ScoringSettings:
    """Soglie e preferenze del matching."""

    threshold: float = 0.5
    itunes_prefer_album: bool = False
    itunes_prefer_explicit: bool = True
    ytmusic_accept: float = 0.80
    ytmusic_fallback: float = 0.65
    acoustid_min_score: float = 0.70


@dataclass(frozen=True)
class PipelineSettings:
    """Interruttori delle fasi opzionali della pipeline."""

    use_mb: bool = True
    use_spotify: bool = False
    metadata_cache: bool = True


@dataclass(frozen=True)
class YtdlpSettings:
    """Opzioni extra di yt-dlp per aggirare i 403 di YouTube.

    `player_clients` vuota = nessun `player_client` forzato: si usa il default
    di yt-dlp (l'ultima release sceglie i client che non richiedono PO token,
    mentre forzare `android_vr` produce 403 su googlevideo.com).

    I cookie sono DISABILITATI di default: vanno abilitati esplicitamente con
    `YTDLP_COOKIES_ENABLED=true` e un file `cookies.txt` valido (formato
    Netscape, esportato dal browser). Senza questo opt-in, nessun cookie viene
    mai passato a yt-dlp, evitando errori `failed to load cookies`.

    `audio_quality` è il bitrate (kbps) richiesto per l'audio finale in M4A
    (env `YTDLP_AUDIO_QUALITY`, default 160).
    """

    player_clients: Tuple[str, ...] = ()
    cookies_file: str = ""
    cookies_from_browser: str = ""
    proxy: str = ""
    cookies_enabled: bool = False
    audio_quality: int = 160


@dataclass(frozen=True)
class RecorderSettings:
    """Parametri del recorder Spotify (MPRIS/PulseAudio, solo Linux).

    Il recorder registra il monitor sink di PulseAudio mentre Spotify Desktop
    riproduce una traccia identificata dal suo Track ID. Richiede `playerctl`,
    `pactl` e `ffmpeg` sul PATH.

    `isolate_app` (default `true`) isola l'audio del player in un sink
    dedicato: gli altri suoni del sistema (Firefox, notifiche, ...) restano sul
    sink di default e non finiscono nella registrazione. Con `false` si
    registra il monitor del sink di riproduzione (comportamento storico).

    `sink` vuoto = rilevamento automatico del default sink (`pactl
    get-default-sink` + suffisso `.monitor`). `output_dir` vuoto = si usa
    `APP_OUTPUT_DIR`. `track_ids`/`track_file` arrivano dal CLI e non da `.env`.
    """

    bitrate: int = 320
    sink: str = ""
    output_dir: str = ""
    isolate_app: bool = True
    silence_threshold: str = "-60dB"
    poll_interval: float = 0.2
    delay_between_tracks: float = 1.5
    max_ad_retries: int = 5
    max_track_retries: int = 3
    min_valid_file_size: int = 10_240
    player: str = "spotify"
    track_ids: Tuple[str, ...] = ()
    track_file: str = ""


@dataclass(frozen=True)
class LoggingSettings:
    """Destinazione e formato dei log.

    `level` vuoto significa "deriva da APP_DEBUG" (DEBUG se attivo, altrimenti
    WARNING), così il comportamento resta quello delle versioni precedenti.
    """

    file: str = "execution.log"
    level: str = ""
    max_bytes: int = 5_000_000
    backup_count: int = 3
    json: bool = False
    module_levels: Tuple[Tuple[str, str], ...] = ()


@dataclass(frozen=True)
class AppConfig:
    """Configurazione completa del run."""

    app: AppSettings = field(default_factory=AppSettings)
    network: NetworkSettings = field(default_factory=NetworkSettings)
    database: DatabaseSettings = field(default_factory=DatabaseSettings)
    api: ApiSettings = field(default_factory=ApiSettings)
    scoring: ScoringSettings = field(default_factory=ScoringSettings)
    pipeline: PipelineSettings = field(default_factory=PipelineSettings)
    ytdlp: YtdlpSettings = field(default_factory=YtdlpSettings)
    recorder: RecorderSettings = field(default_factory=RecorderSettings)
    logging: LoggingSettings = field(default_factory=LoggingSettings)

    # ------------------------------------------------------------------
    # Validazione
    # ------------------------------------------------------------------

    def validate(
        self,
        *,
        require_input: bool = True,
        create_dirs: bool = True,
        require_recorder: bool = False,
    ) -> None:
        """Solleva `ConfigError` al primo problema bloccante trovato.

        Con `require_input=False` (usato da `--dry-run`) il file di input non
        deve esistere; con `create_dirs=False` non viene toccato il filesystem.
        `require_recorder=True` valida i parametri della modalità registrazione
        Spotify (file tracce e cartella di output dedicata).
        """
        if self.app.download_workers < 1:
            raise ConfigError("APP_DOWNLOAD_WORKERS deve essere >= 1.")
        if self.app.tag_workers < 1:
            raise ConfigError("APP_TAG_WORKERS deve essere >= 1.")
        if self.network.timeout <= 0:
            raise ConfigError("NETWORK_TIMEOUT deve essere > 0.")
        if self.network.cover_timeout <= 0:
            raise ConfigError("NETWORK_COVER_TIMEOUT deve essere > 0.")
        if self.network.download_timeout <= 0:
            raise ConfigError("NETWORK_DOWNLOAD_TIMEOUT deve essere > 0.")
        if self.network.tag_timeout <= 0:
            raise ConfigError("NETWORK_TAG_TIMEOUT deve essere > 0.")
        if self.network.itunes_min_interval < 0:
            raise ConfigError("NETWORK_ITUNES_MIN_INTERVAL deve essere >= 0.")
        if self.scoring.threshold < 0 or self.scoring.threshold > 1:
            raise ConfigError("SCORING_THRESHOLD deve essere compreso tra 0 e 1.")
        if self.ytdlp.audio_quality < 0:
            raise ConfigError("YTDLP_AUDIO_QUALITY deve essere >= 0 (0 = nessun limite).")
        if self.recorder.bitrate < 1:
            raise ConfigError("RECORDER_BITRATE deve essere >= 1.")
        if self.recorder.poll_interval <= 0:
            raise ConfigError("RECORDER_POLL_INTERVAL deve essere > 0.")
        if self.recorder.delay_between_tracks < 0:
            raise ConfigError("RECORDER_DELAY_BETWEEN_TRACKS deve essere >= 0.")
        if self.recorder.max_ad_retries < 1:
            raise ConfigError("RECORDER_MAX_AD_RETRIES deve essere >= 1.")
        if self.recorder.max_track_retries < 1:
            raise ConfigError("RECORDER_MAX_TRACK_RETRIES deve essere >= 1.")
        if self.recorder.min_valid_file_size < 0:
            raise ConfigError("RECORDER_MIN_VALID_FILE_SIZE deve essere >= 0.")
        if not self.network.musicbrainz_base.startswith(("http://", "https://")):
            raise ConfigError(
                f"MUSICBRAINZ_BASE non è un URL valido: {self.network.musicbrainz_base!r}"
            )
        if not self.app.output_dir:
            raise ConfigError("APP_OUTPUT_DIR non impostato.")
        if self.logging.level:
            level = logging.getLevelName(self.logging.level.strip().upper())
            if not isinstance(level, int):
                raise ConfigError(f"LOG_LEVEL non valido: {self.logging.level!r}.")
        if self.logging.max_bytes <= 0:
            raise ConfigError("LOG_MAX_BYTES deve essere > 0.")
        if self.logging.backup_count < 0:
            raise ConfigError("LOG_BACKUP_COUNT deve essere >= 0.")
        if (
            require_input
            and self.ytdlp.cookies_file
            and not os.path.isfile(self.ytdlp.cookies_file)
        ):
            raise ConfigError(
                f"YTDLP_COOKIES_FILE non trovato: {self.ytdlp.cookies_file!r}"
            )

        if require_input:
            if not self.app.input_file:
                raise ConfigError("APP_INPUT_FILE non impostato.")
            if not os.path.isfile(self.app.input_file):
                raise ConfigError(f"File di input non trovato: {self.app.input_file}")

        if self.pipeline.use_spotify and not (
            self.api.spotify_client_id and self.api.spotify_client_secret
        ):
            raise ConfigError(
                "PIPELINE_USE_SPOTIFY=true richiede SPOTIFY_CLIENT_ID e "
                "SPOTIFY_CLIENT_SECRET."
            )

        if self.database.enabled:
            from sqlalchemy.engine import make_url

            try:
                make_url(self.database.url)
            except Exception as exc:  # noqa: BLE001 - il messaggio SQLAlchemy è esplicativo
                raise ConfigError(
                    f"DATABASE_URL non valido: {self.database.url!r} ({exc})"
                ) from exc

        if create_dirs:
            try:
                os.makedirs(self.app.output_dir, exist_ok=True)
            except OSError as exc:
                raise ConfigError(
                    f"Impossibile creare la cartella di output "
                    f"{self.app.output_dir!r}: {exc}"
                ) from exc
        elif os.path.exists(self.app.output_dir) and not os.path.isdir(self.app.output_dir):
            raise ConfigError(
                f"APP_OUTPUT_DIR esiste ma non è una cartella: {self.app.output_dir!r}"
            )

        if require_recorder:
            if self.recorder.track_file and not os.path.isfile(self.recorder.track_file):
                raise ConfigError(
                    f"File tracce Spotify non trovato: {self.recorder.track_file!r}"
                )
            recorder_out = os.path.expanduser(
                self.recorder.output_dir or self.app.output_dir
            )
            if not recorder_out:
                raise ConfigError("RECORDER_OUTPUT_DIR non impostato.")
            if create_dirs:
                try:
                    os.makedirs(recorder_out, exist_ok=True)
                except OSError as exc:
                    raise ConfigError(
                        f"Impossibile creare RECORDER_OUTPUT_DIR "
                        f"{recorder_out!r}: {exc}"
                    ) from exc
            elif os.path.exists(recorder_out) and not os.path.isdir(recorder_out):
                raise ConfigError(
                    f"RECORDER_OUTPUT_DIR esiste ma non è una cartella: {recorder_out!r}"
                )


# ---------------------------------------------------------------------------
# Loader
# ---------------------------------------------------------------------------


class ConfigLoader:
    """Legge `.env` / ambiente e costruisce un `AppConfig` tipizzato."""

    def __init__(self, env_path: str = ".env"):
        self.env_path = env_path
        self.warnings: List[str] = []
        self._load_env()

    def _load_env(self) -> None:
        # Cerca .env nella root del repo, poi dentro bot/ (fallback per chi
        # tiene il file dentro il package).
        env_path = self.env_path
        if not os.path.exists(env_path) and os.path.exists(os.path.join("bot", self.env_path)):
            env_path = os.path.join("bot", self.env_path)
            self.env_path = env_path

        if not os.path.exists(env_path):
            self.warnings.append(
                "File '.env' non trovato (cercato ./ e ./bot/): uso le variabili "
                "d'ambiente di sistema e i default."
            )
            return

        # override=False: le variabili già presenti nell'ambiente vincono sul file.
        load_dotenv(env_path, override=False)

    # ------------------------------------------------------------------
    # Lettura con conversione e messaggi d'errore espliciti
    # ------------------------------------------------------------------

    def get(self, key: str, default=None):
        return os.getenv(key, default)

    def get_bool(self, key: str, default: bool = False) -> bool:
        value = os.getenv(key)
        if value is None or value.strip() == "":
            return default

        return value.strip().lower() in ("true", "1", "yes", "y", "on")

    def _int(self, key: str, default: int) -> int:
        raw = self.get(key)
        if raw is None or raw.strip() == "":
            return default
        try:
            return int(raw.strip())
        except ValueError as exc:
            raise ConfigError(f"{key} deve essere un intero (trovato {raw!r}).") from exc

    def _float(self, key: str, default: float) -> float:
        raw = self.get(key)
        if raw is None or raw.strip() == "":
            return default
        try:
            return float(raw.strip())
        except ValueError as exc:
            raise ConfigError(f"{key} deve essere un numero (trovato {raw!r}).") from exc

    def _csv(self, key: str, default: Tuple[str, ...]) -> Tuple[str, ...]:
        raw = self.get(key)
        if raw is None or raw.strip() == "":
            return default
        return tuple(item.strip() for item in raw.split(",") if item.strip())

    def _module_levels(self) -> Tuple[Tuple[str, str], ...]:
        """Legge `LOG_MODULE_LEVELS="bot.providers=DEBUG,bot.pipeline=INFO"`."""
        pairs: List[Tuple[str, str]] = []
        for item in self._csv("LOG_MODULE_LEVELS", ()):
            name, _, level = item.partition("=")
            name, level = name.strip(), level.strip().upper()
            if not name or not level:
                raise ConfigError(
                    f"LOG_MODULE_LEVELS non valido: {item!r} (formato modulo=LIVELLO)."
                )
            if not isinstance(logging.getLevelName(level), int):
                raise ConfigError(
                    f"LOG_MODULE_LEVELS: livello sconosciuto {level!r} per {name!r}."
                )
            pairs.append((name, level))
        return tuple(pairs)

    # ------------------------------------------------------------------
    # Costruzione dell'oggetto di configurazione
    # ------------------------------------------------------------------

    def load(self) -> AppConfig:
        return AppConfig(
            app=AppSettings(
                name=self.get("APP_NAME", "ScariMusicBot"),
                version=self.get("APP_VERSION", __version__),
                country=self.get("APP_DOWNLOAD_COUNTRY", "US"),
                debug=self.get_bool("APP_DEBUG", False),
                output_dir=self.get("APP_OUTPUT_DIR", "test_itunes"),
                input_file=self.get("APP_INPUT_FILE", "input.txt"),
                download_workers=self._int("APP_DOWNLOAD_WORKERS", 3),
                tag_workers=self._int("APP_TAG_WORKERS", 8),
            ),
            network=NetworkSettings(
                user_agent=self.get("NETWORK_USER_AGENT", "ScariMusicBot/5.0"),
                timeout=self._int("NETWORK_TIMEOUT", 30),
                retries=self._int("NETWORK_RETRIES", 3),
                itunes_min_interval=self._float("NETWORK_ITUNES_MIN_INTERVAL", 1.0),
                itunes_fallback_countries=self._csv(
                    "NETWORK_ITUNES_FALLBACK_COUNTRIES", ("GB", "CA")
                ),
                cover_timeout=self._int("NETWORK_COVER_TIMEOUT", 30),
                download_timeout=self._int("NETWORK_DOWNLOAD_TIMEOUT", 1000),
                tag_timeout=self._int("NETWORK_TAG_TIMEOUT", 120),
                musicbrainz_base=self.get(
                    "MUSICBRAINZ_BASE", "https://musicbrainz.org/ws/2"
                ),
            ),
            database=DatabaseSettings(
                url=self.get(
                    "DATABASE_URL",
                    "postgresql+psycopg://user:password@localhost:5432/songdb",
                ),
                pool_size=self._int("DATABASE_POOL_SIZE", 5),
                max_overflow=self._int("DATABASE_MAX_OVERFLOW", 5),
            ),
            api=ApiSettings(
                spotify_client_id=self.get("SPOTIFY_CLIENT_ID", ""),
                spotify_client_secret=self.get("SPOTIFY_CLIENT_SECRET", ""),
                acoustid_api_key=self.get("ACOUSTID_API_KEY", ""),
            ),
            scoring=ScoringSettings(
                threshold=self._float("SCORING_THRESHOLD", 0.5),
                itunes_prefer_album=self.get_bool("ITUNES_PREFER_ALBUM", False),
                itunes_prefer_explicit=self.get_bool("ITUNES_PREFER_EXPLICIT", True),
                ytmusic_accept=self._float("YTMUSIC_ACCEPT", 0.80),
                ytmusic_fallback=self._float("YTMUSIC_FALLBACK", 0.65),
                acoustid_min_score=self._float("ACOUSTID_MIN_SCORE", 0.70),
            ),
            pipeline=PipelineSettings(
                use_mb=self.get_bool("PIPELINE_USE_MB", True),
                use_spotify=self.get_bool("PIPELINE_USE_SPOTIFY", False),
                metadata_cache=self.get_bool("PIPELINE_METADATA_CACHE", True),
            ),
            ytdlp=YtdlpSettings(
                player_clients=self._csv("YTDLP_PLAYER_CLIENTS", ()),
                cookies_file=self.get("YTDLP_COOKIES_FILE", ""),
                cookies_from_browser=self.get("YTDLP_COOKIES_FROM_BROWSER", ""),
                proxy=self.get("YTDLP_PROXY", ""),
                cookies_enabled=self.get_bool("YTDLP_COOKIES_ENABLED", False),
                audio_quality=self._int("YTDLP_AUDIO_QUALITY", 160),
            ),
            recorder=RecorderSettings(
                bitrate=self._int("RECORDER_BITRATE", 320),
                sink=self.get("RECORDER_SINK", ""),
                output_dir=self.get("RECORDER_OUTPUT_DIR", ""),
                isolate_app=self.get_bool("RECORDER_ISOLATE_APP", True),
                silence_threshold=self.get("RECORDER_SILENCE_THRESHOLD", "-60dB"),
                poll_interval=self._float("RECORDER_POLL_INTERVAL", 0.2),
                delay_between_tracks=self._float("RECORDER_DELAY_BETWEEN_TRACKS", 1.5),
                max_ad_retries=self._int("RECORDER_MAX_AD_RETRIES", 5),
                max_track_retries=self._int("RECORDER_MAX_TRACK_RETRIES", 3),
                min_valid_file_size=self._int("RECORDER_MIN_VALID_FILE_SIZE", 10_240),
                player=self.get("RECORDER_PLAYER", "spotify"),
            ),
            logging=LoggingSettings(
                file=self.get("LOG_FILE", "execution.log"),
                level=self.get("LOG_LEVEL", ""),
                max_bytes=self._int("LOG_MAX_BYTES", 5_000_000),
                backup_count=self._int("LOG_BACKUP_COUNT", 3),
                json=self.get_bool("LOG_JSON", False),
                module_levels=self._module_levels(),
            ),
        )
