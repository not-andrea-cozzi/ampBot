import asyncio
import os
import signal
import sys

os.environ.setdefault("QT_API", "pyside6")  # noqa: E402  (deve precedere PySide6)

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDockWidget,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from qasync import QEventLoop

from bot.config.loader import ConfigError
from bot.database.session import create_engine, create_session_factory
from gui import core
from gui.app_state import state
from gui.pages import catalog, download, recorder, scraper, settings, var
from gui.theme import apply, apply_color_scheme


class MainWindow(QMainWindow):
    """Finestra principale: navigazione laterale + stack di pagine + log dock."""

    def __init__(self, pages, log_view, bridge):
        super().__init__()
        self.setWindowTitle("ScariMusicBot")
        self._pages = pages  # [(titolo, widget), ...]

        # ---------- navigazione laterale ----------
        self.nav = QListWidget()
        self.nav.setFixedWidth(170)
        self.nav.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        for title, _ in pages:
            self.nav.addItem(title)
        self.nav.setCurrentRow(0)

        # ---------- stack delle pagine ----------
        self.stack = QStackedWidget()
        for _, widget in pages:
            self.stack.addWidget(widget)

        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)

        central = QWidget()
        lay = QHBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.nav)
        lay.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        # ---------- log in dock richiudibile ----------
        self.log_dock = QDockWidget("Log", self)
        self.log_dock.setWidget(log_view)
        self.log_dock.setAllowedAreas(
            Qt.DockWidgetArea.BottomDockWidgetArea
            | Qt.DockWidgetArea.TopDockWidgetArea
        )
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.log_dock)

        # ---------- barra di stato ----------
        self.statusBar().showMessage("Pronto")

        # ---------- persistenza geometria ----------
        self._settings = QSettings("ScariMusicBot", "gui")
        if geom := self._settings.value("geometry"):
            self.restoreGeometry(geom)
        self.resize(900, 700)

    def set_status(self, msg: str) -> None:
        self.statusBar().showMessage(msg)

    def closeEvent(self, event):
        self._settings.setValue("geometry", self.saveGeometry())
        super().closeEvent(event)


def main() -> int:
    app = QApplication(sys.argv)
    apply(app)
    apply_color_scheme(app, dark=True)  # tema scuro di default
    loop = QEventLoop(app)
    asyncio.set_event_loop(loop)  # PRIMA di creare Runner/Tab

    try:
        cfg = core.make_config()
    except ConfigError as e:
        print(f"Configurazione non valida: {e}", file=sys.stderr)
        return 2

    bridge = core.LogBridge()
    core.setup_logging(cfg, bridge)

    # ---------- pagine ----------
    pages = [("Download", download.DownloadTab(state))]
    if sys.platform.startswith("linux"):
        pages.append(("Recorder", recorder.RecorderTab(bridge)))

    engine = None
    search = var_tab = None
    if cfg.database.enabled:
        engine = create_engine(cfg.database.url, pool_size=3, max_overflow=2)
        search = catalog.SearchTab(create_session_factory(engine))
        var_tab = var.VarTab(state)
        search.picked.connect(var_tab.set_cid)
        # Doppio click sul catalogo salta anche alla pagina "var".
        pages.append(("Catalogo", search))
        pages.append(("var", var_tab))

    pages.append(("Scraper", scraper.ScraperTab(bridge)))
    pages.append(("Impostazioni", settings.SettingsTab()))

    log_view = core.LogView(bridge)

    # Toolbar del log: copia, pulisci, interruttore autoscroll.
    log_toolbar = QHBoxLayout()
    log_toolbar.setContentsMargins(8, 4, 8, 4)
    log_toolbar.setSpacing(8)
    btn_copy = QPushButton("Copia log")
    btn_copy.clicked.connect(log_view.copy_log)
    btn_clear = QPushButton("Pulisci log")
    btn_clear.clicked.connect(log_view.clear_log)
    chk_autoscroll = QCheckBox("Autoscroll")
    chk_autoscroll.setChecked(True)
    chk_autoscroll.stateChanged.connect(
        lambda s: log_view.set_autoscroll(bool(s))
    )
    log_toolbar.addWidget(btn_copy)
    log_toolbar.addWidget(btn_clear)
    log_toolbar.addWidget(chk_autoscroll)
    log_toolbar.addStretch()

    log_container = QWidget()
    log_lay = QVBoxLayout(log_container)
    log_lay.setContentsMargins(0, 0, 0, 0)
    log_lay.setSpacing(0)
    log_lay.addLayout(log_toolbar)
    log_lay.addWidget(log_view, 1)

    win = MainWindow(pages, log_container, bridge)

    async def _shutdown():
        # Ferma il timer di LogView e scollega il bridge PRIMA di fermare il
        # loop: nessun override Python di Qt può fire durante la chiusura
        # dell'interprete, altrimenti Shiboken abortisce
        # (storePythonOverrideErrorOrPrint -> SIGABRT).
        log_view.stop()
        await core.shutdown_runners()
        if engine is not None:
            try:
                await engine.dispose()
            except Exception:
                pass
        loop.call_soon(loop.stop)

    app.aboutToQuit.connect(lambda: asyncio.ensure_future(_shutdown()))

    win.show()

    # Ctrl+C avvia lo shutdown grazioso (cancella i job, chiude il DB, ferma
    # il loop qasync) invece di sollevare KeyboardInterrupt dentro il loop Qt,
    # che può causare crash durante la pulizia di PySide6 all'uscita.
    loop.add_signal_handler(
        signal.SIGINT, lambda: asyncio.ensure_future(_shutdown())
    )

    try:
        loop.run_forever()
    finally:
        # Chiude il loop qasync e, soprattutto, arresta il default executor
        # (QThreadExecutor: i suoi worker sono QThread). Senza questa chiamata
        # i QThread restano in esecuzione e, all'uscita dell'interprete,
        # la loro distruzione genera "QThread: Destroyed while thread ...
        # is still running" e poi SIGABRT.
        loop.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
