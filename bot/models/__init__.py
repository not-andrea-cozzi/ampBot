"""Modello di dominio: song, metadati, tag e gestione file."""

from bot.models.file_manager import SongFileManager
from bot.models.release_edition import ReleaseEdition, ReleaseKind
from bot.models.song import Song, SongStatus
from bot.models.song_meta import SongMeta
from bot.models.tag_writer import SongMetaWriter

__all__ = [
    "Song", "SongStatus", "SongMeta", "SongMetaWriter",
    "SongFileManager", "ReleaseEdition", "ReleaseKind",
]
