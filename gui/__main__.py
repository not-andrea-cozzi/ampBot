import asyncio
import os
import sys

os.environ.setdefault("QT_API", "pyside6")

from PySide6.QtWidgets import QApplication, QTabWidget, QVBoxLayout, QWidget
from qasync import QEventLoop

from bot.config.loader import ConfigError
from bot.database.session import create_engine, create_session_factory
from gui import core, tabs


def main() -> int:
    app = QApplication(sys.argv)
    loop = QEventLoop(app)
    asyncio.set_event_loop(loop)  # PRIMA di creare qualsiasi Runner/Tab

    try:
        cfg = core.make_config()
    except ConfigError as e:
        print(f"Configurazione non valida: {e}", file=sys.stderr)
        return 2

    bridge = core.LogBridge()
    core.setup_logging(cfg, bridge)

    t = QTabWidget()
    t.addTab(tabs.DownloadTab(), "Download")
    if sys.platform.startswith("linux"):
        t.addTab(tabs.RecorderTab(bridge), "Recorder")

    engine = None
    if cfg.database.enabled:
        engine = create_engine(cfg.database.url, pool_size=3, max_overflow=2)
        search = tabs.SearchTab(create_session_factory(engine))
        var = tabs.VarTab()
        search.picked.connect(var.set_cid)
        t.addTab(search, "Catalogo")
        t.addTab(var, "var")
    t.addTab(tabs.ScraperTab(bridge), "Scraper")

    win = QWidget()
    win.setWindowTitle("ScariMusicBot")
    l = QVBoxLayout(win)
    l.addWidget(t, 3)
    l.addWidget(core.LogView(bridge), 2)
    win.resize(900, 700)
    win.show()

    async def _shutdown():
        await core.shutdown_runners()
        if engine is not None:
            try:
                await engine.dispose()
            except Exception:
                pass
        loop.call_soon(loop.stop)

    # Alla chiusura della finestra: cancella i job attivi, chiude l'engine DB
    # e ferma il loop SOLO dopo che lo shutdown è completato (evita warning
    # asyncio "loop is not the running loop" / "Task was destroyed but it is pending").
    app.aboutToQuit.connect(lambda: asyncio.ensure_future(_shutdown()))

    win.show()

    # loop.run_forever() avvia il loop Qt (guidato da qasync): i task asyncio
    # (download, tagging, recorder, scraper) girano dentro il loop finché
    # loop.stop() non viene chiamato dallo shutdown.
    loop.run_forever()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
