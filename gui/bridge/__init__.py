"""Bridge Python <-> QML per la GUI ScariMusicBot.

Espone i servizi di dominio (coda job, log, settings, catalogo, connettivita')
tramite ``setContextProperty`` in modo che QML possa guidare l'applicazione
senza conoscere i dettagli del core ``bot/``.
"""

from gui.bridge.context import BridgeContext
from gui.bridge.config_service import build_config
from gui.bridge.jobs import (
    Job,
    JobKind,
    JobModel,
    JobQueue,
    JobState,
    TrackItem,
    TrackModel,
)
from gui.bridge.logs import LogModel
from gui.bridge.runners import DownloadRunner, ProcessRunner, VarRunner

__all__ = [
    "BridgeContext",
    "build_config",
    "Job",
    "JobKind",
    "JobModel",
    "JobQueue",
    "JobState",
    "TrackItem",
    "TrackModel",
    "LogModel",
    "DownloadRunner",
    "ProcessRunner",
    "VarRunner",
]
