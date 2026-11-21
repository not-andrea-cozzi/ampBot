# bot/models/song_meta.py
from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from typing import Optional, Set


@dataclass
class SongMeta:
    title:          str           = ""
    artist:         str           = ""
    album:          str           = ""
    album_artist:   str           = ""
    year:           str           = ""
    # Data pubblicazione completa (YYYY-MM-DD): ordina meglio del solo anno
    # (es. "2023-01-15" > "2023") e serve a costruire il tag "©day" nel
    # formato "mese giorno, anno" (es. "January 15, 2023").
    release_date:   str           = ""
    genre:          str           = ""
    label:          str           = ""
    country:        str           = ""
    # artisti della SINGOLA traccia concatenati (es. "Justice, SZA, King Gizzard ..."),
    # forniti da Spotify/Deezer/MusicBrainz come artisti del brano. NON è l'artista
    # dell'album: nelle compilation NON contiene mai "Various Artists" (quello sta in
    # album_artist). Sicuro per scrivere l'atomo ©ART.
    artist_collection:  str       = ""
    # nome artista canonico della singola traccia (AppleMusicArtists / DB locale),
    # MAI ripulito: priorità massima in scrittura tag dopo artist_collection.
    raw_artist_name:    str       = ""
    composer:       str           = ""
    copyright:      str           = ""

    track_number:   int           = 0
    disc_number:    int           = 0
    total_tracks:   int           = 0
    total_discs:    int           = 0

    explicit:       bool          = False
    compilation:    bool          = False
    media_type:     int           = 1
    matched:        bool          = False

    duration_ms:    Optional[int] = None

    cover_url:      str           = ""
    preview_url:    str           = ""

    isrc:           str           = ""
    upc:            str           = ""
    video_id:       str           = ""

    # --- Campi AMP (Apple Music API) ---
    amp_audio_traits:    list[str]           = field(default_factory=list)  # tratti audio catalogo AMP (non bitrate file locale)
    has_lyrics:          Optional[bool]      = None     # presenza testo (da lyricsExcerpt)
    credit_artists:      Optional[dict]      = None     # {ruolo: [nomi]} es. {"PRODUCER": ["Nome"], "SONGWRITER": [...]}
    editorial_notes:     Optional[str]       = ""        # note editoriali AMP (editorialNotes.standard pulito)
    description:         str                 = ""        # editorialNotes.short (album) -> atomo MP4 "desc"
    amp_is_compilation:  Optional[bool]      = None     # album.attributes.isCompilation (ufficiale AMP)
    is_single:           Optional[bool]      = None     # album.attributes.isSingle (ufficiale AMP)
    content_advisory_rating: Optional[str]  = ""        # "Explicit" / "Clean" (dettaglio oltre a explicit bool)
    collection_explicitness: Optional[str] = ""        # explicitness dell'album

    sort_title:          str      = ""
    sort_artist:         str      = ""
    sort_album:          str      = ""
    sort_album_artist:   str      = ""

    itunes_track_id:      str     = ""
    itunes_artist_id:     str     = ""
    itunes_collection_id: str     = ""

    mb_track_id:          str     = ""
    mb_album_id:          str     = ""
    mb_artist_id:         str     = ""
    mb_album_artist_id:   str     = ""
    mb_release_group_id:  str     = ""

    _preserved_suffix: str        = field(default="", repr=False)
    _raw_artist_full:  str        = field(default="", repr=False)
    _playlist_title:   str        = field(default="", repr=False)
    _playlist_id:      str        = field(default="", repr=False)
    _ytmusic_score:    float      = field(default=0.0, repr=False)

    def get(self, key: str, default=None):
        return getattr(self, key, default)

    def set(self, key: str, value) -> None:
        if hasattr(self, key):
            setattr(self, key, value)

    def set_if_empty(self, key: str, value) -> bool:
        if not hasattr(self, key):
            return False
        current = getattr(self, key)
        is_empty = current is None or current == "" or current == 0 or current is False
        if is_empty and value not in (None, "", 0, False):
            setattr(self, key, value)
            return True
        return False

    def apply(self, data: dict, overwrite_keys: Optional[Set[str]] = None) -> None:
        ow: Set[str] = overwrite_keys or set()
        for key, value in data.items():
            if not hasattr(self, key):
                continue
            if value is None or value == "":
                continue
            if isinstance(value, (int, float)) and value == 0:
                continue
            if key in ow:
                setattr(self, key, value)
            else:
                self.set_if_empty(key, value)

    def clear_internals(self) -> None:
        self._preserved_suffix = ""
        self._raw_artist_full  = ""
        self._playlist_title   = ""
        self._playlist_id      = ""
        self._ytmusic_score    = 0.0

    _INTERNAL_FIELDS = frozenset({
        "_preserved_suffix", "_raw_artist_full",
        "_playlist_title", "_playlist_id", "_ytmusic_score",
    })

    def to_dict(self, include_internals: bool = False) -> dict:
        d = asdict(self)
        if not include_internals:
            d = {k: v for k, v in d.items() if k not in self._INTERNAL_FIELDS}
        return d

    def to_json(self, indent: int = 2, include_internals: bool = False) -> str:
        return json.dumps(
            self.to_dict(include_internals=include_internals),
            indent=indent, ensure_ascii=False, default=str,
        )

    def dump_meta(self, logger: logging.Logger) -> None:
        lines = [f"  {k}: {v!r}" for k, v in self.to_dict(include_internals=True).items()]
        logger.error("[SongMeta] dump:\n" + "\n".join(lines))
