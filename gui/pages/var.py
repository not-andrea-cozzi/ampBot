"""Pagina var: pipeline album Various Artists su collection_id Apple Music."""
from __future__ import annotations

import argparse
import logging

from PySide6.QtWidgets import (
    QCheckBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QWidget,
)

from gui import core
from gui.app_state import state
from gui.widgets import bind, col, mark_invalid, row

LOG = logging.getLogger("ScariMusicBot")


class VarTab(QWidget):
    def __init__(self, app_state):
        super().__init__()
        self.state = app_state
        self.runner = core.Runner()
        self.url = QLineEdit()
        self.url.setPlaceholderText("URL album/playlist YouTube Music")
        self.cid = QLineEdit()
        self.cid.setPlaceholderText(
            "collection_id Apple Music (già nel DB)"
        )
        self.fv = QCheckBox("force-various")
        self.ne = QCheckBox("no-enrich")
        self.dr = QCheckBox("dry-run")
        self.go = QPushButton("Esegui")
        self.stop = QPushButton("Annulla")

        col(
            self,
            QLabel("URL album/playlist YouTube Music"),
            self.url,
            QLabel("collection_id Apple Music (già nel DB)"),
            self.cid,
            row(self.fv, self.ne, self.dr, spacing=10),
            row(self.go, self.stop, spacing=10),
        )
        bind(self.runner, self.go, self.stop)
        self.go.clicked.connect(self.start)

    def set_cid(self, cid):
        self.cid.setText(str(cid))

    def start(self):
        url, cid = self.url.text().strip(), self.cid.text().strip()
        valid = bool(cid.isdigit()) and (bool(url) or self.dr.isChecked())
        mark_invalid(self.cid, not valid)
        if not valid:
            return

        # Costruisce gli override dallo stato persistente della GUI.
        over = {}
        if self.state.country:
            over["country"] = self.state.country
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
        args = argparse.Namespace(
            url=url,
            collection_id=int(cid),
            force_various=self.fv.isChecked(),
            no_enrich=self.ne.isChecked(),
            dry_run=self.dr.isChecked(),
        )
        self.runner.start(core.run_var(cfg, args))
