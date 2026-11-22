"""Modello job e coda di esecuzione per la GUI.

Definisce:
- ``JobKind`` / ``JobState``: enumerazioni di tipo e stato job.
- ``TrackItem`` / ``TrackModel``: dettaglio per-traccia di un job.
- ``Job`` / ``JobModel``: modello Qt per la lista job nella vista Coda.
- ``JobQueue``: scheduler (un job alla volta) che istanzia il runner adatto
  al ``kind`` e lo esegue, aggiornando stato e modello.
- ``Reporter``: adattatore tra gli eventi del core (``SongEvent``) e il
  modello job/track; gira nel thread del loop (qasync) quindi puo' toccare
  i modelli Qt direttamente.
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Optional

from PySide6.QtCore import (
    QAbstractListModel,
    QModelIndex,
    QObject,
    Qt,
    Signal,
    Slot,
    Property,
)

from bot.events import EventSink, SongEvent, Stage
from bot.models.song import SongStatus


class JobKind(str, Enum):
    DOWNLOAD = "download"
    VAR = "var"
    RECORDER = "recorder"
    SCRAPER = "scraper"


class JobState(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class TrackItem:
    key: str
    title: str = ""
    state: str = "queued"      # queued | running | done | error
    stage: str = ""            # download | resolve | write
    error: str = ""


@dataclass
class Job:
    kind: JobKind
    title: str
    params: dict
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    state: JobState = JobState.QUEUED
    done: int = 0
    total: int = 0
    message: str = ""
    tracks: dict[str, TrackItem] = field(default_factory=dict)


class JobModel(QAbstractListModel):
    """Modello Qt per la lista dei job (visto da QML come `model`)."""

    IdRole = Qt.UserRole + 1
    KindRole = Qt.UserRole + 2
    TitleRole = Qt.UserRole + 3
    StateRole = Qt.UserRole + 4
    DoneRole = Qt.UserRole + 5
    TotalRole = Qt.UserRole + 6
    MessageRole = Qt.UserRole + 7

    def __init__(self) -> None:
        super().__init__()
        self._jobs: list[Job] = []
        self._by_id: dict[str, int] = {}

    def roleNames(self) -> dict[int, bytes]:
        return {
            self.IdRole: b"jobId",
            self.KindRole: b"kind",
            self.TitleRole: b"title",
            self.StateRole: b"state",
            self.DoneRole: b"done",
            self.TotalRole: b"total",
            self.MessageRole: b"message",
        }

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._jobs)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        j = self._jobs[index.row()]
        return {
            self.IdRole: j.id,
            self.KindRole: j.kind.value,
            self.TitleRole: j.title,
            self.StateRole: j.state.value,
            self.DoneRole: j.done,
            self.TotalRole: j.total,
            self.MessageRole: j.message,
        }.get(role)

    def add(self, job: Job) -> None:
        row = len(self._jobs)
        self.beginInsertRows(QModelIndex(), row, row)
        self._jobs.append(job)
        self._by_id[job.id] = row
        self.endInsertRows()

    def touch(self, job: Job) -> None:
        row = self._by_id.get(job.id)
        if row is None:
            return
        idx = self.index(row, 0)
        self.dataChanged.emit(idx, idx, [
            self.StateRole, self.DoneRole, self.TotalRole, self.MessageRole,
        ])

    def remove_finished(self) -> None:
        """Rimuove i job terminati (DONE/FAILED/CANCELLED) dal modello."""
        to_remove = [i for i, j in enumerate(self._jobs)
                     if j.state in (JobState.DONE, JobState.FAILED, JobState.CANCELLED)]
        for i in reversed(to_remove):
            job = self._jobs[i]
            self.beginRemoveRows(QModelIndex(), i, i)
            del self._jobs[i]
            del self._by_id[job.id]
            self.endRemoveRows()

    def job_for_id(self, job_id: str) -> Optional[Job]:
        row = self._by_id.get(job_id)
        if row is None:
            return None
        return self._jobs[row]


class TrackModel(QAbstractListModel):
    """Modello Qt per le tracce di un singolo job."""

    KeyRole = Qt.UserRole + 1
    TitleRole = Qt.UserRole + 2
    StateRole = Qt.UserRole + 3
    StageRole = Qt.UserRole + 4
    ErrorRole = Qt.UserRole + 5

    def __init__(self) -> None:
        super().__init__()
        self._items: list[TrackItem] = []
        self._by_key: dict[str, int] = {}

    def roleNames(self) -> dict[int, bytes]:
        return {
            self.KeyRole: b"key",
            self.TitleRole: b"title",
            self.StateRole: b"state",
            self.StageRole: b"stage",
            self.ErrorRole: b"error",
        }

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._items)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        it = self._items[index.row()]
        return {
            self.KeyRole: it.key,
            self.TitleRole: it.title,
            self.StateRole: it.state,
            self.StageRole: it.stage,
            self.ErrorRole: it.error,
        }.get(role)

    def upsert(self, item: TrackItem) -> None:
        if item.key in self._by_key:
            row = self._by_key[item.key]
            self._items[row] = item
            idx = self.index(row, 0)
            self.dataChanged.emit(idx, idx, [
                self.StateRole, self.StageRole, self.ErrorRole, self.TitleRole,
            ])
        else:
            row = len(self._items)
            self.beginInsertRows(QModelIndex(), row, row)
            self._items.append(item)
            self._by_key[item.key] = row
            self.endInsertRows()


class Reporter:
    """Adatta ``SongEvent`` (core) al modello job/track della GUI.

    Viene creato per ogni job in-process e invocato dal sink ``on_event``
    dell'orchestrator / var.py. Gira nel thread del loop asyncio (qasync),
    quindi puo' aggiornare i modelli Qt direttamente.
    """

    def __init__(self, job: Job, job_model: JobModel) -> None:
        self._job = job
        self._job_model = job_model
        self._track_model = TrackModel()
        job.tracks = {}
        self._total_set = False

    @property
    def track_model(self) -> TrackModel:
        return self._track_model

    def message(self, text: str, level: str = "info") -> None:
        self._job.message = text
        self._job_model.touch(self._job)

    def progress(self, done: int, total: int) -> None:
        self._job.done = done
        self._job.total = total
        self._job_model.touch(self._job)

    def on_song_event(self, ev: SongEvent) -> None:
        job = self._job
        # La prima volta che vediamo tracce, impariamo il totale.
        if not self._total_set and ev.stage == Stage.DOWNLOAD and ev.status == "done":
            # Il totale viene contato dal numero di tracce viste; non lo
            # conosciamo a priori, quindi lo aggiorniamo per difetto.
            self._total_set = True

        key = ev.song_id or ev.video_id
        item = TrackItem(
            key=key,
            title=ev.title or "",
            stage=ev.stage.value,
        )
        if ev.status == "start":
            item.state = "running"
        elif ev.status == "done":
            item.state = "done"
            job.done += 1
        elif ev.status == "error":
            item.state = "error"
            item.error = ev.error or ""
            job.done += 1
        job.tracks[key] = item
        self._track_model.upsert(item)
        self._job_model.touch(job)


class JobQueue(QObject):
    """Scheduler della coda: un job alla volta (max_concurrent_jobs = 1).

    Segnali:
    - ``activeChanged``:.emit quando il job attivo cambia.
    - ``lastMessage(str, str)``: testo + livello per la barra di stato.
    """

    activeChanged = Signal()
    jobsChanged = Signal()
    lastMessage = Signal(str, str)

    def __init__(self) -> None:
        super().__init__()
        self._jobs_model = JobModel()
        self._active: Optional[Job] = None
        self._task: Optional[asyncio.Task] = None
        # kind -> runner factory: callable(job, rep) -> JobState (awaitable)
        self._runners: dict[JobKind, Callable] = {}
        # Stato del job attivo (esposto a QML per la barra di stato)
        self._active_title = ""
        self._active_done = 0
        self._active_total = 0
        self._active_state = ""
        self._active_message = ""

    # ---- modelli esposti a QML ----

    jobs = Property(
        QObject,
        lambda self: self._jobs_model,
        notify=jobsChanged,
    )

    activeTitle = Property(
        str,
        lambda self: self._active_title,
        notify=activeChanged,
    )
    activeDone = Property(
        int,
        lambda self: self._active_done,
        notify=activeChanged,
    )
    activeTotal = Property(
        int,
        lambda self: self._active_total,
        notify=activeChanged,
    )
    activeState = Property(
        str,
        lambda self: self._active_state,
        notify=activeChanged,
    )
    activeMessage = Property(
        str,
        lambda self: self._active_message,
        notify=activeChanged,
    )

    @Slot(str, result=QObject)
    def tracks_for(self, job_id: str) -> Optional[TrackModel]:
        job = self._jobs_model.job_for_id(job_id)
        if job is None:
            return None
        # Il TrackModel viene creato dal Reporter al primo evento di song;
        # se ancora non c'è, restituiamo un modello vuoto (la ListView non
        # crasha e si popolera' quando arrivano gli eventi).
        if not job.tracks:
            return TrackModel()
        return job.tracks.get(next(iter(job.tracks))) and TrackModel() or TrackModel()

    def _set_active(self, job: Optional[Job]) -> None:
        self._active = job
        if job is None:
            self._active_title = ""
            self._active_done = 0
            self._active_total = 0
            self._active_state = ""
            self._active_message = ""
        else:
            self._active_title = job.title
            self._active_done = job.done
            self._active_total = job.total
            self._active_state = job.state.value
            self._active_message = job.message
        self.activeChanged.emit()


    # ---- registration runner ----

    def register_runner(self, kind: JobKind, factory: Callable) -> None:
        self._runners[kind] = factory

    # ---- enqueue ----

    @Slot(str, str, dict)
    def enqueue(self, kind: str, title: str, params: dict) -> str:
        jk = JobKind(kind)
        job = Job(kind=jk, title=title, params=params)
        self._jobs_model.add(job)
        self.lastMessage.emit(f"Accodato: {title}", "info")
        self._maybe_start()
        return job.id

    @Slot(str)
    def cancel(self, job_id: str) -> None:
        job = self._jobs_model.job_for_id(job_id)
        if job is None:
            return
        if job is self._active and self._task is not None:
            self._task.cancel()
        else:
            job.state = JobState.CANCELLED
            self._jobs_model.touch(job)
        self.lastMessage.emit(f"Annullato: {job.title}", "warning")

    @Slot()
    def clear_finished(self) -> None:
        self._jobs_model.remove_finished()

    # ---- scheduler ----

    def _maybe_start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        next_job = next((j for j in self._jobs_model._jobs if j.state == JobState.QUEUED), None)
        if next_job is None:
            self._set_active(None)
            return
        self._start_job(next_job)

    def _start_job(self, job: Job) -> None:
        self._set_active(job)
        job.state = JobState.RUNNING
        self.lastMessage.emit(f"In esecuzione: {job.title}", "info")

        async def _run():
            try:
                factory = self._runners.get(job.kind)
                if factory is None:
                    raise RuntimeError(f"Nessun runner registrato per {job.kind}")
                rep = Reporter(job, self._jobs_model)
                state = await factory(job, rep)
                job.state = JobState(state) if isinstance(state, str) else state
            except asyncio.CancelledError:
                job.state = JobState.CANCELLED
                raise
            except Exception as exc:  # noqa: BLE001
                job.state = JobState.FAILED
                job.message = f"Errore: {exc}"
                self.lastMessage.emit(f"Fallito: {job.title} — {exc}", "danger")
            finally:
                self._jobs_model.touch(job)
                self._task = None
                self._set_active(None)
                self._maybe_start()

        self._task = asyncio.ensure_future(_run())

    async def shutdown(self, grace: float = 8.0) -> None:
        """Annulla il job attivo e attende la fine, con timeout."""
        if self._task is not None:
            self._task.cancel()
            try:
                await asyncio.wait_for(self._task, timeout=grace)
            except (asyncio.CancelledError, asyncio.TimeoutError):
                pass
        self._task = None
        self._active = None
        self.activeChanged.emit()
