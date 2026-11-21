from typing import Optional, Sequence

from sqlalchemy import inspect, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from bot.database.models.itunes import AppleMusicAlbum
from bot.database.services.base import BaseService


class AlbumService(BaseService):

    # ---------- READ ----------

    @staticmethod
    async def get(
        session: AsyncSession,
        collection_id: int,
        with_tracks: bool = False,
    ) -> Optional[AppleMusicAlbum]:
        stmt = select(AppleMusicAlbum).where(
            AppleMusicAlbum.collection_id == collection_id
        )
        if with_tracks:
            stmt = stmt.options(selectinload(AppleMusicAlbum.tracks))
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    async def get_all(
        session: AsyncSession,
        limit: int = 100,
        offset: int = 0,
        with_tracks: bool = False,
    ) -> Sequence[AppleMusicAlbum]:
        stmt = select(AppleMusicAlbum).limit(limit).offset(offset)
        if with_tracks:
            stmt = stmt.options(selectinload(AppleMusicAlbum.tracks))
        result = await session.execute(stmt)
        return result.scalars().all()

    # ---------- WRITE (single) ----------

    @staticmethod
    async def save(
        session: AsyncSession,
        album: AppleMusicAlbum,
        *,
        skip_if_readonly: bool = False,
    ) -> AppleMusicAlbum:
        """
        Upsert di una singola istanza.

        Usa INSERT ... ON CONFLICT ... DO UPDATE (atomico lato DB) invece di
        session.merge(): con più sessioni concorrenti (un thread/task per
        song) due merge() sullo stesso collection_id possono entrambi
        vedere "non esiste" e tentare INSERT, causando errore di unique violation.

        `skip_if_readonly`: vedi TrackService.save — propagato dal pipeline
        quando l'album proviene da un DB-hit e non deve essere riscritto.
        """
        if skip_if_readonly:
            return album
        await AlbumService.bulk_upsert(session, [album])
        refreshed = await AlbumService.get(session, album.collection_id)
        return refreshed or album

    # ---------- WRITE (bulk) ----------

    @staticmethod
    async def bulk_upsert(
        session: AsyncSession,
        albums: Sequence[AppleMusicAlbum],
        *,
        skip_if_readonly: bool = False,
    ) -> int:
        """
        Upsert batch via INSERT ... ON CONFLICT ... DO UPDATE (dialect PostgreSQL).

        IMPORTANTE: dialects.postgresql.insert(Model) è Core, non ORM-aware.
        .values() deve usare nomi COLONNA DB, non attributi Python.
        """
        if skip_if_readonly or not albums:
            return 0

        mapper = inspect(AppleMusicAlbum)
        _SKIP_ATTR = {"collection_id"}

        col_attrs = [a for a in mapper.column_attrs if a.key not in _SKIP_ATTR]
        attr_to_col = {a.key: a.expression.name for a in col_attrs}  # type: ignore[attr-defined]
        pk_col = "collection_id"

        rows = [
            {attr_to_col[a.key]: getattr(album, a.key) for a in col_attrs}
            | {pk_col: album.collection_id}
            for album in albums
        ]

        stmt = insert(AppleMusicAlbum).values(rows)
        stmt = stmt.on_conflict_do_update(
            index_elements=[pk_col],
            set_={col: stmt.excluded[col] for col in attr_to_col.values()},
        )

        try:
            await session.execute(stmt)
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        return len(rows)

    # ---------- UPDATE (parziale) ----------

    @staticmethod
    async def update(
        session: AsyncSession,
        collection_id: int,
        data: dict,
    ) -> Optional[AppleMusicAlbum]:
        album = await AlbumService.get(session, collection_id)
        if not album:
            return None
        for key, value in data.items():
            if key != "collection_id" and hasattr(album, key):
                setattr(album, key, value)
        await BaseService._commit_refresh(session, album)
        return album

    # ---------- DELETE ----------

    @staticmethod
    async def delete(session: AsyncSession, collection_id: int) -> bool:
        album = await AlbumService.get(session, collection_id)
        if not album:
            return False
        await session.delete(album)
        await session.commit()
        return True