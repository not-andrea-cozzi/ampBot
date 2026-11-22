"""Bootstrap GUI QML — Fase 3: bridge Python <-> QML integrato.

Collega ``BridgeContext`` (coda job, log, settings, catalogo) a QML tramite
``setContextProperty``. Mantiene compatibilita' con il ``Main.qml`` prototipo
della Fase 0 (espone ancora ``Fake`` e ``AppBridge.requestQuit``).

Lezione Fase 0: chiusura ordinata per evitare SIGABRT / QThread ancora attivi:
1. ferma i timer/handler di log (nessun override Python durante la finalizzazione)
2. annulla i job attivi e termina i QProcess figli (SIGINT, poi kill)
3. dispose del DB engine
4. chiude il loop qasync e distrugge l'engine prima di QGuiApplication
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import signal
import sys
from pathlib import Path

os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")

from PySide6.QtCore import (
    QAbstractListModel, QModelIndex, QObject, QTimer, QUrl, Signal, Slot, Qt,
    Property,
)
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from qasync import QEventLoop

from gui.bridge.context import BridgeContext

QML_DIR = Path(__file__).parent / "qml"


class FakeModel(QAbstractListModel):
    """Modello fittizio (Fase 0): dimostra che un task asyncio aggiorna la UI."""

    LabelRole = Qt.UserRole + 1
    countChanged = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._rows: list[str] = []

    def roleNames(self):
        return {self.LabelRole: b"label"}

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or not (0 <= index.row() < len(self._rows)):
            return None
        if role == self.LabelRole:
            return self._rows[index.row()]
        return None

    @Property(int, notify=countChanged)
    def count(self) -> int:
        return len(self._rows)

    def append(self, label: str) -> None:
        row = len(self._rows)
        self.beginInsertRows(QModelIndex(), row, row)
        self._rows.append(label)
        self.endInsertRows()
        self.countChanged.emit()


class AppBridge(QObject):
    """Ponte QML -> Python per la richiesta di chiusura."""

    def __init__(self, on_quit) -> None:
        super().__init__()
        self._on_quit = on_quit

    @Slot()
    def requestQuit(self) -> None:
        self._on_quit()


def main() -> int:
    app = QGuiApplication(sys.argv)
    app.setApplicationName("ScariMusicBot")
    app.setQuitOnLastWindowClosed(False)

    loop = QEventLoop(app)
    asyncio.set_event_loop(loop)

    ctx = BridgeContext()

    # Apri le risorse (DB + catalogo) PRIMA di caricare QML, così i context
    # property (Jobs, Logs, AppBridge, Settings, Catalog) sono pronti.
    loop.run_until_complete(ctx.open_resources())

    model = FakeModel()
    task: asyncio.Task | None = None
    shutting_down = False

    async def ticker() -> None:
        i = 0
        while True:
            await asyncio.sleep(0.25)
            i += 1
            model.append(f"evento {i}")

    async def shutdown() -> None:
        nonlocal shutting_down
        if shutting_down:
            return
        shutting_down = True
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        await ctx.dispose()
        loop.call_soon(loop.stop)

    bridge = AppBridge(lambda: asyncio.ensure_future(shutdown()))

    engine = QQmlApplicationEngine()
    engine.addImportPath(str(QML_DIR))
    root = engine.rootContext()
    # Esposizione bridge Fase 3 + compatibilita' prototipo Fase 0.
    for name, obj in ctx.exposed().items():
        root.setContextProperty(name, obj)
    root.setContextProperty("Fake", model)
    root.setContextProperty("AppBridge", bridge)
    engine.objectCreationFailed.connect(lambda: app.exit(2))

    try:
        qml_name = os.environ.get("GUI_QML", "Main.qml")
        engine.load(QUrl.fromLocalFile(str(QML_DIR / qml_name)))
        if not engine.rootObjects():
            return 2

        task = loop.create_task(ticker())
        loop.add_signal_handler(
            signal.SIGINT, lambda: asyncio.ensure_future(shutdown())
        )

        quit_ms = int(os.environ.get("GUI_QUIT_AFTER_MS", "0") or "0")
        if quit_ms > 0:
            QTimer.singleShot(quit_ms, lambda: asyncio.ensure_future(shutdown()))
        root_window = engine.rootObjects()[0]
        close_ms = int(os.environ.get("GUI_CLOSE_AFTER_MS", "0") or "0")
        if close_ms > 0:
            QTimer.singleShot(close_ms, root_window.close)

        grab_path = os.environ.get("GUI_GRAB", "")
        if grab_path:
            from shiboken6 import getCppPointer, wrapInstance
            from PySide6.QtQuick import QQuickWindow

            def _grab() -> None:
                qwindow = wrapInstance(getCppPointer(root_window)[0], QQuickWindow)
                image = qwindow.grabWindow()
                if not image.save(grab_path):
                    print(f"[gui] grab fallito: {grab_path}", file=sys.stderr)

            QTimer.singleShot(1200, _grab)

        loop.run_forever()
        return 0
    finally:
        loop.close()
        del engine


if __name__ == "__main__":
    raise SystemExit(main())
