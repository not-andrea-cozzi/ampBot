"""Pagina Recorder (fallback QProcess, solo Linux): registra tracce Spotify."""
from __future__ import annotations

import logging

from PySide6.QtWidgets import QLabel, QPlainTextEdit, QPushButton, QWidget

from gui import core
from gui.proc import Proc
from gui.widgets import bind, col, mark_invalid, row

LOG = logging.getLogger("ScariMusicBot")


class RecorderTab(QWidget):
    def __init__(self, bridge):
        super().__init__()
        self.bridge, self.proc = bridge, Proc(bridge)
        self.ids = QPlainTextEdit()
        self.ids.setPlaceholderText(
            "Track ID / URL / URI Spotify, uno per riga"
        )
        self.go = QPushButton("Registra")
        self.stop = QPushButton("Stop")

        col(
            self,
            QLabel("Track ID / URL / URI Spotify"),
            self.ids,
            row(self.go, self.stop, spacing=10),
        )
        bind(self.proc, self.go, self.stop)
        self.go.clicked.connect(self.start)

    def start(self):
        ids = [
            x.strip() for x in self.ids.toPlainText().splitlines() if x.strip()
        ]
        if not ids:
            mark_invalid(self.ids, True)
            LOG.error("Nessun Track ID Spotify inserito")
            return
        mark_invalid(self.ids, False)
        # Esegue `python -u -m bot --record-spotify ID1 ID2 ...` come processo figlio.
        self.proc.start("-m", "bot", "--record-spotify", *ids)
