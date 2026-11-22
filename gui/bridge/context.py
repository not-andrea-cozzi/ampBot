"""BridgeContext: istanzia e collega tutti i bridge della GUI.

Viene usato da ``gui/app.py`` per esporre gli oggetti di dominio a QML tramite
``setContextProperty``:

    {
        "Jobs": JobQueue,        # coda job + modelli
        "Logs": LogModel,        # modello log
        "AppBridge": AppBridge,  # ultimo messaggio barra di stato
        "Settings": SettingsBridge,
        "Catalog": CatalogBridge,
    }
"""

from __future__ import annotations

import logging
from typing import Optional

from PySide6.QtCore import QObject

from gui.bridge.config_service import build_config
from gui.bridge.connectivity import test_database, test_spotify
from gui.bridge.jobs import JobQueue, JobKind
from gui.bridge.logs import AppBridge, GuiLogHandler, LogModel
from gui.bridge.runners import DownloadRunner, ProcessRunner, VarRunner
from gui.bridge.settings import SettingsBridge
from gui.bridge.catalog import CatalogBridge

from bot.config.loader import ConfigLoader
from bot.orchestrator import BotOrchestrator


class BridgeContext(QObject):
    """Contiene tutti i servizi bridge e li espone a QML."""

    def __init__(self) -> None:
        super().__init__()
        self.logs = LogModel()
        self.jobs = JobQueue()
        self.app_bridge = AppBridge()

        # Handler GUI sui logger di dominio: i record finiscono in LogModel.
        gui_handler = GuiLogHandler(self.logs, source="gui")
        root_logger = logging.getLogger()
        root_logger.addHandler(gui_handler)
        for name in ("ScariMusicBot", "bot"):
            lg = logging.getLogger(name)
            lg.addHandler(gui_handler)

        # Runner in-process.
        self.download_runner = DownloadRunner()
        self.var_runner = VarRunner()
        self.jobs.register_runner(JobKind.DOWNLOAD, self.download_runner.run)
        self.jobs.register_runner(JobKind.VAR, self.var_runner.run)

        # Impostazioni e catalogo (il catalogo richiede la session_factory del DB).
        self.settings = SettingsBridge()
        self.catalog: Optional[CatalogBridge] = None

        # Runner a processo figlio (builder + parser).
        self._build_process_runners()

    # ---- runner processi figli ----

    def _build_process_runners(self) -> None:
        from gui.bridge.parsers import parse_recorder, parse_scraper

        def recorder_args(job) -> tuple[list[str], dict[str, str]]:
            ids = job.params.get("ids", [])
            return (["-m", "bot", "--record-spotify", *ids], {})

        def scraper_args(job) -> tuple[list[str], dict[str, str]]:
            url = job.params["url"]
            token = job.params.get("token") or ""
            extra = {"AMP_BEARER_TOKEN": token} if token else {}
            return (["scraper.py", url], extra)

        self.jobs.register_runner(
            JobKind.RECORDER,
            ProcessRunner(recorder_args, parse_recorder).run,
        )
        self.jobs.register_runner(
            JobKind.SCRAPER,
            ProcessRunner(scraper_args, parse_scraper).run,
        )

    def set_catalog(self, session_factory) -> None:
        """Collega il catalogo alla session_factory del DB (disponibile dopo aprire le risorse)."""
        self.catalog = CatalogBridge(session_factory)

    async def open_resources(self) -> None:
        """Apre le risorse del BotOrchestrator e imposta il catalogo (chiamato all'avvio GUI).

        Se il DB non è abilitato o non raggiungibile, il catalogo resta None:
        le pagine Catalogo/var mostreranno EmptyState (nessuna voce nascosta).
        """
        cfg = ConfigLoader().load()
        orch = BotOrchestrator(config=cfg, logger=None)
        resources = await orch._open_resources()
        self._resources = resources
        if resources.session_factory is not None:
            self.set_catalog(resources.session_factory)
            self.app_bridge.setLastMessage("Database connesso", "success")
        else:
            self.app_bridge.setLastMessage("Database non disponibile", "warning")

    async def close_resources(self) -> None:
        """Chiude le risorse aperte (engine DB)."""
        resources = getattr(self, "_resources", None)
        if resources is not None:
            try:
                await resources.aclose()
            except Exception:  # noqa: BLE001
                pass

    # ---- API esposta a QML ----

    def exposed(self) -> dict[str, QObject]:
        result: dict[str, QObject] = {
            "Jobs": self.jobs,
            "Logs": self.logs,
            "AppBridge": self.app_bridge,
            "Settings": self.settings,
        }
        if self.catalog is not None:
            result["Catalog"] = self.catalog
        return result

    async def dispose(self) -> None:
        """Chiude in ordine sicuro: log, job, engine DB."""
        await self.close_resources()
        self.logs._timer.stop()
        await self.jobs.shutdown()
        logging.getLogger("ScariMusicBot").handlers = [
            h for h in logging.getLogger("ScariMusicBot").handlers
            if not isinstance(h, GuiLogHandler)
        ]
