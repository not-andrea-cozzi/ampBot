"""Entry point `python -m gui`.

Delegato al nuovo bootstrap QML (gui/app.py). Il vecchio codice QWidget
(core, theme, pages, widgets, ...) è stato rimosso nella Fase 7 di pulizia.
"""

import sys

from gui.app import main


if __name__ == "__main__":
    raise SystemExit(main())
