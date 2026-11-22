"""Impostazioni: schema dichiarativo, lettura/scrittura .env, valori effettivi, test connessione.

Schema dichiarativo derivato da ``bot.config.loader.AppConfig``: ogni voce ha
``key, label, group, type, default, hint, secret, restart_needed``.
Scrittura tramite ``dotenv.set_key`` (preserva commenti e righe), poi
``os.environ[key] = value``; file con permessi ``0600``. I segreti non vengono
mai loggati né passati come argomenti CLI.

Esposto a QML come context property ``Settings``.
"""

from __future__ import annotations

import json
import os
import stat
from typing import Any, Optional

from dotenv import set_key, unset_key
from PySide6.QtCore import QObject, Signal, Slot, Property

from bot.cli import redacted_config
from bot.config.loader import AppConfig, ConfigLoader
from gui.bridge.connectivity import test_database, test_spotify


# Chiavi considerate segrete: mai in chiaro nella UI, mai nei log, mai in argv.
SECRETS = frozenset(
    {"DATABASE_URL", "SPOTIFY_CLIENT_SECRET", "ACOUSTID_API_KEY"}
)

# Tipi QML accettati: str | int | float | bool | csv | choice | path | secret
MASK = "••••••••"


def _secret_mask(value: Optional[str]) -> str:
    if not value:
        return ""
    return MASK


class SettingsField:
    """Una voce dello schema impostazioni."""

    def __init__(
        self,
        key: str,
        label: str,
        group: str,
        ftype: str,
        default: Any,
        hint: str = "",
        secret: bool = False,
        restart_needed: bool = False,
        choices: Optional[list[str]] = None,
        min_val: Optional[float] = None,
        max_val: Optional[float] = None,
    ) -> None:
        self.key = key
        self.label = label
        self.group = group
        self.type = ftype
        self.default = default
        self.hint = hint
        self.secret = secret
        self.restart_needed = restart_needed
        self.choices = choices or []
        self.min_val = min_val
        self.max_val = max_val

    def to_dict(self, current: Any, env_source: str) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "group": self.group,
            "type": self.type,
            "default": self.default,
            "hint": self.hint,
            "secret": self.secret,
            "restartNeeded": self.restart_needed,
            "choices": self.choices,
            "minVal": self.min_val,
            "maxVal": self.max_val,
            # Valore esposto a QML: mascherato se segreto.
            "value": _secret_mask(current) if self.secret else current,
            "envSource": env_source,  # ".env" | "ambiente" | "default"
        }


class SettingsBridge(QObject):
    """Ponte impostazioni <-> QML.

    Segnali:
    - ``changed()``: una chiave è stata scritta/rimossa.
    - ``error(str)``: errore di scrittura/validazione/test.
    - ``testResult(str)``: risultato di un test connessione (JSON).
    """

    changed = Signal()
    error = Signal(str)
    testResult = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._loader = ConfigLoader()

    # ---- schema dichiarativo ----

    @Slot(result=str)
    def schemaJson(self) -> str:
        """JSON dello schema impostazioni (gruppi + campi), valori attuali."""
        return json.dumps(self._build_schema(), ensure_ascii=False, indent=2)

    def _env_source(self, key: str) -> str:
        """Dove risiede attualmente il valore della chiave."""
        if key in os.environ and os.environ[key]:
            # Nota: non sappiamo se viene da .env caricato o da ambiente; .env
            # viene caricato dal loader con override=False, quindi se c'è in
            # os.environ può essere entrambe. Segnaliamo ".env" se il file
            # esiste e contiene la chiave, altrimenti "ambiente".
            env_path = self._loader.env_path
            if os.path.exists(env_path):
                try:
                    with open(env_path, "r", encoding="utf-8") as f:
                        for line in f:
                            line = line.strip()
                            if line and not line.startswith("#"):
                                k = line.split("=", 1)[0].strip()
                                if k == key:
                                    return ".env"
                except OSError:
                    pass
            return "ambiente"
        return "default"

    def _build_schema(self) -> list[dict[str, Any]]:
        cfg = self._loader.load()
        fields: list[SettingsField] = [
            # --- App ---
            SettingsField("APP_NAME", "Nome applicazione", "app", "str", "ScariMusicBot", restart_needed=True),
            SettingsField("APP_VERSION", "Versione", "app", "str", cfg.app.version, restart_needed=True),
            SettingsField("APP_DOWNLOAD_COUNTRY", "Paese predefinito", "app", "str", "US", hint="Es. US, IT, GB"),
            SettingsField("APP_DEBUG", "Log DEBUG", "app", "bool", False),
            SettingsField("APP_OUTPUT_DIR", "Cartella di output", "app", "path", "test_itunes"),
            SettingsField("APP_INPUT_FILE", "File di input", "app", "path", "input.txt"),
            SettingsField("APP_DOWNLOAD_WORKERS", "Worker download", "app", "int", 3, min_val=1),
            SettingsField("APP_TAG_WORKERS", "Worker tag", "app", "int", 8, min_val=1),
            # --- Rete ---
            SettingsField("NETWORK_USER_AGENT", "User-Agent", "rete", "str", "ScariMusicBot/5.0"),
            SettingsField("NETWORK_TIMEOUT", "Timeout generico (s)", "rete", "int", 30, min_val=1),
            SettingsField("NETWORK_RETRIES", "Retry HTTP", "rete", "int", 3, min_val=0),
            SettingsField("NETWORK_ITUNES_MIN_INTERVAL", "Intervallo minimo iTunes (s)", "rete", "float", 1.0, min_val=0),
            SettingsField("NETWORK_ITUNES_FALLBACK_COUNTRIES", "Paesi fallback iTunes", "rete", "csv", ["GB", "CA"]),
            SettingsField("NETWORK_COVER_TIMEOUT", "Timeout copertine (s)", "rete", "int", 30, min_val=1),
            SettingsField("NETWORK_DOWNLOAD_TIMEOUT", "Timeout download (s)", "rete", "int", 1000, min_val=1),
            SettingsField("NETWORK_TAG_TIMEOUT", "Timeout tag (s)", "rete", "int", 120, min_val=1),
            SettingsField("MUSICBRAINZ_BASE", "Base URL MusicBrainz", "rete", "str", "https://musicbrainz.org/ws/2"),
            # --- Database ---
            SettingsField("DATABASE_URL", "URL database", "database", "str", "", secret=True, hint="PostgreSQL (es. Neon pooler)"),
            SettingsField("DATABASE_POOL_SIZE", "Pool size DB", "database", "int", 5, min_val=1),
            SettingsField("DATABASE_MAX_OVERFLOW", "Max overflow DB", "database", "int", 5, min_val=0),
            # --- API ---
            SettingsField("SPOTIFY_CLIENT_ID", "Spotify Client ID", "api", "str", ""),
            SettingsField("SPOTIFY_CLIENT_SECRET", "Spotify Client Secret", "api", "str", "", secret=True),
            SettingsField("ACOUSTID_API_KEY", "Chiave AcoustID", "api", "str", "", secret=True),
            # --- Scoring ---
            SettingsField("SCORING_THRESHOLD", "Soglia matching", "scoring", "float", 0.5, min_val=0, max_val=1),
            SettingsField("ITUNES_PREFER_ALBUM", "Preferisci album su iTunes", "scoring", "bool", False),
            SettingsField("ITUNES_PREFER_EXPLICIT", "Preferisci versioni explicit", "scoring", "bool", True),
            SettingsField("YTMUSIC_ACCEPT", "Soglia accettazione YT Music", "scoring", "float", 0.80, min_val=0, max_val=1),
            SettingsField("YTMUSIC_FALLBACK", "Soglia fallback YT Music", "scoring", "float", 0.65, min_val=0, max_val=1),
            SettingsField("ACOUSTID_MIN_SCORE", "Soglia minima AcoustID", "scoring", "float", 0.70, min_val=0, max_val=1),
            # --- Pipeline ---
            SettingsField("PIPELINE_USE_MB", "Usa MusicBrainz", "pipeline", "bool", True),
            SettingsField("PIPELINE_USE_SPOTIFY", "Usa Spotify", "pipeline", "bool", False),
            SettingsField("PIPELINE_METADATA_CACHE", "Cache metadati", "pipeline", "bool", True),
            # --- yt-dlp ---
            SettingsField("YTDLP_PLAYER_CLIENTS", "Player client yt-dlp", "yt-dlp", "csv", []),
            SettingsField("YTDLP_COOKIES_FILE", "File cookie yt-dlp", "yt-dlp", "path", ""),
            SettingsField("YTDLP_COOKIES_FROM_BROWSER", "Cookie da browser", "yt-dlp", "str", ""),
            SettingsField("YTDLP_PROXY", "Proxy yt-dlp", "yt-dlp", "str", ""),
            SettingsField("YTDLP_COOKIES_ENABLED", "Abilita cookie", "yt-dlp", "bool", False),
            SettingsField("YTDLP_AUDIO_QUALITY", "Qualità audio (kbps)", "yt-dlp", "int", 160, min_val=0),
            # --- Recorder ---
            SettingsField("RECORDER_BITRATE", "Bitrate recorder (kbps)", "recorder", "int", 320, min_val=1),
            SettingsField("RECORDER_SINK", "Sink PulseAudio", "recorder", "str", ""),
            SettingsField("RECORDER_OUTPUT_DIR", "Cartella output recorder", "recorder", "path", ""),
            SettingsField("RECORDER_ISOLATE_APP", "Isola app recorder", "recorder", "bool", True),
            SettingsField("RECORDER_SILENCE_THRESHOLD", "Soglia silenzio", "recorder", "str", "-60dB"),
            SettingsField("RECORDER_POLL_INTERVAL", "Poll interval (s)", "recorder", "float", 0.2, min_val=0),
            SettingsField("RECORDER_DELAY_BETWEEN_TRACKS", "Delay tra tracce (s)", "recorder", "float", 1.5, min_val=0),
            SettingsField("RECORDER_MAX_AD_RETRIES", "Max retry pubblicità", "recorder", "int", 5, min_val=1),
            SettingsField("RECORDER_MAX_TRACK_RETRIES", "Max retry traccia", "recorder", "int", 3, min_val=1),
            SettingsField("RECORDER_MIN_VALID_FILE_SIZE", "Dimensione minima file (byte)", "recorder", "int", 10240, min_val=0),
            SettingsField("RECORDER_PLAYER", "Player", "recorder", "str", "spotify"),
            # --- Log ---
            SettingsField("LOG_FILE", "File di log", "log", "path", "execution.log"),
            SettingsField("LOG_LEVEL", "Livello di log", "log", "choice", "", choices=["DEBUG", "INFO", "WARNING", "ERROR"]),
            SettingsField("LOG_MAX_BYTES", "Max byte log", "log", "int", 5_000_000, min_val=1),
            SettingsField("LOG_BACKUP_COUNT", "Backup log", "log", "int", 3, min_val=0),
            SettingsField("LOG_JSON", "Log JSON", "log", "bool", False),
            SettingsField("LOG_MODULE_LEVELS", "Livelli per modulo", "log", "str", "", hint='Es. bot.providers=DEBUG,bot.pipeline=INFO'),
        ]

        # Raggruppa e arricchisce con valore attuale.
        groups: dict[str, list[dict[str, Any]]] = {}
        for f in fields:
            current = self._raw_value(f.key)
            entry = f.to_dict(current, self._env_source(f.key))
            groups.setdefault(f.group, []).append(entry)

        # Ordine gruppi stabile.
        group_order = [
            "app", "rete", "database", "api", "scoring", "pipeline",
            "yt-dlp", "recorder", "log",
        ]
        ordered = []
        for g in group_order:
            if g in groups:
                ordered.append({"group": g, "fields": groups[g]})
        for g, fs in groups.items():
            if g not in group_order:
                ordered.append({"group": g, "fields": fs})
        return ordered

    def _raw_value(self, key: str) -> Any:
        """Valore attuale (vero, anche per segreti) dal config caricato."""
        try:
            cfg = self._loader.load()
        except Exception:
            return ""
        # Naviga campi dataclass per trovare il valore; fallback su os.environ.
        for section in ("app", "network", "database", "api", "scoring", "pipeline", "ytdlp", "recorder", "logging"):
            obj = getattr(cfg, section, None)
            if obj is None:
                continue
            for field_name in os.environ and []:  # placeholder
                pass
            # Cerca attributo con nome uguale alla chiave (senza prefisso sezione).
            # Le chiavi env sono tipo APP_DEBUG -> sezione app, campo debug.
            prefix = section.upper() + "_"
            if key.startswith(prefix):
                attr = key[len(prefix):].lower()
                if hasattr(obj, attr):
                    return getattr(obj, attr)
        return os.environ.get(key, "")

    # ---- lettura/scrittura ----

    @Slot(str, result=str)
    def fieldValue(self, key: str) -> str:
        """Valore attuale di una chiave (mascherato se segreto)."""
        current = self._raw_value(key)
        if key in SECRETS:
            return _secret_mask(current)
        return current

    @Slot(str, str, result=str)
    def set(self, key: str, value: str) -> str:
        """Scrive una chiave su .env e aggiorna l'ambiente del processo."""
        env_path = self._loader.env_path
        try:
            set_key(env_path, key, value, quote_mode="always")
        except Exception as exc:  # noqa: BLE001
            msg = f"Errore scrittura .env: {exc}"
            self.error.emit(msg)
            return msg
        os.environ[key] = value
        try:
            os.chmod(env_path, stat.S_IRUSR | stat.S_IWUSR)  # 0600
        except OSError:
            pass
        self.changed.emit()
        return ""

    @Slot(str, result=str)
    def unset(self, key: str) -> str:
        """Rimuove una chiave da .env e dall'ambiente del processo."""
        env_path = self._loader.env_path
        try:
            unset_key(env_path, key)
        except Exception as exc:  # noqa: BLE001
            msg = f"Errore rimozione .env: {exc}"
            self.error.emit(msg)
            return msg
        os.environ.pop(key, None)
        self.changed.emit()
        return ""

    @Slot(result=str)
    def effectiveValues(self) -> str:
        """JSON di ``redacted_config`` della config attuale (sola lettura)."""
        try:
            cfg = self._loader.load()
            return json.dumps(redacted_config(cfg), ensure_ascii=False, indent=2)
        except Exception as exc:  # noqa: BLE001
            return json.dumps({"errore": str(exc)}, ensure_ascii=False)

    @Slot(result=str)
    def buildConfig(self) -> str:
        """Valida la config attuale; restituisce "" se ok, altrimenti il messaggio di errore."""
        try:
            cfg = self._loader.load()
            cfg.validate(require_input=False, require_recorder=False)
            return ""
        except Exception as exc:  # noqa: BLE001
            msg = str(exc)
            self.error.emit(msg)
            return msg

    # ---- test connessione ----

    @Slot()
    def testDatabase(self) -> None:
        """Testa la connessione al DATABASE_URL attuale."""
        cfg = self._loader.load()
        url = cfg.database.url

        async def _run() -> None:
            result = await test_database(url)
            self.testResult.emit(
                json.dumps(
                    {"target": "database", "ok": result.ok, "message": result.message},
                    ensure_ascii=False,
                )
            )

        # qasync: il loop sta già girando, pianifichiamo la coroutine.
        try:
            import asyncio as _asyncio

            _asyncio.ensure_future(_run())
        except Exception as exc:  # noqa: BLE001
            self.testResult.emit(
                json.dumps(
                    {"target": "database", "ok": False, "message": f"{type(exc).__name__}: {exc}"},
                    ensure_ascii=False,
                )
            )

    @Slot(str, str)
    def testSpotify(self, client_id: str, client_secret: str) -> None:
        """Testa le credenziali Spotify (Client Credentials flow)."""

        async def _run() -> None:
            result = await test_spotify(client_id, client_secret)
            self.testResult.emit(
                json.dumps(
                    {"target": "spotify", "ok": result.ok, "message": result.message},
                    ensure_ascii=False,
                )
            )

        try:
            import asyncio as _asyncio

            _asyncio.ensure_future(_run())
        except Exception as exc:  # noqa: BLE001
            self.testResult.emit(
                json.dumps(
                    {"target": "spotify", "ok": False, "message": f"{type(exc).__name__}: {exc}"},
                    ensure_ascii=False,
                )
            )
