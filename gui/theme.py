"""Tema dell'interfaccia grafica.

Applica lo stile Fusion (identico su tutti i sistemi operativi) e un unico
foglio di stile QSS con palette scura coerente. Le icone vanno caricate a parte
con QIcon da file SVG (Lucide / Material Symbols).
"""
from __future__ import annotations

from PySide6.QtWidgets import QApplication

# Colori palette scura.
BG = "#14161a"          # sfondo finestre/paneli
PANEL = "#1b1e24"       # input, tabelle, aree di testo
BORDER = "#2a2e36"      # bordi input
BORDER_FOCUS = "#3b82f6"  # blu accento (focus / primario)
TEXT = "#e6e8eb"        # testo principale
TEXT_MUTED = "#9aa3af"  # testo secondario / intestazioni tabella
TEXT_DIM = "#6b7280"    # testo disabilitato / debug
HOVER = "#343944"       # hover pulsanti secondari
DISABLED_BG = "#1f2229" # sfondo pulsanti disabilitati
ACCENT = "#3b82f6"      # blu primario
ACCENT_HOVER = "#2563eb"
ROW_ALT = "#181b20"     # righe alternate tabella
ERROR = "#f87171"
WARNING = "#fbbf24"
DEBUG = "#6b7280"

QSS = f"""
* {{
    font-family: "Inter", "Segoe UI", "Noto Sans", "Liberation Sans", sans-serif;
    font-size: 13px;
}}
QWidget, QMainWindow {{ background: {BG}; color: {TEXT}; }}
QTabWidget::pane {{ border: none; background: {BG}; }}
QTabBar::tab {{
    background: {PANEL};
    color: {TEXT_MUTED};
    border: 1px solid {BORDER};
    border-bottom: none;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    padding: 10px 20px;
    margin-right: 6px;
    font-size: 13px;
}}
QTabBar::tab:selected {{
    background: {BG};
    color: {TEXT};
    border-color: {BORDER_FOCUS};
    border-bottom: 1px solid {BG};
}}
QTabBar::tab:hover:!selected {{ background: {HOVER}; }}

QLineEdit, QPlainTextEdit, QComboBox, QSpinBox {{
    background: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 9px 12px;
    min-height: 34px;
    selection-background-color: {ACCENT};
    selection-color: white;
}}
QPlainTextEdit {{
    padding: 9px 12px;
    min-height: 90px;
}}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{
    border-color: {BORDER_FOCUS};
}}
QLineEdit[invalid="true"] {{
    border-color: {ERROR};
}}
QLineEdit[invalid="true"]:focus {{
    border-color: {ERROR};
}}

QPushButton {{
    background: {HOVER};
    border: none;
    border-radius: 8px;
    padding: 10px 20px;
    min-height: 36px;
    color: {TEXT};
}}
QPushButton:hover {{ background: {ACCENT}; }}
QPushButton:pressed {{ background: {ACCENT_HOVER}; }}
QPushButton:disabled {{ color: {TEXT_DIM}; background: {DISABLED_BG}; }}
QPushButton[primary="true"] {{
    background: {ACCENT};
    color: white;
    font-weight: 600;
}}
QPushButton[primary="true"]:hover:!disabled {{ background: {ACCENT_HOVER}; }}
QPushButton[primary="true"]:disabled {{ background: {DISABLED_BG}; color: {TEXT_DIM}; }}

QProgressBar {{
    border: none;
    border-radius: 5px;
    background: {PANEL};
    height: 10px;
    text-align: center;
}}
QProgressBar::chunk {{
    background: {ACCENT};
    border-radius: 5px;
}}

QHeaderView::section {{
    background: {PANEL};
    border: none;
    border-bottom: 1px solid {BORDER};
    padding: 8px 12px;
    color: {TEXT_MUTED};
    font-weight: 600;
    font-size: 12px;
}}
QTableView {{
    gridline-color: transparent;
    alternate-background-color: {ROW_ALT};
    border: none;
    border-radius: 8px;
}}
QTableView::item:selected {{ background: {ACCENT}; color: white; }}

QDockWidget {{
    background: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 8px;
    titlebar-close-icon: url();
}}
QDockWidget::title {{
    background: {HOVER};
    color: {TEXT};
    padding: 6px 10px;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
}}

QListWidget {{
    background: {PANEL};
    border: none;
    border-radius: 8px;
    outline: none;
}}
QListWidget::item {{
    background: transparent;
    border: none;
    padding: 12px 16px;
    border-radius: 8px;
    color: {TEXT_MUTED};
    min-height: 42px;
}}
QListWidget::item:selected {{
    background: {ACCENT};
    color: white;
}}
QListWidget::item:hover:!selected {{ background: {HOVER}; }}
QSplitter::handle {{ background: {BORDER}; width: 1px; height: 1px; }}

QLabel {{
    color: {TEXT_MUTED};
    font-size: 12px;
    padding: 6px 0 8px 0;
}}

QCheckBox {{
    color: {TEXT};
    spacing: 10px;
    padding: 4px 0;
}}
QCheckBox::indicator {{
    width: 18px;
    height: 18px;
    border: 1px solid {BORDER};
    border-radius: 6px;
    background: {PANEL};
}}
QCheckBox::indicator:checked {{
    background: {ACCENT};
    border-color: {ACCENT};
}}
QCheckBox::indicator:unchecked:hover {{
    border-color: {BORDER_FOCUS};
}}

QStatusBar {{
    background: {PANEL};
    color: {TEXT_MUTED};
    border: none;
    padding: 4px 8px;
}}
"""


def apply(app: QApplication) -> None:
    """Attiva lo stile Fusion e il foglio di stile sull'applicazione."""
    app.setStyle("Fusion")
    app.setStyleSheet(QSS)


def apply_color_scheme(app: QApplication, dark: bool | None = None) -> None:
    """Segue/forza il tema di sistema (Qt >= 6.8).

    `dark=None` rispetta l'impostazione di sistema; `True`/`False` la forzano.
    """
    hints = app.styleHints()
    if hasattr(hints, "setColorScheme"):
        from PySide6.QtCore import Qt

        if dark is None:
            hints.setColorScheme(Qt.ColorScheme.Unknown)
        elif dark:
            hints.setColorScheme(Qt.ColorScheme.Dark)
        else:
            hints.setColorScheme(Qt.ColorScheme.Light)
