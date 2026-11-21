"""Stato persistente della GUI: impostazioni utente su QSettings."""
from __future__ import annotations

from PySide6.QtCore import QSettings


class AppState:
    """Impostazioni della GUI persistite su QSettings.

    I valori vengono letti all'apertura e salvati alla chiusura / modifica.
    Vengono passati a `core.safe_config(...)` quando si avvia un job, così la
    GUI espone le stesse opzioni della CLI (--country, workers, --no-db,
    --no-spotify, --debug, output dir).

    I valori non ancora salvati dall'utente restano `None` (per le stringhe)
    o `False` (per i flag), così `safe_config` li ignora e lascia i default
    di `.env`.
    """

    def __init__(self):
        self._s = QSettings("ScariMusicBot", "gui")
        self.output_dir = self._s.value("output_dir") or None
        self.country = self._s.value("country") or None
        wd = self._s.value("workers_download")
        self.workers_download = int(wd) if wd is not None else None
        wt = self._s.value("workers_tag")
        self.workers_tag = int(wt) if wt is not None else None
        self.no_db = bool(self._s.value("no_db", False, type=bool))
        self.no_spotify = bool(self._s.value("no_spotify", False, type=bool))
        self.debug = bool(self._s.value("debug", False, type=bool))

    def save(self):
        s = self._s
        s.setValue("output_dir", self.output_dir or "")
        s.setValue("country", self.country or "")
        s.setValue("workers_download", self.workers_download or 3)
        s.setValue("workers_tag", self.workers_tag or 8)
        s.setValue("no_db", self.no_db)
        s.setValue("no_spotify", self.no_spotify)
        s.setValue("debug", self.debug)


state = AppState()
