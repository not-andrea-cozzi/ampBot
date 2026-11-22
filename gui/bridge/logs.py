"""Modello log e handler di logging per la GUI.

- ``LogModel``: modello Qt (ruoli time/level/text/source) con capienza
  massima 5000 righe, rotazione dall'inizio, filtro per livello e testo.
- ``GuiLogHandler``: ``logging.Handler`` che inietta i record nel modello;
  il flush e' bufferizzato a 150 ms con QTimer e rispetta ``sys.is_finalizing()``.
- Le righe dei processi figli entrano nello stesso modello con ``source=job.id``.
- Slot QML: ``copy()``, ``clear()``, ``setLevelFilter()``, ``setTextFilter()``,
  ``exportTo(path)``.
"""

from __future__ import annotations

import logging
import os
import sys
from collections import deque
from datetime import datetime
from typing import Optional

from PySide6.QtCore import (
    QAbstractListModel, QModelIndex, QObject, QTimer, Qt, Signal, Slot, Property,
)


class LogRecord:
    def __init__(self, time: str, level: str, text: str, source: str = "") -> None:
        self.time = time
        self.level = level
        self.text = text
        self.source = source


class LogModel(QAbstractListModel):
    TimeRole = Qt.UserRole + 1
    LevelRole = Qt.UserRole + 2
    TextRole = Qt.UserRole + 3
    SourceRole = Qt.UserRole + 4

    MAX_LINES = 5000
    FLUSH_MS = 150

    # Livelli esclusi: righe di debug rumorose e inutili in UI.
    EXCLUDED_PREFIXES = ("[SongMeta] dump",)

    def __init__(self) -> None:
        super().__init__()
        self._rows: deque[LogRecord] = deque()
        self._level_filter: Optional[str] = None  # "DEBUG"|"INFO"|... o None
        self._text_filter: Optional[str] = None
        self._pending: deque[LogRecord] = deque()
        self._timer = QTimer(self)
        self._timer.setInterval(self.FLUSH_MS)
        self._timer.setSingleShot(False)
        self._timer.timeout.connect(self._flush)
        self._timer.start()

    # ---- modello Qt ----

    def roleNames(self) -> dict[int, bytes]:
        return {
            self.TimeRole: b"time",
            self.LevelRole: b"level",
            self.TextRole: b"text",
            self.SourceRole: b"source",
        }

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._visible())

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        rows = self._visible()
        if not (0 <= index.row() < len(rows)):
            return None
        r = rows[index.row()]
        return {
            self.TimeRole: r.time,
            self.LevelRole: r.level,
            self.TextRole: r.text,
            self.SourceRole: r.source,
        }.get(role)

    # ---- filtri ----

    def _visible(self) -> list[LogRecord]:
        out: list[LogRecord] = []
        for r in self._rows:
            if self._level_filter and r.level != self._level_filter:
                continue
            if self._text_filter and self._text_filter.lower() not in r.text.lower():
                continue
            out.append(r)
        return out

    @Slot(str)
    def setLevelFilter(self, level: str) -> None:
        self._level_filter = level or None
        self._reset_view()

    @Slot(str)
    def setTextFilter(self, text: str) -> None:
        self._text_filter = text or None
        self._reset_view()

    def _reset_view(self) -> None:
        self.beginResetModel()
        self.endResetModel()

    # ---- inserimento ----

    def add(self, time: str, level: str, text: str, source: str = "") -> None:
        if any(text.startswith(p) for p in self.EXCLUDED_PREFIXES):
            return
        record = LogRecord(time, level, text, source)
        self._rows.append(record)
        if len(self._rows) > self.MAX_LINES:
            self._rows.popleft()
        self._pending.append(record)
        if not self._timer.isActive():
            self._timer.start()

    def _flush(self) -> None:
        if sys.is_finalizing():
            self._timer.stop()
            return
        if not self._pending:
            return
        # Aggiungi le righe pendenti in fondo al modello visibile.
        begin = len(self._rows) - len(self._pending)
        # Nota: _rows include gia' le righe; notifichiamo dataChanged sull'intervallo.
        if begin < 0:
            begin = 0
        end = len(self._rows) - 1
        if end >= begin:
            self.dataChanged.emit(
                self.index(begin, 0), self.index(end, 0),
                [self.TimeRole, self.LevelRole, self.TextRole, self.SourceRole],
            )
        self._pending.clear()

    # ---- slot QML ----

    @Slot()
    def clear(self) -> None:
        self.beginResetModel()
        self._rows.clear()
        self._pending.clear()
        self.endResetModel()

    @Slot(str, str)
    def copy(self, text: str, fallback: str = "") -> None:
        """Placeholder: la copia vera e propria avviene da QML (clipboard)."""
        _ = fallback
        # QML puo' usare QGuiApplication.clipboard(); qui nessun effetto.

    @Slot(str)
    def exportTo(self, path: str) -> None:
        try:
            with open(path, "w", encoding="utf-8") as f:
                for r in self._rows:
                    f.write(f"{r.time} [{r.level}] {r.text}\n")
        except OSError:
            pass


class GuiLogHandler(logging.Handler):
    """Handler che scrive i record di logging nel LogModel."""

    def __init__(self, model: LogModel, source: str = "") -> None:
        super().__init__()
        self._model = model
        self._source = source

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
        except Exception:
            msg = record.getMessage()
        self._model.add(
            time=datetime.fromtimestamp(record.created).strftime("%H:%M:%S"),
            level=record.levelname,
            text=msg,
            source=self._source,
        )

    def stop(self) -> None:
        self.flush()
        self._model._timer.stop()


class AppBridge(QObject):
    """Ultimo messaggio per la barra di stato (testo + livello)."""

    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._text = ""
        self._level = "info"

    message = Property(
        str,
        lambda self: self._text,
        notify=changed,
    )
    level = Property(
        str,
        lambda self: self._level,
        notify=changed,
    )

    @Slot(str, str)
    def setLastMessage(self, text: str, level: str = "info") -> None:
        self._text = text
        self._level = level
        self.changed.emit()
