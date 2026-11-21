from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import os

os.environ.setdefault("QT_API", "pyside6")

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QPlainTextEdit

from bot.cli import apply_overrides
from bot.config.loader import ConfigError, ConfigLoader
from bot.config.logging_setup import LoggerSetup
from bot.models.song import SongStatus
from bot.orchestrator import BotOrchestrator

LOG = logging.getLogger("ScariMusicBot")
_FIN = (SongStatus.DONE, SongStatus.ERROR)

# ---------- config (riusa apply_overrides della CLI) ----------
_NS = dict(
    input_file=None,
    single_link=None,
    output_dir=None,
    country=None,
    workers_download=None,
    workers_tag=None,
    no_db=False,
    no_spotify=False,
    record_spotify=None,
    record_file=None,
    debug=False,
)


def make_config(**over):
    cfg = apply_overrides(
        ConfigLoader().load(), argparse.Namespace(**{**_NS, **over})
    )
    cfg.validate(
        require_input=False, require_recorder=bool(over.get("record_spotify"))
    )
    return cfg


def safe_config(**over):
    try:
        return make_config(**over)
    except ConfigError as e:
        LOG.error("Config non valida: %s", e)
        return None


# ---------- log -> Qt ----------
class LogBridge(QObject):
    text = Signal(str)


class _Handler(logging.Handler):
    def __init__(self, bridge):
        super().__init__()
        self.bridge = bridge
        self.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))

    def emit(self, r):
        # SongMeta.dump_meta logga un dump completo a livello ERROR per ogni song: escluso.
        if r.getMessage().startswith("[SongMeta] dump"):
            return
        self.bridge.text.emit(self.format(r))


def setup_logging(cfg, bridge):
    LoggerSetup.configure(cfg.logging, debug_mode=cfg.app.debug)  # console + file (execution.log, rotante)
    bot = logging.getLogger("bot")
    # I moduli bot.* non sono figli di "ScariMusicBot": riusa il suo QueueHandler
    # (console + file) cosi' finiscono anch'essi in execution.log.
    for qh in list(LOG.handlers):
        bot.addHandler(qh)
    h = _Handler(bridge)  # GUI: in aggiunta, non al posto del file
    for lg in (LOG, bot):
        lg.addHandler(h)
        if lg.level == logging.NOTSET or lg.level > logging.INFO:
            lg.setLevel(logging.INFO)


class LogView(QPlainTextEdit):
    def __init__(self, bridge):
        super().__init__()
        self.setReadOnly(True)
        self.setMaximumBlockCount(5000)
        self._buf: list[str] = []
        bridge.text.connect(self._push)
        t = QTimer(self)
        t.timeout.connect(self._flush)
        t.start(150)

    def _push(self, s):
        self._buf.append(s)

    def _flush(self):
        if self._buf:
            self.appendPlainText("\n".join(self._buf))
            self._buf.clear()


class SigWriter:
    """File-like per catturare print() di scraper.py."""
    def __init__(self, bridge):
        self.b = bridge

    def write(self, s):
        if s.strip():
            self.b.text.emit(s.strip())
        return len(s)

    def flush(self):
        pass


# ---------- runner: un job alla volta, annullabile ----------
_RUNNERS: set["Runner"] = set()


class Runner(QObject):
    busy = Signal(bool)

    def __init__(self):
        super().__init__()
        _RUNNERS.add(self)
        self.loop = asyncio.get_event_loop()  # il QEventLoop impostato in main()
        self.task: asyncio.Task | None = None

    def start(self, coro, on_done=None) -> bool:
        if self.task and not self.task.done():
            coro.close()
            return False
        self.task = self.loop.create_task(coro)
        self.busy.emit(True)
        self.task.add_done_callback(lambda t: self._done(t, on_done))
        return True

    def _done(self, t, cb):
        _RUNNERS.discard(self)
        self.busy.emit(False)
        if t.cancelled():
            LOG.warning("Job annullato")
        elif t.exception():
            LOG.error("Job fallito", exc_info=t.exception())
        elif cb:
            cb(t.result())

    def cancel(self):
        if self.task and not self.task.done():
            self.task.cancel()


async def shutdown_runners():
    """Annulla tutti i job attivi e attende che le task terminino
    prima che il loop qasync si fermi (evita warning asyncio alla chiusura)."""
    for r in list(_RUNNERS):
        r.cancel()
    pending = [r.task for r in list(_RUNNERS) if r.task and not r.task.done()]
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)
    _RUNNERS.clear()


# ---------- job ----------
async def run_download(cfg, urls, progress):
    orch = BotOrchestrator(cfg, LOG)
    urls = [u for u in urls if orch._is_youtube_url(u)]
    if not urls:
        LOG.warning("Nessuna URL YouTube valida")
        return 0, 0
    await asyncio.to_thread(orch._ensure_dirs)
    progress(0, 0)  # barra indeterminata
    songs = await orch._download_all(urls)
    if not songs:
        return 0, 0

    async def poll():  # nessun callback per-song nel core: si legge song.status
        while True:
            progress(sum(s.status in _FIN for s in songs), len(songs))
            await asyncio.sleep(0.4)

    t = asyncio.create_task(poll())
    try:
        await orch.process_songs(songs)
    finally:
        t.cancel()
    progress(len(songs), len(songs))
    return sum(s.status is SongStatus.DONE for s in songs), len(songs)


async def run_recorder(cfg):
    from bot.recorder.runner import RecorderRunner

    return await RecorderRunner(cfg, LOG).run()


async def run_var(cfg, args):
    from var import _run  # var.py in root

    return await _run(args, cfg, LOG)


async def run_scraper(url, token, bridge):
    import scraper  # richiede CWD = root (load_dotenv("bot/.env"))

    w = SigWriter(bridge)
    tok = token or os.getenv("AMP_BEARER_TOKEN") or scraper.DEFAULT_BEARER_TOKEN
    with contextlib.redirect_stdout(w), contextlib.redirect_stderr(w):
        await scraper.run(url, tok)
