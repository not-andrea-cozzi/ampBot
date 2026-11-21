"""Service di accesso alle tabelle del database locale."""

from bot.database.services.album import AlbumService
from bot.database.services.artist import ArtistService
from bot.database.services.base import BaseService
from bot.database.services.track import TrackService

__all__ = ["BaseService", "AlbumService", "ArtistService", "TrackService"]
