from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys

os.environ.setdefault("QT_API", "pyside6")

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QTextCursor
from PySide6.QtWidgets import QApplication, QPlainTextEdit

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
        self._autoscroll = True
        bridge.text.connect(self._push)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._flush)
        self._timer.start(150)
        self._bridge = bridge

    def stop(self):
        """Ferma il timer e scollega il bridge: nessun override Python di Qt
        può più fire dopo la chiamata, evitando che Shiboken abortisca
        (storePythonOverrideErrorOrPrint -> SIGABRT) durante l'uscita."""
        try:
            self._timer.stop()
            self._bridge.text.disconnect(self._push)
        except Exception:
            pass

    def closeEvent(self, event: QCloseEvent) -> None:
        """Ferma il timer e scollega il bridge prima della distruzione, così
        nessun callback può fire su un oggetto già in fase di pulizia."""
        self.stop()
        super().closeEvent(event)

    def _push(self, s):
        self._buf.append(s)

    def _flush(self):
        """Svuota il buffer di log nel QPlainTextEdit.

        Durante la chiusura dell'interprete (`sys.is_finalizing()`) non si
        toccano oggetti Qt: un override Python di Qt che fire in quel momento
        farebbe abortire Shiboken (storePythonOverrideErrorOrPrint -> SIGABRT).
        Le altre eccezioni vengono catturate internamente per lo stesso motivo."""
        if sys.is_finalizing():
            self._buf.clear()
            return
        try:
            if self._buf:
                self.appendPlainText("\n".join(self._buf))
                self._buf.clear()
                if self._autoscroll:
                    cursor = self.textCursor()
                    cursor.movePosition(QTextCursor.MoveOperation.End)
                    self.setTextCursor(cursor)
                    self.ensureCursorVisible()
        except Exception:
            self._buf.clear()

    def set_autoscroll(self, enabled: bool) -> None:
        self._autoscroll = enabled

    def copy_log(self) -> None:
        QApplication.clipboard().setText(self.toPlainText())

    def clear_log(self) -> None:
        self.clear()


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
        """Callback alla fine di un task asyncio.

        Emette segnali Qt e chiama il callback di completamento. Ogni
        eccezione viene catturata: un errore qui si propagherebbe attraverso
        i segnali Qt fino a Shiboken, provocando SIGABRT."""
        try:
            self.busy.emit(False)
        except Exception:
            pass
        try:
            if t.cancelled():
                LOG.warning("Job annullato")
            elif t.exception():
                LOG.error("Job fallito", exc_info=t.exception())
            elif cb:
                cb(t.result())
        except BaseException as e:
            LOG.error("Errore nel callback di fine job: %s", e)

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


async def run_var(cfg, args):
    from var import _run  # var.py in root

    try:
        return await _run(args, cfg, LOG)
    except SystemExit as e:
        # SystemExit (es. album non trovato nel DB) non deve diventare
        # eccezione del task asyncio: durante lo shutdown di PySide6
        # verrebbe stampata da _PyErr_PrintEx -> handle_system_exit ->
        # Py_Exit, provocando SIGABRT. La convertiamo in un errore
        # registrato con codice di uscita 1.
        LOG.error("Var: %s", e)
        return 1
