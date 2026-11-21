from __future__ import annotations

import os
import signal
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, Signal

# Root del repo (cartella che contiene gui/, scraper.py, bot/, .env).
REPO_ROOT = Path(__file__).resolve().parents[1]


class Proc(QObject):
    """Esegue recorder/scraper come processo figlio (fallback QProcess).

    Sempre event-driven. Cancellazione con SIGINT (non terminate/SIGTERM):
    la CLI gestisce KeyboardInterrupt ed esegue i finally che scaricano i
    moduli PulseAudio (AppAudioRouter.stop) e rimettono il mute a 0.
    """

    busy = Signal(bool)

    def __init__(self, bridge):
        super().__init__()
        self.p = QProcess(self)
        self.p.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.p.readyRead.connect(lambda: bridge.text.emit(
            bytes(self.p.readAll()).decode(errors="replace").rstrip()))
        self.p.started.connect(lambda: self.busy.emit(True))
        self.p.finished.connect(lambda *_: self.busy.emit(False))

    def start(self, *args):
        """Es. start("-m", "bot", "--record-spotify", ID) oppure
        start("scraper.py", url, "--token", tok)."""
        if self.p.state() == QProcess.ProcessState.NotRunning:
            self.p.setWorkingDirectory(str(REPO_ROOT))
            self.p.start(sys.executable, ["-u", *args])

    def cancel(self):
        if self.p.state() != QProcess.ProcessState.NotRunning:
            os.kill(self.p.processId(), signal.SIGINT)
