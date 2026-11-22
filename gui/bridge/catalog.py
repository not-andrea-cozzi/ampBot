"""Catalogo: ricerca e modifica record nel database Apple Music.

Esposto a QML come context property ``Catalog`` (bridge Fase 5).

- ``results``: modello (QAbstractListModel) dei risultati dell'ultima ricerca.
- ``search(q, entity)``: lancia una ricerca asincrona su tracce/album/artisti.
- ``updateEntity(model, pk, expectedJson, changesJson)``: modifica un record con
  controllo di concorrenza ottimistico; il risultato arriva via signal
  ``updateResult(str)`` (JSON con ok/errore/conflitto).
- ``picked(str)``: l'utente ha richiesto di usare un collection_id in var.
- ``error(str)``: errore di ricerca o modifica.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass
from typing import Any, Optional

from PySide6.QtCore import (
    QAbstractListModel, QModelIndex, QObject, Qt, Signal, Slot, Property,
)
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from bot.database.models.itunes import AppleMusicAlbum, AppleMusicArtist, AppleMusicTrack

# Colonne su cui è consentito ordinare (whitelist anti-iniezione SQL).
TRACK_ORDER_WHITELIST = {
    "track_id", "track_name", "artist_name", "collection_name",
    "track_number", "disc_number", "primary_genre_name", "isrc", "release_date",
}
ALBUM_ORDER_WHITELIST = {
    "collection_id", "collection_name", "artist_name", "primary_genre_name",
    "track_count", "release_date", "is_compilation",
}
ARTIST_ORDER_WHITELIST = {"artist_id", "artist_name", "primary_genre_name"}

PAGE_SIZE = 50

ISRC_RE = re.compile(r"[A-Z]{2}[A-Z0-9]{3}\d{7}")


class ValidationError(ValueError):
    pass


class ConflictError(RuntimeError):
    pass


@dataclass(frozen=True)
class FieldSpec:
    kind: str                          # "str" | "int" | "bool" | "choice"
    max_len: Optional[int] = None
    min_val: Optional[int] = None
    choices: tuple = ()
    pattern: Optional[re.Pattern] = None
    nullable: bool = True

    def validate(self, value: Any) -> Any:
        if value is None or value == "":
            if self.nullable:
                return None
            raise ValidationError("campo obbligatorio")
        if self.kind == "str":
            s = str(value).strip()
            if self.max_len and len(s) > self.max_len:
                raise ValidationError(f"max {self.max_len} caratteri")
            if self.pattern and not self.pattern.fullmatch(s):
                raise ValidationError("formato non valido")
            return s
        if self.kind == "int":
            try:
                n = int(value)
            except (TypeError, ValueError):
                raise ValidationError("numero intero richiesto")
            if self.min_val is not None and n < self.min_val:
                raise ValidationError(f"minimo {self.min_val}")
            return n
        if self.kind == "bool":
            return bool(value)
        if self.kind == "choice":
            if value not in self.choices:
                raise ValidationError(f"valori ammessi: {', '.join(self.choices)}")
            return value
        raise ValidationError("tipo non supportato")


TRACK_FIELDS = {
    "track_name": FieldSpec("str", 255, nullable=False),
    "artist_name": FieldSpec("str", 255),
    "collection_name": FieldSpec("str", 255),
    "track_number": FieldSpec("int", min_val=0),
    "disc_number": FieldSpec("int", min_val=1),
    "disc_count": FieldSpec("int", min_val=1),
    "isrc": FieldSpec("str", 12, pattern=ISRC_RE),
    "composer_name": FieldSpec("str"),
    "primary_genre_name": FieldSpec("str", 100),
    "track_explicitness": FieldSpec("choice", choices=("explicit", "notExplicit", "cleaned")),
}
ALBUM_FIELDS = {
    "collection_name": FieldSpec("str", 255, nullable=False),
    "artist_name": FieldSpec("str", 255),
    "primary_genre_name": FieldSpec("str", 100),
    "copyright": FieldSpec("str"),
    "record_label": FieldSpec("str", 255),
    "upc": FieldSpec("str", 20),
    "track_count": FieldSpec("int", min_val=0),
    "is_compilation": FieldSpec("bool"),
    "is_single": FieldSpec("bool"),
}
ARTIST_FIELDS = {"artist_name": FieldSpec("str", 255, nullable=False)}


class CatalogListModel(QAbstractListModel):
    """Modello Qt per i risultati di ricerca del catalogo (esposto a QML)."""

    IdRole = Qt.UserRole + 1
    NameRole = Qt.UserRole + 2
    SubtitleRole = Qt.UserRole + 3
    EntityRole = Qt.UserRole + 4
    CollectionIdRole = Qt.UserRole + 5
    TrackNumberRole = Qt.UserRole + 6
    DiscNumberRole = Qt.UserRole + 7
    IsrcRole = Qt.UserRole + 8
    GenreRole = Qt.UserRole + 9
    ExplicitnessRole = Qt.UserRole + 10
    TrackCountRole = Qt.UserRole + 11
    UpcRole = Qt.UserRole + 12
    IsCompilationRole = Qt.UserRole + 13
    ArtistIdRole = Qt.UserRole + 14

    def __init__(self) -> None:
        super().__init__()
        self._rows: list[dict] = []

    def roleNames(self) -> dict[int, bytes]:
        return {
            self.IdRole: b"id",
            self.NameRole: b"name",
            self.SubtitleRole: b"subtitle",
            self.EntityRole: b"entity",
            self.CollectionIdRole: b"collectionId",
            self.TrackNumberRole: b"trackNumber",
            self.DiscNumberRole: b"discNumber",
            self.IsrcRole: b"isrc",
            self.GenreRole: b"genre",
            self.ExplicitnessRole: b"explicitness",
            self.TrackCountRole: b"trackCount",
            self.UpcRole: b"upc",
            self.IsCompilationRole: b"isCompilation",
            self.ArtistIdRole: b"artistId",
        }

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        if not (0 <= index.row() < len(self._rows)):
            return None
        return self._rows[index.row()].get(role)

    def setRows(self, rows: list[dict]) -> None:
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()

    def row(self, index: int) -> Optional[dict]:
        if 0 <= index < len(self._rows):
            return self._rows[index]
        return None


async def _count_rows(session: AsyncSession, stmt) -> int:
    sub = stmt.with_only_columns(func.count()).order_by(None).subquery()
    res = await session.execute(select(func.count()).select_from(sub))
    return res.scalar() or 0


def _like(q: str) -> str:
    return f"%{q.replace('%', '\\%').replace('_', '\\_')}%"


class CatalogBridge(QObject):
    """Bridge catalogo <-> QML."""

    resultsChanged = Signal()
    updateResult = Signal(str)   # JSON risultato modifica
    picked = Signal(str)         # collection_id da usare in var
    error = Signal(str)

    def __init__(self, session_factory) -> None:
        super().__init__()
        self._sf = session_factory
        self._results = CatalogListModel()

    # ---- modello esposto a QML ----

    results = Property(
        QObject,
        lambda self: self._results,
        notify=resultsChanged,
    )

    # ---- ricerca ----

    @Slot(str, str)
    def search(self, q: str, entity: str) -> None:
        """Lancia una ricerca asincrona. entity in {track, album, artist}."""
        asyncio.ensure_future(self._do_search(q, entity))

    async def _do_search(self, q: str, entity: str) -> None:
        try:
            if entity == "track":
                page = await self.search_tracks(q)
            elif entity == "album":
                page = await self.search_albums(q)
            elif entity == "artist":
                page = await self.search_artists(q)
            else:
                page = await self.search_tracks(q)
            normalized = [self._normalize_row(r, entity) for r in page.items]
            self._results.setRows(normalized)
            self.resultsChanged.emit()
        except Exception as exc:  # noqa: BLE001
            self.error.emit(str(exc))

    def _normalize_row(self, r: dict, entity: str) -> dict:
        out = dict(r)
        out["entity"] = entity
        if entity == "track":
            out["name"] = r.get("track_name", "")
            out["subtitle"] = f"{r.get('artist_name', '')} — {r.get('collection_name', '')}"
            out["id"] = r.get("track_id")
        elif entity == "album":
            out["name"] = r.get("collection_name", "")
            out["subtitle"] = f"{r.get('artist_name', '')} ({r.get('track_count', '')} tracce)"
            out["id"] = r.get("collection_id")
        else:
            out["name"] = r.get("artist_name", "")
            out["subtitle"] = r.get("primary_genre_name", "")
            out["id"] = r.get("artist_id")
        return out

    # ---- metodi di ricerca (async) ----

    async def search_tracks(
        self, q: str = "", offset: int = 0, limit: int = PAGE_SIZE,
        order_by: str = "track_id",
    ) -> Any:
        if order_by not in TRACK_ORDER_WHITELIST:
            order_by = "track_id"
        limit = max(1, min(limit, 200))
        offset = max(0, offset)
        async with self._sf() as session:
            stmt = select(AppleMusicTrack)
            if q:
                like = _like(q)
                conditions = [
                    AppleMusicTrack.track_name.ilike(like),
                    AppleMusicTrack.artist_name.ilike(like),
                    AppleMusicTrack.collection_name.ilike(like),
                ]
                if q.isupper() and len(q) >= 2 and ISRC_RE.fullmatch(q):
                    conditions.append(AppleMusicTrack.isrc == q)
                stmt = stmt.where(or_(*conditions))
            total = await _count_rows(session, stmt)
            col = getattr(AppleMusicTrack, order_by, AppleMusicTrack.track_id)
            stmt = stmt.order_by(col).offset(offset).limit(limit)
            res = await session.execute(stmt)
            rows = res.scalars().all()
            items = [
                {
                    "track_id": r.track_id,
                    "collection_id": r.collection_id,
                    "track_name": r.track_name,
                    "artist_name": r.artist_name,
                    "collection_name": r.collection_name,
                    "track_number": r.track_number,
                    "disc_number": r.disc_number,
                    "isrc": r.isrc,
                    "primary_genre_name": r.primary_genre_name,
                    "track_explicitness": r.track_explicitness,
                }
                for r in rows
            ]
        return _Page(items=items, total=total or 0, offset=offset, limit=limit)

    async def search_albums(
        self, q: str = "", offset: int = 0, limit: int = PAGE_SIZE,
        order_by: str = "collection_id",
    ) -> Any:
        if order_by not in ALBUM_ORDER_WHITELIST:
            order_by = "collection_id"
        limit = max(1, min(limit, 200))
        offset = max(0, offset)
        async with self._sf() as session:
            stmt = select(AppleMusicAlbum)
            if q:
                like = _like(q)
                stmt = stmt.where(
                    or_(
                        AppleMusicAlbum.collection_name.ilike(like),
                        AppleMusicAlbum.artist_name.ilike(like),
                        AppleMusicAlbum.upc.ilike(like),
                    )
                )
            total = await _count_rows(session, stmt)
            col = getattr(AppleMusicAlbum, order_by, AppleMusicAlbum.collection_id)
            stmt = stmt.order_by(col).offset(offset).limit(limit)
            res = await session.execute(stmt)
            rows = res.scalars().all()
            items = [
                {
                    "collection_id": r.collection_id,
                    "artist_id": r.artist_id,
                    "collection_name": r.collection_name,
                    "artist_name": r.artist_name,
                    "primary_genre_name": r.primary_genre_name,
                    "track_count": r.track_count,
                    "is_compilation": r.is_compilation,
                    "upc": r.upc,
                }
                for r in rows
            ]
        return _Page(items=items, total=total or 0, offset=offset, limit=limit)

    async def search_artists(
        self, q: str = "", offset: int = 0, limit: int = PAGE_SIZE,
        order_by: str = "artist_id",
    ) -> Any:
        if order_by not in ARTIST_ORDER_WHITELIST:
            order_by = "artist_id"
        limit = max(1, min(limit, 200))
        offset = max(0, offset)
        async with self._sf() as session:
            stmt = select(AppleMusicArtist)
            if q:
                like = _like(q)
                stmt = stmt.where(AppleMusicArtist.artist_name.ilike(like))
            total = await _count_rows(session, stmt)
            col = getattr(AppleMusicArtist, order_by, AppleMusicArtist.artist_id)
            stmt = stmt.order_by(col).offset(offset).limit(limit)
            res = await session.execute(stmt)
            rows = res.scalars().all()
            items = [
                {
                    "artist_id": r.artist_id,
                    "artist_name": r.artist_name,
                    "primary_genre_name": r.primary_genre_name,
                }
                for r in rows
            ]
        return _Page(items=items, total=total or 0, offset=offset, limit=limit)

    # ---- modifica ----

    @Slot(str, int, str, str)
    def updateEntity(
        self, model: str, pk: int, expectedJson: str, changesJson: str
    ) -> None:
        """Modifica un record con controllo ottimistico di concorrenza.

        Il risultato arriva via signal ``updateResult(str)`` (JSON).
        """
        asyncio.ensure_future(self._do_update(model, pk, expectedJson, changesJson))

    async def _do_update(
        self, model: str, pk: int, expectedJson: str, changesJson: str
    ) -> None:
        try:
            expected = json.loads(expectedJson or "{}")
            changes = json.loads(changesJson or "{}")
        except json.JSONDecodeError as exc:
            self.updateResult.emit(json.dumps({"errore": f"JSON non valido: {exc}"}))
            return

        specs_map = {
            "track": TRACK_FIELDS,
            "album": ALBUM_FIELDS,
            "artist": ARTIST_FIELDS,
        }
        model_map = {
            "track": AppleMusicTrack,
            "album": AppleMusicAlbum,
            "artist": AppleMusicArtist,
        }
        specs = specs_map.get(model)
        orm = model_map.get(model)
        if specs is None or orm is None:
            self.updateResult.emit(
                json.dumps({"errore": f"modello non modificabile: {model}"})
            )
            return

        try:
            result = await update_entity(self._sf, orm, pk, specs, expected, changes)
            self.updateResult.emit(
                json.dumps({"ok": True, "campi": {k: v for k, v in result.items()}})
            )
        except ConflictError as exc:
            self.updateResult.emit(json.dumps({"conflitto": str(exc)}))
        except ValidationError as exc:
            self.updateResult.emit(json.dumps({"errore": str(exc)}))
        except LookupError as exc:
            self.updateResult.emit(json.dumps({"errore": str(exc)}))
        except Exception as exc:  # noqa: BLE001
            self.updateResult.emit(
                json.dumps({"errore": f"{type(exc).__name__}: {exc}"})
            )


@dataclass
class _Page:
    items: list[dict]
    total: int
    offset: int
    limit: int


async def update_entity(
    session_factory,
    model: Any,
    pk_value: int,
    specs: dict[str, FieldSpec],
    expected: dict[str, Any],
    changes: dict[str, Any],
) -> dict[str, Any]:
    """Aggiorna SOLO i campi cambiati con controllo ottimistico di concorrenza."""
    clean: dict[str, Any] = {}
    for key, value in changes.items():
        if key not in specs:
            raise ValidationError(f"campo non modificabile: {key}")
        clean[key] = specs[key].validate(value)
    async with session_factory() as session:
        row = await session.get(model, pk_value)
        if row is None:
            raise LookupError("record non trovato")
        for key, old in expected.items():
            if key in clean and getattr(row, key) != old:
                raise ConflictError(key)
        for key, value in clean.items():
            setattr(row, key, value)
        await session.commit()
    return clean
