"""Helper di layout condivisi e piccoli widget riutilizzabili."""
from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget


def row(*widgets, spacing: int = 8, margins=(0, 0, 0, 0)):
    """Wrapper orizzontale con spaziatura e margini coerenti."""
    w = QWidget()
    l = QHBoxLayout(w)
    l.setContentsMargins(*margins)
    l.setSpacing(spacing)
    for x in widgets:
        l.addWidget(x)
    return w


def col(parent, *widgets, spacing: int = 12, margins=(16, 16, 16, 16)):
    """Layout verticale su un widget genitore esistente (spaziatura coerente)."""
    l = QVBoxLayout(parent)
    l.setSpacing(spacing)
    l.setContentsMargins(*margins)
    for x in widgets:
        l.addWidget(x)
    return l


def bind(runner, go, stop):
    """Collega pulsante avvia/stop allo stato busy di un runner."""
    stop.setEnabled(False)
    stop.clicked.connect(runner.cancel)
    runner.busy.connect(lambda b: (go.setEnabled(not b), stop.setEnabled(b)))


def mark_invalid(field, invalid: bool) -> None:
    """Evidenzia/svuota l'evidenziazione di un campo di input non valido."""
    field.setProperty("invalid", "true" if invalid else None)
    field.style().unpolish(field)
    field.style().polish(field)
    field.update()
