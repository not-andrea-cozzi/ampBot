"""Modelli ORM: base dichiarativa unica + tabelle iTunes e Deezer."""

from bot.database.models.base import Base
from bot.database.models.deezer import DeezerAlbumMeta
from bot.database.models.itunes import (
    AppleMusicAlbum,
    AppleMusicArtist,
    AppleMusicTrack,
)

__all__ = [
    "Base", "AppleMusicAlbum", "AppleMusicArtist", "AppleMusicTrack",
    "DeezerAlbumMeta",
]
