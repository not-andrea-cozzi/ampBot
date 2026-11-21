"""Pagina Download: avvia lo scaricamento di URL YouTube."""
from __future__ import annotations

import logging

from PySide6.QtWidgets import (
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QWidget,
)

from gui import core
from gui.app_state import state
from gui.widgets import bind, col, mark_invalid, row

LOG = logging.getLogger("ScariMusicBot")


class DownloadTab(QWidget):
    def __init__(self, app_state):
        super().__init__()
        self.state = app_state
        self.runner = core.Runner()

        self.urls = QPlainTextEdit()
        self.urls.setPlaceholderText("Una URL YouTube / YT Music per riga")
        self.out = QLineEdit(state.output_dir or "")
        self.out.setPlaceholderText("Output dir (vuoto = valore da .env)")
        self.bar = QProgressBar()
        self.go = QPushButton("Avvia")
        self.stop = QPushButton("Annulla")

        col(
            self,
            QLabel("URL YouTube / YT Music"),
            self.urls,
            QLabel("Cartella di output"),
            self.out,
            self.bar,
            row(self.go, self.stop, spacing=10),
        )
        bind(self.runner, self.go, self.stop)
        self.go.clicked.connect(self.start)

    def progress(self, done, total):  # chiamato dal loop = thread GUI
        if done and total:
            self.bar.setRange(0, total)
            self.bar.setValue(done)
        else:
            self.bar.setRange(0, 0)

    def _finished(self, res):
        self.bar.setRange(0, 1)
        self.bar.setValue(1)
        LOG.info("Download: %s/%s completate", *res)

    def start(self):
        urls = [
            u.strip()
            for u in self.urls.toPlainText().splitlines()
            if u.strip() and not u.startswith("#")
        ]
        if not urls:
            mark_invalid(self.urls, True)
            return
        mark_invalid(self.urls, False)

        # Costruisce gli override dalla GUI + stato persistente.
        over = {}
        out_text = self.out.text().strip()
        if out_text:
            over["output_dir"] = out_text
        elif self.state.output_dir:
            over["output_dir"] = self.state.output_dir
        if self.state.country:
            over["country"] = self.state.country
        if self.state.workers_download is not None:
            over["workers_download"] = self.state.workers_download
        if self.state.workers_tag is not None:
            over["workers_tag"] = self.state.workers_tag
        if self.state.no_db:
            over["no_db"] = True
        if self.state.no_spotify:
            over["no_spotify"] = True
        if self.state.debug:
            over["debug"] = True

        cfg = core.safe_config(**over)
        if not cfg:
            return
        self.runner.start(core.run_download(cfg, urls, self.progress), self._finished)
