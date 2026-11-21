from __future__ import annotations

import argparse
import asyncio
import logging

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy import or_, select

from bot.database.models.itunes import AppleMusicTrack as T
from gui import core
from gui.proc import Proc

LOG = logging.getLogger("ScariMusicBot")


def _row(*ws):
    w = QWidget()
    l = QHBoxLayout(w)
    l.setContentsMargins(0, 0, 0, 0)
    for x in ws:
        l.addWidget(x)
    return w


def _col(parent, *ws):
    l = QVBoxLayout(parent)
    for x in ws:
        l.addWidget(x)


def _bind(runner, go, stop):
    stop.setEnabled(False)
    stop.clicked.connect(runner.cancel)
    runner.busy.connect(lambda b: (go.setEnabled(not b), stop.setEnabled(b)))


# ---------------- Download ----------------
class DownloadTab(QWidget):
    def __init__(self):
        super().__init__()
        self.runner = core.Runner()
        self.urls = QPlainTextEdit(
            placeholderText="Una URL YouTube / YT Music per riga"
        )
        self.out = QLineEdit(placeholderText="Output dir (vuoto = .env)")
        self.bar = QProgressBar()
        self.go, self.stop = QPushButton("Avvia"), QPushButton("Annulla")
        _col(self, self.urls, self.out, self.bar, _row(self.go, self.stop))
        _bind(self.runner, self.go, self.stop)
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
        cfg = core.safe_config(output_dir=self.out.text().strip() or None)
        if urls and cfg:
            self.runner.start(core.run_download(cfg, urls, self.progress), self._finished)


# ---------------- Recorder (fallback QProcess) ----------------
class RecorderTab(QWidget):
    def __init__(self, bridge):
        super().__init__()
        self.bridge, self.proc = bridge, Proc(bridge)
        self.ids = QPlainTextEdit(
            placeholderText="Track ID / URL / URI Spotify, uno per riga"
        )
        self.go, self.stop = QPushButton("Registra"), QPushButton("Stop")
        _col(self, self.ids, _row(self.go, self.stop))
        _bind(self.proc, self.go, self.stop)
        self.go.clicked.connect(self.start)

    def start(self):
        ids = [x.strip() for x in self.ids.toPlainText().splitlines() if x.strip()]
        if not ids:
            LOG.error("Nessun Track ID Spotify inserito")
            return
        # Esegue `python -u -m bot --record-spotify ID1 ID2 ...` come processo figlio.
        self.proc.start("-m", "bot", "--record-spotify", *ids)


# ---------------- Catalogo DB ----------------
def _esc(s):
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def search_tracks(sf, text, limit=200):
    like = f"%{_esc(text)}%"
    stmt = (
        select(
            T.track_id,
            T.track_name,
            T.artist_name,
            T.collection_name,
            T.collection_id,
            T.isrc,
        )
        .where(
            or_(
                T.track_name.ilike(like, escape="\\"),
                T.artist_name.ilike(like, escape="\\"),
                T.collection_name.ilike(like, escape="\\"),
                T.isrc == text.upper(),
            )
        )
        .order_by(T.track_name)
        .limit(limit)
    )
    async with sf() as s:
        return (await s.execute(stmt)).all()  # solo colonne: nessun oggetto ORM


class _Model(QAbstractTableModel):
    H = ("track_id", "Titolo", "Artista", "Album", "collection_id", "ISRC")

    def __init__(self):
        super().__init__()
        self.rows = []

    def rowCount(self, p=QModelIndex()):
        return len(self.rows)

    def columnCount(self, p=QModelIndex()):
        return len(self.H)

    def data(self, i, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole:
            return self.rows[i.row()][i.column()]

    def headerData(self, s, o, role=Qt.ItemDataRole.DisplayRole):
        if (
            role == Qt.ItemDataRole.DisplayRole
            and o == Qt.Orientation.Horizontal
        ):
            return self.H[s]

    def set(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()


class SearchTab(QWidget):
    picked = Signal(object)  # collection_id -> VarTab

    def __init__(self, sf):
        super().__init__()
        self.sf, self.loop, self.task = sf, asyncio.get_event_loop(), None
        self.q = QLineEdit(
            placeholderText=(
                "titolo / artista / album / ISRC (doppio click = usa collection_id in var)"
            )
        )
        self.model = _Model()
        self.view = QTableView()
        self.view.setModel(self.model)
        self.view.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.view.horizontalHeader().setStretchLastSection(True)
        self.timer = QTimer(self, singleShot=True, interval=300)
        self.timer.timeout.connect(self.run)
        self.q.textChanged.connect(lambda _: self.timer.start())
        self.view.doubleClicked.connect(
            lambda i: self.picked.emit(self.model.rows[i.row()][4])
        )
        _col(self, self.q, self.view)

    def run(self):
        if self.task:
            self.task.cancel()
        text = self.q.text().strip()
        if len(text) < 2:
            self.model.set([])
            return
        self.task = self.loop.create_task(self._go(text))

    async def _go(self, text):
        try:
            self.model.set(await search_tracks(self.sf, text))
        except asyncio.CancelledError:
            raise
        except Exception as e:
            LOG.error("Ricerca DB fallita: %s", e)


# ---------------- var.py ----------------
class VarTab(QWidget):
    def __init__(self):
        super().__init__()
        self.runner = core.Runner()
        self.url = QLineEdit(placeholderText="URL album/playlist YouTube Music")
        self.cid = QLineEdit(
            placeholderText="collection_id Apple Music (già nel DB)"
        )
        self.fv = QCheckBox("force-various")
        self.ne = QCheckBox("no-enrich")
        self.dr = QCheckBox("dry-run")
        self.go, self.stop = QPushButton("Esegui"), QPushButton("Annulla")
        _col(
            self,
            self.url,
            self.cid,
            _row(self.fv, self.ne, self.dr),
            _row(self.go, self.stop),
        )
        _bind(self.runner, self.go, self.stop)
        self.go.clicked.connect(self.start)

    def set_cid(self, cid):
        self.cid.setText(str(cid))

    def start(self):
        url, cid = self.url.text().strip(), self.cid.text().strip()
        cfg = core.safe_config()
        if cfg and cid.isdigit() and (url or self.dr.isChecked()):
            args = argparse.Namespace(
                url=url,
                collection_id=int(cid),
                force_various=self.fv.isChecked(),
                no_enrich=self.ne.isChecked(),
                dry_run=self.dr.isChecked(),
            )
            self.runner.start(core.run_var(cfg, args))


# ---------------- scraper.py (fallback QProcess) ----------------
class ScraperTab(QWidget):
    def __init__(self, bridge):
        super().__init__()
        self.bridge, self.proc = bridge, Proc(bridge)
        self.url = QLineEdit(
            placeholderText="https://music.apple.com/us/(album|artist)/..."
        )
        self.tok = QLineEdit(
            placeholderText="Bearer token (vuoto = AMP_BEARER_TOKEN / default)"
        )
        self.tok.setEchoMode(QLineEdit.EchoMode.Password)
        self.go, self.stop = QPushButton("Scrape"), QPushButton("Annulla")
        _col(self, self.url, self.tok, _row(self.go, self.stop))
        _bind(self.proc, self.go, self.stop)
        self.go.clicked.connect(self.start)

    def start(self):
        u = self.url.text().strip()
        if "music.apple.com" in u and ("/album/" in u or "/artist/" in u):
            self.proc.start("scraper.py", u, "--token", self.tok.text().strip())
        else:
            LOG.error("URL Apple Music non valida")
