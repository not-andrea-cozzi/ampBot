"""Servizi di accesso ai dati (logica fuori dal codice di UI)."""
from __future__ import annotations

from sqlalchemy import or_, select

from bot.database.models.itunes import AppleMusicTrack as T


def _esc(s: str) -> str:
    """Esegue l'escape dei caratteri speciali per LIKE/ILIKE."""
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def search_tracks(sf, text: str, limit: int = 200):
    """Cerca tracce per titolo, artista, album o ISRC.

    Restituisce righe (track_id, track_name, artist_name, collection_name,
    collection_id, isrc) come tuple, senza oggetti ORM.
    """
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
        return (await s.execute(stmt)).all()
