"""Pagina Catalogo: ricerca tracce nel database Apple Music."""
from __future__ import annotations

import asyncio
import logging

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QSortFilterProxyModel,
    QTimer,
    Qt,
    Signal,
)
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from gui.services.catalog import search_tracks
from gui.widgets import col, row

LOG = logging.getLogger("ScariMusicBot")

# Colonne nascoste di default (identificativi interni, visibili solo su richiesta).
HIDDEN_BY_DEFAULT = {0, 4}  # track_id, collection_id


class _Model(QAbstractTableModel):
    H = ("track_id", "Titolo", "Artista", "Album", "collection_id", "ISRC")

    def __init__(self):
        super().__init__()
        self.rows = []

    def rowCount(self, parent=QModelIndex()):
        return len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return len(self.H)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        value = self.rows[index.row()][index.column()]
        if role == Qt.ItemDataRole.DisplayRole:
            # None -> cella vuota esplicita, mai None restituito al delegato.
            return "" if value is None else str(value)
        if role == Qt.ItemDataRole.ToolTipRole:
            # Tooltip con il valore grezzo (utile per ID lunghi / ISRC).
            return "" if value is None else str(value)
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if (
            role == Qt.ItemDataRole.DisplayRole
            and orientation == Qt.Orientation.Horizontal
        ):
            return self.H[section]
        return None

    def set(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()


class SearchTab(QWidget):
    picked = Signal(object)  # collection_id -> VarTab

    def __init__(self, sf):
        super().__init__()
        self.sf = sf
        self.loop = asyncio.get_event_loop()
        self.task = None

        self.q = QLineEdit()
        self.q.setPlaceholderText(
            "titolo / artista / album / ISRC (doppio click = usa collection_id in var)"
        )
        self.view = QTableView()
        self.view.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.view.horizontalHeader().setStretchLastSection(True)
        self.view.setAlternatingRowColors(True)
        # Ordinamento a click sull'intestazione (gestito dal proxy).
        self.view.setSortingEnabled(True)

        self.model = _Model()
        self.proxy = QSortFilterProxyModel()
        self.proxy.setSourceModel(self.model)
        self.view.setModel(self.proxy)

        self.timer = QTimer(self, singleShot=True, interval=300)
        self.timer.timeout.connect(self.run)
        self.q.textChanged.connect(lambda _: self.timer.start())
        self.view.doubleClicked.connect(self._on_double_clicked)

        # ----- toolbar ricerca: campo + pulsante colonne -----
        self.btn_cols = QPushButton("Colonne")
        self.btn_cols.setFixedWidth(90)
        self.btn_cols.clicked.connect(self._open_column_menu)
        top = row(self.q, self.btn_cols)

        # Nasconde le colonne identificativi di default.
        for col_idx in HIDDEN_BY_DEFAULT:
            self.view.setColumnHidden(col_idx, True)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)
        lay.addWidget(top)
        lay.addWidget(self.view, 1)

    def _on_double_clicked(self, proxy_index):
        """Mappa l'indice del proxy al model sorgente per leggere collection_id."""
        source_index = self.proxy.mapToSource(proxy_index)
        self.picked.emit(self.model.rows[source_index.row()][4])

    def _open_column_menu(self):
        """Menu per mostrare/nascondere le singole colonne della tabella."""
        menu = QMenu(self)
        for col_idx in range(self.model.columnCount()):
            title = self.model.headerData(
                col_idx, Qt.Orientation.Horizontal
            )
            hidden = self.view.isColumnHidden(col_idx)
            action = QAction(title, menu)
            action.setCheckable(True)
            action.setChecked(not hidden)
            action.setData(col_idx)
            action.toggled.connect(self._toggle_column)
            menu.addAction(action)
        menu.exec(self.btn_cols.mapToGlobal(self.btn_cols.rect().bottomLeft()))

    def _toggle_column(self, checked):
        col_idx = self.sender().data()
        self.view.setColumnHidden(col_idx, not checked)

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
