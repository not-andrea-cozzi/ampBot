"""Pagina Impostazioni: valori persistiti su QSettings e passati al core."""
from __future__ import annotations

import logging

from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from gui import core
from gui.app_state import state
from gui.widgets import col, row

LOG = logging.getLogger("ScariMusicBot")


class SettingsTab(QWidget):
    def __init__(self):
        super().__init__()

        # ----- output dir -----
        self.out = QLineEdit(state.output_dir or "")
        self.out.setPlaceholderText("Cartella di output (vuoto = valore da .env)")
        self.out_btn = QPushButton("Sfoglia...")
        self.out_btn.clicked.connect(self._pick_out)
        out_row = row(self.out, self.out_btn)

        # ----- country -----
        self.country = QLineEdit(state.country or "")
        self.country.setPlaceholderText("es. US")

        # ----- worker -----
        self.wd = QSpinBox()
        self.wd.setRange(1, 64)
        self.wd.setValue(state.workers_download or 3)
        self.wt = QSpinBox()
        self.wt.setRange(1, 64)
        self.wt.setValue(state.workers_tag or 8)

        # ----- interruttori -----
        self.no_db = QCheckBox("Disabilita cache DB (--no-db)")
        self.no_db.setChecked(state.no_db)
        self.no_spotify = QCheckBox("Disabilita Spotify (--no-spotify)")
        self.no_spotify.setChecked(state.no_spotify)
        self.debug = QCheckBox("Log DEBUG (--debug)")
        self.debug.setChecked(state.debug)

        self.save_btn = QPushButton("Salva impostazioni")
        self.save_btn.setProperty("primary", True)
        self.save_btn.clicked.connect(self._save)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(14)
        lay.addWidget(QLabel("Output dir"))
        lay.addWidget(out_row)
        lay.addWidget(QLabel("Paese store iTunes (country)"))
        lay.addWidget(self.country)
        w_row = QHBoxLayout()
        w_row.addWidget(QLabel("Worker download:"))
        w_row.addWidget(self.wd)
        w_row.addSpacing(24)
        w_row.addWidget(QLabel("Worker tag:"))
        w_row.addWidget(self.wt)
        w_row.addStretch()
        lay.addLayout(w_row)
        lay.addWidget(self.no_db)
        lay.addWidget(self.no_spotify)
        lay.addWidget(self.debug)
        lay.addStretch()
        lay.addWidget(self.save_btn)

    def _pick_out(self):
        d = QFileDialog.getExistingDirectory(
            self, "Scegli cartella di output", self.out.text() or ""
        )
        if d:
            self.out.setText(d)

    def _save(self):
        state.output_dir = self.out.text().strip() or None
        state.country = (self.country.text().strip() or None)
        if state.country:
            state.country = state.country.upper()
        state.workers_download = self.wd.value()
        state.workers_tag = self.wt.value()
        state.no_db = self.no_db.isChecked()
        state.no_spotify = self.no_spotify.isChecked()
        state.debug = self.debug.isChecked()
        state.save()
        LOG.info("Impostazioni GUI salvate: %s", vars(state))
