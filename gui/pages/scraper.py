"""Pagina Scraper: esegue scraper.py come processo figlio."""
from __future__ import annotations

import logging

from PySide6.QtWidgets import QLabel, QLineEdit, QPushButton, QWidget

from gui import core
from gui.proc import Proc
from gui.widgets import bind, col, mark_invalid, row

LOG = logging.getLogger("ScariMusicBot")


class ScraperTab(QWidget):
    def __init__(self, bridge):
        super().__init__()
        self.bridge, self.proc = bridge, Proc(bridge)
        self.url = QLineEdit()
        self.url.setPlaceholderText(
            "https://music.apple.com/us/(album|artist)/..."
        )
        self.tok = QLineEdit()
        self.tok.setPlaceholderText(
            "Bearer token (vuoto = AMP_BEARER_TOKEN / default)"
        )
        self.tok.setEchoMode(QLineEdit.EchoMode.Password)
        self.go = QPushButton("Scrape")
        self.stop = QPushButton("Annulla")

        col(
            self,
            QLabel("URL Apple Music"),
            self.url,
            QLabel("Bearer token"),
            self.tok,
            row(self.go, self.stop, spacing=10),
        )
        bind(self.proc, self.go, self.stop)
        self.go.clicked.connect(self.start)

    def start(self):
        u = self.url.text().strip()
        valid = "music.apple.com" in u and (
            "/album/" in u or "/artist/" in u
        )
        mark_invalid(self.url, not valid)
        if not valid:
            LOG.error("URL Apple Music non valida")
            return
        self.proc.start("scraper.py", u, "--token", self.tok.text().strip())
