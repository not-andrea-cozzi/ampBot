import re
from datetime import datetime
from typing import List, Optional

from sqlalchemy import BigInteger, String, Text, Integer, DateTime, ForeignKey, Index, Boolean
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from bot.database.models.base import Base


class AppleMusicAlbum(Base):
    """
    Modello ORM allineato allo schema PostgreSQL reale di apple_music_albums.

    Colonne iTunes esistenti (mantenute per retrocompatibilità con
    LocalDbMatcher e ItunesPersistence) più le nuove colonne AMP:
      - record_label      : etichetta discografica (da AMP album.attributes.recordLabel)
      - upc               : codice UPC dell'album (da AMP album.attributes.upc)
      - amp_metadata      : JSONB con editorialNotes, audioTraits, offers,
                            isCompilation, isSingle e altri campi AMP.
    """
    __tablename__ = 'apple_music_albums'

    collection_id:             Mapped[int]           = mapped_column(BigInteger, primary_key=True)
    wrapper_type:              Mapped[Optional[str]]  = mapped_column(String(50))
    collection_type:           Mapped[Optional[str]]  = mapped_column(String(50))
    artist_id:                 Mapped[Optional[int]]  = mapped_column(BigInteger, ForeignKey("apple_music_artists.artist_id", ondelete="SET NULL"))
    amg_artist_id:              Mapped[Optional[int]] = mapped_column(BigInteger)
    artist_name:                Mapped[Optional[str]]  = mapped_column(String(255))
    collection_name:           Mapped[Optional[str]]  = mapped_column(String(255))
    collection_censored_name:  Mapped[Optional[str]]  = mapped_column(String(255))
    collection_explicitness:   Mapped[Optional[str]]  = mapped_column(String(20))
    content_advisory_rating:   Mapped[Optional[str]]  = mapped_column(String(20))
    track_count:               Mapped[Optional[int]]  = mapped_column(Integer)
    country:                   Mapped[Optional[str]]  = mapped_column(String(10))
    currency:                  Mapped[Optional[str]]  = mapped_column(String(10))
    release_date:              Mapped[Optional[datetime]] = mapped_column(DateTime)
    primary_genre_name:        Mapped[Optional[str]]  = mapped_column(String(100))
    copyright:                 Mapped[Optional[str]]  = mapped_column(Text)

    # --- Nuove colonne AMP ---
    record_label:              Mapped[Optional[str]]  = mapped_column(String(255))
    upc:                       Mapped[Optional[str]]  = mapped_column(String(20))
    amp_metadata:              Mapped[Optional[dict]] = mapped_column(JSONB)
    is_compilation:            Mapped[Optional[bool]] = mapped_column(Boolean)
    is_single:                 Mapped[Optional[bool]] = mapped_column(Boolean)

    __table_args__ = (
        Index("ix_albums_artist_id", "artist_id"),
    )

    tracks: Mapped[List["AppleMusicTrack"]] = relationship(
        back_populates="album",
        cascade="all, delete-orphan",
    )


class AppleMusicTrack(Base):
    """
    Modello ORM allineato allo schema PostgreSQL reale di apple_music_tracks.

    Tutte le colonne iTunes esistenti sono mantenute (già Optional) per
    garantire retrocompatibilità con LocalDbMatcher e ItunesPersistence.
    Le nuove colonne AMP sono:
      - composer_name   : nome del compositore (da AMP song.attributes.composerName)
      - preview_url     : URL di anteprima (da AMP)
      - has_lyrics      : booleano, presenza testo (da AMP lyricsExcerpt)
      - amp_metadata    : JSONB con credit-artists, role-categories, lyricsExcerpt,
                          offers, palette artwork e altri campi AMP.

    Il setter artwork_url normalizza sia i template numerici (/100x100bb.jpg)
    sia i template AMP ({w}x{h}bb.{f} / {w}x{h}bb.jpg).
    """
    __tablename__ = 'apple_music_tracks'

    track_id:               Mapped[int]           = mapped_column(BigInteger, primary_key=True)
    artist_id:              Mapped[Optional[int]]  = mapped_column(BigInteger, ForeignKey("apple_music_artists.artist_id", ondelete="SET NULL"))
    collection_id:          Mapped[Optional[int]]  = mapped_column(BigInteger, ForeignKey("apple_music_albums.collection_id", ondelete="CASCADE"))
    artist_name:            Mapped[Optional[str]]  = mapped_column(String(255))
    collection_name:        Mapped[Optional[str]]  = mapped_column(String(255))
    collection_censored_name: Mapped[Optional[str]] = mapped_column(String(255))
    track_name:             Mapped[Optional[str]]  = mapped_column(String(255))
    track_censored_name:    Mapped[Optional[str]]  = mapped_column(String(255))
    collection_artist_name: Mapped[Optional[str]]  = mapped_column(String(255))
    wrapper_type:            Mapped[Optional[str]]  = mapped_column(String(50))
    kind:                    Mapped[Optional[str]]  = mapped_column(String(50))
    _artwork_url:           Mapped[Optional[str]]  = mapped_column("artwork_url", Text)
    track_explicitness:     Mapped[Optional[str]]  = mapped_column(String(20))
    collection_explicitness: Mapped[Optional[str]] = mapped_column(String(20))
    content_advisory_rating: Mapped[Optional[str]] = mapped_column(String(20))
    disc_count:              Mapped[Optional[int]]  = mapped_column(Integer)
    disc_number:             Mapped[Optional[int]]  = mapped_column(Integer)
    track_count:             Mapped[Optional[int]]  = mapped_column(Integer)
    track_number:            Mapped[Optional[int]]  = mapped_column(Integer)
    track_time_millis:       Mapped[Optional[int]]  = mapped_column(Integer)
    country:                 Mapped[Optional[str]]  = mapped_column(String(10))
    currency:                Mapped[Optional[str]]  = mapped_column(String(10))
    release_date:            Mapped[Optional[datetime]] = mapped_column(DateTime)
    primary_genre_name:      Mapped[Optional[str]]  = mapped_column(String(100))
    isrc:                    Mapped[Optional[str]]  = mapped_column(String(12))

    # upc e' di album, non di traccia (vedi commento in merge_track): non e'
    # memorizzato per ogni riga track per risparmio spazio. Si legge da
    # AppleMusicAlbum.upc e si mette in SongMeta (local_db_matcher.to_meta),
    # analogamente a is_compilation/is_single.

    # --- Nuove colonne AMP ---
    composer_name:          Mapped[Optional[str]]  = mapped_column(Text)
    preview_url:            Mapped[Optional[str]]  = mapped_column(Text)
    has_lyrics:             Mapped[Optional[bool]] = mapped_column(Boolean)
    amp_metadata:           Mapped[Optional[dict]] = mapped_column(JSONB)

    __table_args__ = (
        Index("ix_tracks_isrc", "isrc"),
        Index("ix_tracks_artist_id", "artist_id"),
        Index("ix_tracks_collection_id", "collection_id"),
        Index("ix_tracks_track_name", "track_name"),
    )

    album: Mapped["AppleMusicAlbum"] = relationship(back_populates="tracks")

    @property
    def artwork_url(self) -> Optional[str]:
        return self._artwork_url

    @artwork_url.setter
    def artwork_url(self, value: Optional[str]):
        if not value:
            self._artwork_url = None
            return
        normalized = re.sub(
            r"/(?:\d+x\d+|\{w\}x\{h\})bb\.(?:jpg|\{f\})$",
            "/1000x1000bb.jpg",
            value,
        )
        self._artwork_url = normalized


class AppleMusicArtist(Base):
    """
    Anagrafica artisti Apple Music. Collegata a AppleMusicTrack/AppleMusicAlbum
    tramite ArtistId.

    Nuova colonna AMP:
      - amp_metadata : JSONB con artwork artista e metadati extra.
    """
    __tablename__ = 'apple_music_artists'

    artist_id:           Mapped[int]           = mapped_column(BigInteger, primary_key=True)
    artist_name:         Mapped[Optional[str]] = mapped_column(String(255))
    artist_type:         Mapped[Optional[str]] = mapped_column(String(50))
    artist_link_url:     Mapped[Optional[str]] = mapped_column(Text)
    amg_artist_id:       Mapped[Optional[int]] = mapped_column(BigInteger)
    primary_genre_name:  Mapped[Optional[str]] = mapped_column(String(100))
    primary_genre_id:    Mapped[Optional[int]] = mapped_column(Integer)

    # --- Nuova colonna AMP ---
    amp_metadata:        Mapped[Optional[dict]] = mapped_column(JSONB)
