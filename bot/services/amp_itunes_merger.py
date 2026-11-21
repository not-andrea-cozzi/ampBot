"""Adapter di fusione AMP + iTunes Lookup.

Riceve il payload AMP (già parsato, formato map) e l'eventuale payload
iTunes Lookup, applica le regole di precedenza e restituisce dizionari
normalizzati con le chiavi delle colonne ORM (``AppleMusicTrack``,
``AppleMusicAlbum``, ``AppleMusicArtist``), pronti per essere passati ai
modelli o ai servizi di upsert.

Regole di precedenza (vedi §5.1 della specifica):
- AMP vince sempre su: track_name, artist_name, album_name, isrc, upc,
    composer_name, record_label, copyright, artwork_url,
    track_time_millis, release_date, track_number, disc_number,
    track_count, primary_genre_name.
- iTunes integra (solo se assente su AMP): disc_count, amg_artist_id,
    primary_genre_id, wrapper_type, collection_type,
    collection_censored_name, track_censored_name, country, currency.
- Fallback per ``disc_count``: se iTunes non e' disponibile ma si importa
    un intero album da AMP, ``disc_count = max(track.disc_number)``.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Optional


# ---------------------------------------------------------------------------
# Helper di estrazione
# ---------------------------------------------------------------------------

def _to_int(value: object) -> Optional[int]:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _to_float(value: object) -> Optional[float]:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _parse_iso_date(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except Exception:
        return None


def _first_or_none(lst: Optional[list]) -> Optional[object]:
    if not lst:
        return None
    return lst[0]


def _storefront_to_country(storefront: Optional[str]) -> Optional[str]:
    if not storefront:
        return None
    s = storefront.strip()
    if len(s) == 2:
        return s.upper()
    return s


def _get_nested(obj: Optional[dict], *path, default=None):
    """Esegue una navigazione sicura su dizionari annidati."""
    cur: object = obj
    for key in path:
        if not isinstance(cur, dict):
            return default
        cur = cur.get(key)
    return cur if cur is not None else default


# ---------------------------------------------------------------------------
# Risultati normalizzati
# ---------------------------------------------------------------------------

@dataclass
class MergedTrack:
    track_id: Optional[int] = None
    artist_id: Optional[int] = None
    collection_id: Optional[int] = None
    artist_name: Optional[str] = None
    collection_name: Optional[str] = None
    collection_censored_name: Optional[str] = None
    track_name: Optional[str] = None
    track_censored_name: Optional[str] = None
    collection_artist_name: Optional[str] = None
    wrapper_type: Optional[str] = None
    kind: Optional[str] = None
    artwork_url: Optional[str] = None
    track_explicitness: Optional[str] = None
    collection_explicitness: Optional[str] = None
    content_advisory_rating: Optional[str] = None
    disc_count: Optional[int] = None
    disc_number: Optional[int] = None
    track_count: Optional[int] = None
    track_number: Optional[int] = None
    track_time_millis: Optional[int] = None
    country: Optional[str] = None
    currency: Optional[str] = None
    release_date: Optional[datetime] = None
    primary_genre_name: Optional[str] = None
    isrc: Optional[str] = None
    upc: Optional[str] = None
    composer_name: Optional[str] = None
    preview_url: Optional[str] = None
    has_lyrics: Optional[bool] = None
    amp_metadata: Optional[dict] = None

    def to_dict(self) -> dict:
        return {
            "track_id": self.track_id,
            "artist_id": self.artist_id,
            "collection_id": self.collection_id,
            "artist_name": self.artist_name,
            "collection_name": self.collection_name,
            "collection_censored_name": self.collection_censored_name,
            "track_name": self.track_name,
            "track_censored_name": self.track_censored_name,
            "collection_artist_name": self.collection_artist_name,
            "wrapper_type": self.wrapper_type,
            "kind": self.kind,
            "artwork_url": self.artwork_url,
            "track_explicitness": self.track_explicitness,
            "collection_explicitness": self.collection_explicitness,
            "content_advisory_rating": self.content_advisory_rating,
            "disc_count": self.disc_count,
            "disc_number": self.disc_number,
            "track_count": self.track_count,
            "track_number": self.track_number,
            "track_time_millis": self.track_time_millis,
            "country": self.country,
            "currency": self.currency,
            "release_date": self.release_date,
            "primary_genre_name": self.primary_genre_name,
            "isrc": self.isrc,
            "upc": self.upc,
            "composer_name": self.composer_name,
            "preview_url": self.preview_url,
            "has_lyrics": self.has_lyrics,
            "amp_metadata": self.amp_metadata,
        }


@dataclass
class MergedAlbum:
    collection_id: Optional[int] = None
    artist_id: Optional[int] = None
    amg_artist_id: Optional[int] = None
    artist_name: Optional[str] = None
    collection_name: Optional[str] = None
    collection_censored_name: Optional[str] = None
    collection_explicitness: Optional[str] = None
    content_advisory_rating: Optional[str] = None
    track_count: Optional[int] = None
    country: Optional[str] = None
    currency: Optional[str] = None
    release_date: Optional[datetime] = None
    primary_genre_name: Optional[str] = None
    copyright: Optional[str] = None
    is_compilation: Optional[bool] = None   # album.attributes.isCompilation
    is_single: Optional[bool] = None        # album.attributes.isSingle
    wrapper_type: Optional[str] = None
    collection_type: Optional[str] = None
    record_label: Optional[str] = None
    upc: Optional[str] = None
    amp_metadata: Optional[dict] = None

    def to_dict(self) -> dict:
        return {
            "collection_id": self.collection_id,
            "artist_id": self.artist_id,
            "amg_artist_id": self.amg_artist_id,
            "artist_name": self.artist_name,
            "collection_name": self.collection_name,
            "collection_censored_name": self.collection_censored_name,
            "collection_explicitness": self.collection_explicitness,
            "content_advisory_rating": self.content_advisory_rating,
            "track_count": self.track_count,
            "country": self.country,
            "currency": self.currency,
            "release_date": self.release_date,
            "primary_genre_name": self.primary_genre_name,
            "copyright": self.copyright,
            "is_compilation": self.is_compilation,
            "is_single": self.is_single,
            "wrapper_type": self.wrapper_type,
            "collection_type": self.collection_type,
            "record_label": self.record_label,
            "upc": self.upc,
            "amp_metadata": self.amp_metadata,
        }


@dataclass
class MergedArtist:
    artist_id: Optional[int] = None
    artist_name: Optional[str] = None
    artist_type: Optional[str] = None
    artist_link_url: Optional[str] = None
    amg_artist_id: Optional[int] = None
    primary_genre_name: Optional[str] = None
    primary_genre_id: Optional[int] = None
    amp_metadata: Optional[dict] = None

    def to_dict(self) -> dict:
        return {
            "artist_id": self.artist_id,
            "artist_name": self.artist_name,
            "artist_type": self.artist_type,
            "artist_link_url": self.artist_link_url,
            "amg_artist_id": self.amg_artist_id,
            "primary_genre_name": self.primary_genre_name,
            "primary_genre_id": self.primary_genre_id,
            "amp_metadata": self.amp_metadata,
        }


# ---------------------------------------------------------------------------
# Estrazione da payload AMP (formato map)
# ---------------------------------------------------------------------------

def _amp_song_resource(resources: dict, song_id: str) -> Optional[dict]:
    """Ritorna la risorsa canzone dal blocco resources.songs (formato map).

    Nella risposta AMP, ``resources.songs`` e' un dict ``{id: entry}``,
    non ``{"data": [...]}``.
    """
    if not isinstance(resources, dict):
        return None
    songs = resources.get("songs")
    if not isinstance(songs, dict):
        return None
    entry = songs.get(str(song_id))
    if entry:
        return entry
    # Fallback: cerca per valore di "id" dentro ogni entry
    for entry in songs.values():
        if isinstance(entry, dict) and str(entry.get("id")) == str(song_id):
            return entry
    return None


def _amp_first_resource(resources: dict, key: str) -> Optional[dict]:
    """Ritorna la prima risorsa di una chiave resources (formato map).

    Nella risposta AMP, ``resources.<key>`` e' un dict ``{id: entry}``.
    """
    if not isinstance(resources, dict):
        return None
    entry = resources.get(key)
    if isinstance(entry, dict):
        for v in entry.values():
            if isinstance(v, dict):
                return v
    return entry


def _amp_resource_by_id(resources: dict, key: str, res_id: str | int) -> Optional[dict]:
    """Ritorna la risorsa con l'ID dato da una chiave resources (formato map)."""
    if not isinstance(resources, dict):
        return None
    entry = resources.get(key)
    if not isinstance(entry, dict):
        return None
    direct = entry.get(str(res_id))
    if direct:
        return direct
    for v in entry.values():
        if isinstance(v, dict) and str(v.get("id")) == str(res_id):
            return v
    return None


def _amp_attributes(resource: Optional[dict]) -> dict:
    if not isinstance(resource, dict):
        return {}
    return resource.get("attributes") or {}


_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _clean_editorial_text(text: Optional[str]) -> str:
    """Rimuove markup HTML (es. <i>, <em>, <br>) e decodifica entità (&amp;)."""
    if not text:
        return ""
    cleaned = text.replace("<br>", "\n").replace("<br/>", "\n").replace("<br />", "\n")
    cleaned = _HTML_TAG_RE.sub("", cleaned)
    return html.unescape(cleaned).strip()


def parse_album_fields(attrs: dict) -> dict:
    """Estrae i metadati di album AMP (attributes) mappandoli ai campi SongMeta.

    Restituisce un dizionario con chiavi: amp_is_compilation, is_single,
    copyright, description (editorialNotes.short), editorial_notes
    (editorialNotes.standard, fallback short) e amp_audio_traits.
    `offers` viene deliberatamente ignorato (dati commerciali, nessun atomo MP4).
    """
    if not isinstance(attrs, dict):
        attrs = {}

    raw_is_comp = attrs.get("isCompilation")
    amp_is_compilation = bool(raw_is_comp) if raw_is_comp is not None else None

    raw_is_single = attrs.get("isSingle")
    is_single = bool(raw_is_single) if raw_is_single is not None else None

    copyright_text = (attrs.get("copyright") or "").strip()

    ed_notes = attrs.get("editorialNotes") or {}
    if not isinstance(ed_notes, dict):
        ed_notes = {}
    description_short = _clean_editorial_text(ed_notes.get("short"))
    editorial_standard = _clean_editorial_text(ed_notes.get("standard")) or description_short

    audio_traits = [
        str(t).strip()
        for t in (attrs.get("audioTraits") or [])
        if t and str(t).strip()
    ]

    return {
        "amp_is_compilation": amp_is_compilation,
        "is_single": is_single,
        "copyright": copyright_text,
        "description": description_short,
        "editorial_notes": editorial_standard,
        "amp_audio_traits": audio_traits,
    }


def _amp_relationships(resource: Optional[dict]) -> dict:
    if not isinstance(resource, dict):
        return {}
    return resource.get("relationships") or {}


# ---------------------------------------------------------------------------
# Fusioni
# ---------------------------------------------------------------------------

def merge_track(
    song_id: str | int,
    amp_resources: dict,
    storefront: Optional[str] = None,
    itunes_track: Optional[dict] = None,
    album_disc_numbers: Optional[list[int]] = None,
) -> MergedTrack:
    """Fonde i dati AMP di una canzone con l'eventuale arricchimento iTunes.

    Args:
        song_id: ID della canzone (AMP).
        amp_resources: blocco ``resources`` della risposta AMP (formato map).
        storefront: storefront estratto dall'URL (es. ``us`` -> ``US``).
        itunes_track: dizionario del risultato iTunes Lookup per questa traccia
            (opzionale; usato solo come fallback per campi mancanti su AMP).
        album_disc_numbers: lista dei disc_number di tutte le tracce
            dell'album (per calcolare ``disc_count`` come fallback).
    """
    song_resource = _amp_song_resource(amp_resources, str(song_id))
    attrs = _amp_attributes(song_resource)
    rels = _amp_relationships(song_resource)

    # --- ID (AMP vince; iTunes fallback) ---
    track_id = (
        _to_int(attrs.get("trackId"))
        or _to_int(song_resource.get("id") if song_resource else None)
        or _to_int(song_id)
    )
    artist_id = None
    artist_rel = rels.get("artists")
    if isinstance(artist_rel, dict):
        artist_data = artist_rel.get("data") or []
        if artist_data:
            artist_id = _to_int(artist_data[0].get("id"))
    if artist_id is None and itunes_track:
        artist_id = _to_int(itunes_track.get("artistId"))

    collection_id = None
    album_rel = rels.get("albums")
    if isinstance(album_rel, dict):
        album_data = album_rel.get("data") or []
        if album_data:
            collection_id = _to_int(album_data[0].get("id"))
    if collection_id is None and itunes_track:
        collection_id = _to_int(itunes_track.get("collectionId"))

    # --- Campi testuali (AMP vince; iTunes fallback solo se assente) ---
    track_name = attrs.get("name") or (itunes_track.get("trackName") if itunes_track else None)
    artist_name = attrs.get("artistName") or (itunes_track.get("artistName") if itunes_track else None)
    collection_name = attrs.get("albumName") or (itunes_track.get("collectionName") if itunes_track else None)
    collection_artist_name = (
        attrs.get("albumArtistName")
        or (itunes_track.get("collectionArtistName") if itunes_track else None)
    )
    kind = (
        attrs.get("playParams", {}).get("kind")
        if isinstance(attrs.get("playParams"), dict)
        else None
    )
    if kind is None and itunes_track:
        kind = itunes_track.get("kind")

    # artwork_url: normalizzato via setter del modello (qui teniamo il valore raw)
    artwork_url = None
    artwork = attrs.get("artwork")
    if isinstance(artwork, dict):
        artwork_url = artwork.get("url")
    if artwork_url is None and itunes_track:
        artwork_url = itunes_track.get("artworkUrl100")

    # explicitness / advisory (AMP vince)
    content_rating = attrs.get("contentRating")
    track_explicitness = content_rating or (itunes_track.get("trackExplicitness") if itunes_track else None)
    content_advisory_rating = content_rating or (itunes_track.get("contentAdvisoryRating") if itunes_track else None)

    # numeri (AMP vince; iTunes fallback)
    disc_number = _to_int(attrs.get("discNumber"))
    if disc_number is None and itunes_track:
        disc_number = _to_int(itunes_track.get("discNumber"))

    track_number = _to_int(attrs.get("trackNumber"))
    if track_number is None and itunes_track:
        track_number = _to_int(itunes_track.get("trackNumber"))

    track_count = _to_int(attrs.get("trackCount"))
    if track_count is None and itunes_track:
        track_count = _to_int(itunes_track.get("trackCount"))
    if track_count is None and collection_id is not None and isinstance(amp_resources, dict):
        # trackCount e' un attributo dell'album, non della canzone:
        # recuperalo dall'album specifico della traccia tramite collection_id
        album_res = _amp_resource_by_id(amp_resources, "albums", collection_id)
        if album_res:
            track_count = _to_int(_amp_attributes(album_res).get("trackCount"))

    track_time_millis = _to_int(attrs.get("durationInMillis"))
    if track_time_millis is None and itunes_track:
        track_time_millis = _to_int(itunes_track.get("trackTimeMillis"))

    # release_date (AMP vince)
    release_date = _parse_iso_date(attrs.get("releaseDate"))
    if release_date is None and itunes_track:
        release_date = _parse_iso_date(itunes_track.get("releaseDate"))

    # primary_genre_name (AMP vince: primo elemento di genreNames)
    genre_names = attrs.get("genreNames")
    primary_genre_name = _first_or_none(genre_names) if isinstance(genre_names, list) else None
    if primary_genre_name is None and itunes_track:
        primary_genre_name = itunes_track.get("primaryGenreName")

    # --- Campi solo AMP (iTunes non li ha) ---
    isrc = attrs.get("isrc")
    composer_name = attrs.get("composerName")
    preview_url = (
        attrs.get("previewUrl")
        or (itunes_track.get("previewUrl") if itunes_track else None)
        or attrs.get("preview_url")
    )

    # has_lyrics da lyricsExcerpt
    lyrics_excerpt = attrs.get("lyricsExcerpt")
    has_lyrics = bool(lyrics_excerpt) if lyrics_excerpt is not None else None

    # upc e' di album, non di traccia -> None qui (viene dall'album)
    upc: Optional[str] = None

    # --- country / currency (iTunes integra se AMP manca) ---
    country = _storefront_to_country(storefront)
    if country is None and itunes_track:
        country = itunes_track.get("country")

    currency = None
    offers = attrs.get("offers")
    if isinstance(offers, list) and offers:
        first_offer = offers[0]
        if isinstance(first_offer, dict):
            currency = first_offer.get("currency")
    if currency is None and itunes_track:
        currency = itunes_track.get("currency")

    # --- disc_count: iTunes se presente, altrimenti calcolo album, altrimenti None ---
    disc_count = None
    if itunes_track:
        disc_count = _to_int(itunes_track.get("discCount"))
    if disc_count is None and album_disc_numbers:
        valid = [d for d in album_disc_numbers if d is not None]
        if valid:
            disc_count = max(valid)

    # --- amp_metadata (crediti, lyricsExcerpt, offers, artwork palette) ---
    credit_artists = attrs.get("creditArtists")
    amp_metadata: dict = {}
    if credit_artists:
        amp_metadata["credit-artists"] = credit_artists
    if lyrics_excerpt:
        amp_metadata["lyricsExcerpt"] = lyrics_excerpt
    if offers:
        amp_metadata["offers"] = offers
    if artwork:
        amp_metadata["artwork"] = artwork

    return MergedTrack(
        track_id=track_id,
        artist_id=artist_id,
        collection_id=collection_id,
        artist_name=artist_name,
        collection_name=collection_name,
        collection_censored_name=(itunes_track.get("collectionCensoredName") if itunes_track else None),
        track_name=track_name,
        track_censored_name=(itunes_track.get("trackCensoredName") if itunes_track else None),
        collection_artist_name=collection_artist_name,
        wrapper_type=(itunes_track.get("wrapperType") if itunes_track else None),
        kind=kind,
        artwork_url=artwork_url,
        track_explicitness=track_explicitness,
        collection_explicitness=None,
        content_advisory_rating=content_advisory_rating,
        disc_count=disc_count,
        disc_number=disc_number,
        track_count=track_count,
        track_number=track_number,
        track_time_millis=track_time_millis,
        country=country,
        currency=currency,
        release_date=release_date,
        primary_genre_name=primary_genre_name,
        isrc=isrc,
        upc=upc,
        composer_name=composer_name,
        preview_url=preview_url,
        has_lyrics=has_lyrics,
        amp_metadata=amp_metadata or None,
    )


def merge_album(
    collection_id: str | int,
    amp_resources: dict,
    storefront: Optional[str] = None,
    itunes_collection: Optional[dict] = None,
) -> MergedAlbum:
    """Fonde i dati AMP di un album con l'eventuale arricchimento iTunes."""
    album_resource = _amp_resource_by_id(amp_resources, "albums", collection_id)

    attrs = _amp_attributes(album_resource)

    collection_id_int = _to_int(collection_id)
    if collection_id_int is None:
        collection_id_int = (
            _to_int(attrs.get("collectionId"))
            or _to_int(album_resource.get("id") if album_resource else None)
        )

    artist_id = None
    artist_rel = _amp_relationships(album_resource).get("artists")
    if isinstance(artist_rel, dict):
        artist_data = artist_rel.get("data") or []
        if artist_data:
            artist_id = _to_int(artist_data[0].get("id"))
    # Various Artists -> artist_id rimane None

    # AMP vince su campi principali
    collection_name = attrs.get("name") or (itunes_collection.get("collectionName") if itunes_collection else None)
    artist_name = attrs.get("artistName") or (itunes_collection.get("artistName") if itunes_collection else None)
    content_rating = attrs.get("contentRating")
    content_advisory_rating = content_rating or (itunes_collection.get("contentAdvisoryRating") if itunes_collection else None)
    track_count = _to_int(attrs.get("trackCount"))
    if track_count is None and itunes_collection:
        track_count = _to_int(itunes_collection.get("trackCount"))
    release_date = _parse_iso_date(attrs.get("releaseDate"))
    if release_date is None and itunes_collection:
        release_date = _parse_iso_date(itunes_collection.get("releaseDate"))

    genre_names = attrs.get("genreNames")
    primary_genre_name = _first_or_none(genre_names) if isinstance(genre_names, list) else None
    if primary_genre_name is None and itunes_collection:
        primary_genre_name = itunes_collection.get("primaryGenreName")

    copyright = attrs.get("copyright")
    # Flag album AMP: isCompilation e isSingle (valorizzati solo se presenti su AMP).
    raw_is_comp = attrs.get("isCompilation")
    is_compilation = bool(raw_is_comp) if raw_is_comp is not None else None
    raw_is_single = attrs.get("isSingle")
    is_single = bool(raw_is_single) if raw_is_single is not None else None

    # AMP vince su record_label e upc
    record_label = attrs.get("recordLabel") or (itunes_collection.get("recordLabel") if itunes_collection else None)
    upc = attrs.get("upc") or (itunes_collection.get("upc") if itunes_collection else None)

    # iTunes integra solo se assente su AMP
    country = _storefront_to_country(storefront)
    if country is None and itunes_collection:
        country = itunes_collection.get("country")

    currency = None
    offers = attrs.get("offers")
    if isinstance(offers, list) and offers:
        first_offer = offers[0]
        if isinstance(first_offer, dict):
            currency = first_offer.get("currency")
    if currency is None and itunes_collection:
        currency = itunes_collection.get("currency")

    wrapper_type = itunes_collection.get("wrapperType") if itunes_collection else None
    collection_type = itunes_collection.get("collectionType") if itunes_collection else None
    collection_censored_name = itunes_collection.get("collectionCensoredName") if itunes_collection else None
    amg_artist_id = _to_int(itunes_collection.get("amgArtistId")) if itunes_collection else None

    amp_metadata: dict = {}
    if attrs.get("editorialNotes"):
        amp_metadata["editorialNotes"] = attrs.get("editorialNotes")
    if attrs.get("audioTraits"):
        amp_metadata["audioTraits"] = attrs.get("audioTraits")
    if offers:
        amp_metadata["offers"] = offers
    if attrs.get("isCompilation") is not None:
        amp_metadata["isCompilation"] = attrs.get("isCompilation")
    if attrs.get("isSingle") is not None:
        amp_metadata["isSingle"] = attrs.get("isSingle")
    if attrs.get("copyright"):
        amp_metadata["copyright"] = attrs.get("copyright")

    return MergedAlbum(
        collection_id=collection_id_int,
        artist_id=artist_id,
        amg_artist_id=amg_artist_id,
        artist_name=artist_name,
        collection_name=collection_name,
        collection_censored_name=collection_censored_name,
        collection_explicitness=None,
        content_advisory_rating=content_advisory_rating,
        track_count=track_count,
        country=country,
        currency=currency,
        release_date=release_date,
        primary_genre_name=primary_genre_name,
        copyright=copyright,
        is_compilation=is_compilation,
        is_single=is_single,
        wrapper_type=wrapper_type,
        collection_type=collection_type,
        record_label=record_label,
        upc=upc,
        amp_metadata=amp_metadata or None,
    )


def merge_artist(
    artist_id: str | int,
    amp_resources: dict,
    itunes_artist: Optional[dict] = None,
) -> MergedArtist:
    """Fonde i dati AMP di un artista con l'eventuale arricchimento iTunes."""
    artist_resource = _amp_resource_by_id(amp_resources, "artists", artist_id)

    attrs = _amp_attributes(artist_resource)

    artist_id_int = _to_int(artist_id)
    if artist_id_int is None:
        artist_id_int = (
            _to_int(attrs.get("artistId"))
            or _to_int(artist_resource.get("id") if artist_resource else None)
        )

    artist_name = attrs.get("name") or (itunes_artist.get("artistName") if itunes_artist else None)
    artist_type = attrs.get("type") or (itunes_artist.get("wrapperType") if itunes_artist else None)
    artist_link_url = attrs.get("url") or (itunes_artist.get("artistLinkUrl") if itunes_artist else None)

    genre_names = attrs.get("genreNames")
    primary_genre_name = _first_or_none(genre_names) if isinstance(genre_names, list) else None
    if primary_genre_name is None and itunes_artist:
        primary_genre_name = itunes_artist.get("primaryGenreName")

    amg_artist_id = _to_int(itunes_artist.get("amgArtistId")) if itunes_artist else None
    primary_genre_id = _to_int(itunes_artist.get("primaryGenreId")) if itunes_artist else None

    amp_metadata: dict = {}
    if attrs.get("artwork"):
        amp_metadata["artwork"] = attrs.get("artwork")
    if attrs.get("genreNames"):
        amp_metadata["genreNames"] = attrs.get("genreNames")

    return MergedArtist(
        artist_id=artist_id_int,
        artist_name=artist_name,
        artist_type=artist_type,
        artist_link_url=artist_link_url,
        amg_artist_id=amg_artist_id,
        primary_genre_name=primary_genre_name,
        primary_genre_id=primary_genre_id,
        amp_metadata=amp_metadata or None,
    )