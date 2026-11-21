"""Utility del recorder: comandi esterni, parsing input e sink PulseAudio.

Le funzioni sono volutamente piccole e senza stato, così possono essere
testate senza Spotify, PulseAudio o ffmpeg installati.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional, Sequence, Tuple
from urllib.parse import unquote

logger = logging.getLogger("bot.recorder.utils")

# Un Track ID Spotify è un identificatore base62 di 22 caratteri.
_TRACK_ID_RE = re.compile(r"^[A-Za-z0-9]{22}$")
# Accetta URL web (anche con prefisso /intl-xx/) e URI spotify:track:.
_TRACK_URL_RE = re.compile(
    r"(?:open\.spotify\.com/(?:intl-[a-z-]+/)?track/|spotify:track:)"
    r"([A-Za-z0-9]{22})",
    re.IGNORECASE,
)

MONITOR_SUFFIX = ".monitor"
DEFAULT_SINK = "@DEFAULT_SINK@"
REQUIRED_COMMANDS: Tuple[str, ...] = ("playerctl", "pactl", "ffmpeg")


class RecorderError(RuntimeError):
    """Errore bloccante della modalità registrazione."""


# ---------------------------------------------------------------------------
# Comandi esterni
# ---------------------------------------------------------------------------


async def run_cmd(*args: str, timeout: float = 5.0) -> Tuple[int, str]:
    """Esegue un comando di sistema e restituisce `(returncode, stdout)`.

    Un timeout o un comando assente non sollevano: ritornano `(-1, "")`, così
    il chiamante può trattare l'errore come "dato non disponibile". Il processo
    viene sempre raccolto per evitare zombie.
    """
    proc: Optional[asyncio.subprocess.Process] = None
    try:
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        return proc.returncode or 0, stdout.decode("utf-8", errors="ignore").strip()
    except asyncio.TimeoutError:
        if proc is not None:
            try:
                proc.kill()
                await proc.wait()
            except Exception:  # noqa: BLE001 - best effort
                pass
        logger.debug("[Recorder] timeout (%ss) per %s", timeout, " ".join(args))
        return -1, ""
    except (FileNotFoundError, OSError) as exc:
        logger.debug("[Recorder] comando non eseguibile %s: %s", " ".join(args), exc)
        return -1, ""


def check_dependencies(commands: Sequence[str] = REQUIRED_COMMANDS) -> List[str]:
    """Restituisce i comandi mancanti sul PATH (lista vuota = tutto presente)."""
    return [name for name in commands if shutil.which(name) is None]


# ---------------------------------------------------------------------------
# Input: Track ID / URL / file
# ---------------------------------------------------------------------------


def extract_track_id(value: str) -> str:
    """Estrae un Track ID Spotify da ID nudo, URI o URL web.

    Ritorna stringa vuota se il valore non contiene un Track ID valido.
    I link brevi `spotify.link/...` non vengono risolti (richiederebbero rete):
    vanno espansi prima di passarli al recorder.
    """
    if not value:
        return ""

    text = value.strip()
    if not text:
        return ""

    # URL con escape percentuale (es. %3A) e URI spotify:track:<id>.
    for candidate in (text, unquote(text)):
        match = _TRACK_URL_RE.search(candidate)
        if match:
            return match.group(1)

    # Forma "track:<id>" usata da alcune UI.
    if text.lower().startswith("track:"):
        text = text.split(":", 1)[1].strip()

    return text if _TRACK_ID_RE.match(text) else ""


def read_track_ids(path: str) -> Tuple[List[str], List[str]]:
    """Legge un file con un Track ID/URL per riga.

    Righe vuote e commenti (`#`) vengono saltati. Ritorna `(validi, invalidi)`
    dove `invalidi` contiene le righe originali non riconosciute, così il
    chiamante può loggarle senza interrompere il batch.
    """
    valid: List[str] = []
    invalid: List[str] = []
    for raw in Path(path).expanduser().read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        track_id = extract_track_id(line)
        if track_id:
            valid.append(track_id)
        else:
            invalid.append(line)
    return valid, invalid


# ---------------------------------------------------------------------------
# PulseAudio
# ---------------------------------------------------------------------------


def monitor_to_sink(monitor_sink: str) -> str:
    """Trasforma `...sink.monitor` nel sink su cui applicare il mute."""
    sink = (monitor_sink or "").strip()
    if sink.endswith(MONITOR_SUFFIX):
        return sink[: -len(MONITOR_SUFFIX)]
    return sink or DEFAULT_SINK


async def resolve_monitor_sink(
    override: str = "",
    *,
    run: Callable[..., Awaitable[Tuple[int, str]]] = run_cmd,
) -> str:
    """Determina il monitor sink da registrare.

    Con `override` valorizzato: se è già un `.monitor` viene usato così com'è,
    altrimenti si aggiunge il suffisso. Senza override interroga
    `pactl get-default-sink` e, come fallback, `pactl info`.
    """
    if override:
        sink = override.strip()
        if sink and sink != DEFAULT_SINK:
            if sink.endswith(MONITOR_SUFFIX):
                return sink
            return sink + MONITOR_SUFFIX

    code, out = await run("pactl", "get-default-sink")
    if code == 0 and out.strip():
        return out.strip() + MONITOR_SUFFIX

    code, out = await run("pactl", "info")
    if code == 0:
        for line in out.splitlines():
            key, _, value = line.partition(":")
            if key.strip().lower() == "default sink" and value.strip():
                return value.strip() + MONITOR_SUFFIX

    raise RecorderError(
        "Impossibile determinare il monitor sink PulseAudio. "
        "Imposta RECORDER_SINK con il nome del sink (es. "
        "'alsa_output.pci-0000_00_1f.3.HiFi__Speaker__sink')."
    )


async def resolve_playback_sink(
    override: str = "",
    *,
    run: Callable[..., Awaitable[Tuple[int, str]]] = run_cmd,
) -> str:
    """Determina il sink di riproduzione (senza suffisso `.monitor`)."""
    monitor = await resolve_monitor_sink(override, run=run)
    return monitor_to_sink(monitor)


# ---------------------------------------------------------------------------
# Isolamento audio per applicazione
# ---------------------------------------------------------------------------

_SINK_INPUT_HEADER_RE = re.compile(r"^Sink Input #(\d+)")
_SINK_INPUT_SINK_RE = re.compile(r"^\s*Sink:\s*(\d+)\s*$")
_PROPERTY_RE = re.compile(r"^\s*([A-Za-z0-9_.-]+)\s*=\s*(.*)$")


def _unquote_property(value: str) -> str:
    text = (value or "").strip()
    if len(text) >= 2 and text.startswith('"') and text.endswith('"'):
        return text[1:-1]
    return text


def parse_sink_inputs(output: str) -> List[Dict[str, Any]]:
    """Estrae i sink-input da `pactl list sink-inputs`.

    Ritorna una lista di dict con `id`, `sink` e `properties` (mappa delle
    proprietà PulseAudio). Il parser è tollerante: le righe non riconosciute
    vengono ignorate, così funziona sia con PulseAudio che con PipeWire.
    """
    entries: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None
    for line in (output or "").splitlines():
        header = _SINK_INPUT_HEADER_RE.match(line)
        if header:
            current = {"id": int(header.group(1)), "sink": "", "properties": {}}
            entries.append(current)
            continue
        if current is None:
            continue
        sink = _SINK_INPUT_SINK_RE.match(line)
        if sink:
            current["sink"] = sink.group(1)
            continue
        prop = _PROPERTY_RE.match(line)
        if prop:
            current["properties"][prop.group(1).strip()] = _unquote_property(
                prop.group(2)
            )
    return entries


def find_sink_index(short_sinks: str, name: str) -> Optional[int]:
    """Trova l'indice di un sink nell'output di `pactl list short sinks`."""
    for line in (short_sinks or "").splitlines():
        columns = line.split("\t")
        if len(columns) >= 2 and columns[1] == name:
            try:
                return int(columns[0])
            except ValueError:
                return None
    return None


def matches_application(entry: Dict[str, Any], app_names: Sequence[str]) -> bool:
    """Dice se un sink-input appartiene a una delle applicazioni indicate."""
    names = [name.strip().lower() for name in app_names if name and name.strip()]
    if not names:
        return False

    properties = entry.get("properties") or {}
    app_name = str(properties.get("application.name", "")).lower()
    binary = str(properties.get("application.process.binary", "")).lower()

    # `media.name` (spesso il titolo della scheda nei browser) è volutamente
    # ignorato: una pagina che parla di Spotify non deve essere registrata.
    for name in names:
        if binary == name or app_name == name:
            return True
        if name in app_name or name in binary:
            return True
    return False


class AppAudioRouter:
    """Isola l'audio di una sola applicazione in un sink dedicato.

    Il sink reale continua a servire le altre applicazioni: si crea un sink
    nullo dedicato, si spostano lì i sink-input dell'app e si aggiunge un
    loopback verso il sink di riproduzione, così l'utente sente comunque il
    player mentre `ffmpeg` registra solo il monitor del sink dedicato.
    """

    def __init__(
        self,
        app_names: Sequence[str],
        playback_sink: str,
        logger: logging.Logger,
        *,
        run: Callable[..., Awaitable[Tuple[int, str]]] = run_cmd,
        sink_name: str = "",
    ) -> None:
        self.app_names = tuple(app_names)
        self.playback_sink = playback_sink or DEFAULT_SINK
        self.logger = logger
        self._run = run
        self._sink_name = sink_name or f"scari_rec_{os.getpid()}"
        self._monitor = ""
        self._null_module = ""
        self._loop_module = ""
        self._sink_index: Optional[int] = None
        self._moved: set[int] = set()
        self._last_routed: set[int] = set()

    @property
    def sink_name(self) -> str:
        return self._sink_name

    @property
    def monitor(self) -> str:
        return self._monitor

    @property
    def active(self) -> bool:
        return bool(self._null_module)

    @property
    def routed_inputs(self) -> Tuple[int, ...]:
        """Sink-input del player visti nell'ultimo `route()` sul sink isolato."""
        return tuple(sorted(self._last_routed))

    async def start(self) -> str:
        """Crea sink nullo + loopback e ritorna il monitor da registrare."""
        code, out = await self._run(
            "pactl", "load-module", "module-null-sink",
            f"sink_name={self._sink_name}",
            f"source_name={self._sink_name}.monitor",
            "sink_properties=device.description=ScariMusicBot-Recorder",
        )
        if code != 0 or not out.strip():
            raise RecorderError(
                "Impossibile creare il sink dedicato PulseAudio per isolare "
                f"l'audio di {', '.join(self.app_names)}."
            )
        self._null_module = out.strip()
        self._monitor = f"{self._sink_name}.monitor"

        code, out = await self._run(
            "pactl", "load-module", "module-loopback",
            f"source={self._monitor}",
            f"sink={self.playback_sink}",
            "latency_msec=50",
            "source_dont_move=true",
            "sink_dont_move=true",
        )
        if code != 0 or not out.strip():
            await self.stop()
            raise RecorderError(
                "Impossibile creare il loopback per continuare a sentire "
                f"{', '.join(self.app_names)} durante la registrazione."
            )
        self._loop_module = out.strip()
        code, out = await self._run("pactl", "list", "short", "sinks")
        if code == 0:
            self._sink_index = find_sink_index(out, self._sink_name)
        self.logger.info(
            f"[Recorder] Isolamento audio attivo: {self._monitor} "
            f"-> {self.playback_sink}"
        )
        return self._monitor

    async def route(self) -> List[int]:
        """Sposta nel sink dedicato i sink-input dell'app. Idempotente."""
        if not self.active:
            return []
        code, out = await self._run("pactl", "list", "sink-inputs")
        if code != 0:
            return []

        moved: List[int] = []
        routed: set[int] = set()
        for entry in parse_sink_inputs(out):
            if not matches_application(entry, self.app_names):
                continue
            sink_input = int(entry["id"])
            routed.add(sink_input)
            if self._sink_index is not None and entry.get("sink") == str(
                self._sink_index
            ):
                # Già sul sink isolato: lo registriamo come instradato, così
                # il chiamante sa che l'audio del player è presente.
                self._moved.add(sink_input)
                continue
            if sink_input in self._moved:
                continue
            code, _ = await self._run(
                "pactl", "move-sink-input", str(sink_input), self._sink_name
            )
            if code == 0:
                self._moved.add(sink_input)
                moved.append(sink_input)
            else:
                self.logger.debug(
                    f"[Recorder] Spostamento del sink-input {sink_input} fallito."
                )
        self._last_routed = routed
        if moved:
            self.logger.info(
                f"[Recorder] Audio isolato: sink-input {moved} -> {self._sink_name}"
            )
        return moved

    async def stop(self) -> None:
        """Scarica i moduli: i flussi tornano sul sink di default."""
        if self._loop_module:
            await self._run("pactl", "unload-module", self._loop_module)
            self._loop_module = ""
        if self._null_module:
            await self._run("pactl", "unload-module", self._null_module)
            self._null_module = ""
        self._sink_index = None
        self._moved.clear()
        self._last_routed.clear()
        self._monitor = ""


def clean_mpris_value(value: str) -> str:
    """Normalizza un valore MPRIS testuale (array resi come righe separate)."""
    text = (value or "").strip()
    # playerctl può separare i valori di un array con newline.
    if "\n" in text:
        text = ", ".join(part.strip() for part in text.splitlines() if part.strip())
    return text.strip()


def clean_mpris_artist(value: str) -> str:
    """Normalizza il campo artista, rimuovendo le parentesi di lista MPRIS."""
    text = clean_mpris_value(value)
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1].strip().replace("'", "").replace('"', "")
    return text
