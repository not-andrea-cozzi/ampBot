"""Scraper Apple Music (AMP) con persistenza su database PostgreSQL.

Supporta sia URL di singoli album (/album/) sia URL di interi artisti (/artist/).
Estrae gli album dell'artista e le tracce tramite API AMP (con fallback Playwright
per le tracce), chiama l'API AMP (endpoint standard ed extended), arricchisce via
iTunes Lookup (batch) e Deezer (UPC via ISRC) e salva artisti, album e tracce nel
database usando i servizi ORM esistenti (ArtistService / AlbumService / TrackService).

La costruzione degli oggetti normalizzati e' delegata a:
  - bot.services.itunes_lookup_client.ITunesLookupClient  (chiamate iTunes batch)
  - bot.services.amp_itunes_merger                        (fusione AMP + iTunes)

Nessun file JSON viene scritto su disco: tutto va nel DB.
"""

import argparse
import asyncio
import os
import sys
from typing import Optional
from urllib.parse import urlencode, urlparse

import httpx
from dotenv import load_dotenv
from playwright.async_api import (
    APIRequestContext,
    Browser,
    BrowserContext,
    Page,
    Playwright,
    async_playwright,
)
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from bot.database.models import Base
from bot.database.models.itunes import (
    AppleMusicAlbum,
    AppleMusicArtist,
    AppleMusicTrack,
)
from bot.database.services.album import AlbumService
from bot.database.services.artist import ArtistService
from bot.database.services.track import TrackService
from bot.database.session import create_engine, create_session_factory
from bot.services.amp_itunes_merger import (
    MergedAlbum,
    MergedArtist,
    MergedTrack,
    merge_album,
    merge_artist,
    merge_track,
)
from bot.services.itunes_lookup_client import ITunesLookupClient

load_dotenv("bot/.env")


# ===========================================================================
# Config AMP
# ===========================================================================

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Ubuntu; Linux x86_64; rv:159.0) "
    "Gecko/20100101 Firefox/159.0"
)

DEFAULT_BEARER_TOKEN = (
    "eyJ0eXAiOiJKV1QiLCJhbGciOiJFUzI1NiIsImtpZCI6IldlYlBsYXlLaWQifQ."
    "eyJpc3MiOiJBTVBXZWJQbGF5IiwiaWF0IjoxNzkzOTAwNzA4LCJleHAiOjE3OTk5NDg3MDgs"
    "InJvb3RfaHR0cHNfb3JpZ2luIjpbImFwcGxlLmNvbSJdfQ."
    "7L-PYJHjO8PpFdhKS-OSkf_snyFvg5cq-JDERUs_N_UcUX9Vk0kf1WLatgDeEvhB_Arg1b5Tl-99G1v6hUwH0A"
)

EXTENDED_QUERY_PARAMS = {
    "l": "en-US",
    "format[resources]": "map",
    "art[url]": "f",
    "include": "albums,artists,credits,lyrics,music-videos",
    "include[artists]": "albums",
    "include[role-categories]": "credit-artists",
    "extend": "lyricsExcerpt,offers",
}

AMP_ORIGIN = "https://amp-api.music.apple.com"
AMP_API_BASE = f"{AMP_ORIGIN}/v1/catalog"

AMP_HEADERS = {
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Origin": "https://music.apple.com",
    "Referer": "https://music.apple.com/",
    "User-Agent": DEFAULT_USER_AGENT,
    "x-apple-client-version": "2646.4.0-external",
}


def extract_storefront(url: str) -> str:
    """Estrae lo storefront (es. 'us', 'it') dall'URL di Apple Music."""
    parts = [p for p in urlparse(url).path.split("/") if p]
    return parts[0] if parts else "us"


def extract_entity_id(url: str) -> str:
    """Estrae l'ID numerico finale da un URL Apple Music (album o artista)."""
    return urlparse(url).path.rstrip("/").split("/")[-1]


# ===========================================================================
# Chiamate API AMP (retry, paginazione, niente If-None-Match)
# ===========================================================================

async def _amp_get_json(
    api_request: APIRequestContext,
    url: str,
    label: str,
    retries: int = 3,
) -> Optional[dict]:
    """Esegue una GET su AMP con retry esponenziale su errori transitori."""
    for attempt in range(1, retries + 1):
        try:
            response = await api_request.get(url, timeout=30000)
            if response.status == 200:
                return await response.json()
            body_preview = (await response.text())[:300]
            print(
                f"   [{label} - Tentativo {attempt}/{retries}] "
                f"HTTP {response.status}: {body_preview}",
                file=sys.stderr,
            )
            if response.status in (400, 401, 403, 404):
                return None
        except Exception as e:
            print(
                f"   [{label} - Tentativo {attempt}/{retries}] "
                f"Errore di rete: {e}",
                file=sys.stderr,
            )
        if attempt < retries:
            await asyncio.sleep(attempt * 2)
    return None


async def fetch_artist_albums(
    api_request: APIRequestContext,
    storefront: str,
    artist_id: str,
    retries: int = 3,
) -> list[dict]:
    """Recupera tutti gli album/singoli/EP di un artista tramite API AMP."""
    albums: list[dict] = []
    seen_ids: set[str] = set()
    next_url: Optional[str] = (
        f"{AMP_API_BASE}/{storefront}/artists/{artist_id}/albums?limit=100"
    )
    page_num = 1

    while next_url:
        payload = await _amp_get_json(
            api_request,
            next_url,
            label=f"artist-albums:{artist_id}:p{page_num}",
            retries=retries,
        )
        if not payload:
            break

        for item in payload.get("data") or []:
            aid = str(item.get("id") or "")
            if not aid or aid in seen_ids:
                continue
            seen_ids.add(aid)
            attrs = item.get("attributes") or {}
            url = attrs.get("url") or f"https://music.apple.com/{storefront}/album/{aid}"
            albums.append({
                "id": aid,
                "name": attrs.get("name", "Sconosciuto"),
                "url": url,
            })

        next_path = payload.get("next")
        if next_path:
            next_url = (
                next_path
                if next_path.startswith("http")
                else f"{AMP_ORIGIN}{next_path}"
            )
            page_num += 1
        else:
            next_url = None

    return albums


async def fetch_album_tracks(
    api_request: APIRequestContext,
    storefront: str,
    album_id: str,
    retries: int = 3,
) -> list[dict]:
    """Recupera le tracce di un album direttamente da API AMP (solo tipo 'songs')."""
    songs: list[dict] = []
    seen_ids: set[str] = set()
    next_url: Optional[str] = (
        f"{AMP_API_BASE}/{storefront}/albums/{album_id}/tracks?limit=100"
    )
    page_num = 1

    while next_url:
        payload = await _amp_get_json(
            api_request,
            next_url,
            label=f"album-tracks:{album_id}:p{page_num}",
            retries=retries,
        )
        if not payload:
            break

        for item in payload.get("data") or []:
            # Salta eventuali music-videos allegati all'album
            if item.get("type") != "songs":
                continue
            sid = str(item.get("id") or "")
            if not sid or sid in seen_ids:
                continue
            seen_ids.add(sid)
            attrs = item.get("attributes") or {}
            songs.append({
                "id": sid,
                "title": (attrs.get("name") or "Sconosciuto").strip(),
                "url": attrs.get("url") or f"https://music.apple.com/{storefront}/song/{sid}",
            })

        next_path = payload.get("next")
        if next_path:
            next_url = (
                next_path
                if next_path.startswith("http")
                else f"{AMP_ORIGIN}{next_path}"
            )
            page_num += 1
        else:
            next_url = None

    return songs


async def fetch_amp_song(
    api_request: APIRequestContext,
    storefront: str,
    song_id: str,
    retries: int = 3,
) -> dict:
    """Chiama AMP per una singola canzone (standard + extended in parallelo)."""
    base_url = f"{AMP_API_BASE}/{storefront}/songs/{song_id}"
    extended_url = f"{base_url}?{urlencode(EXTENDED_QUERY_PARAMS)}"

    standard, extended = await asyncio.gather(
        _amp_get_json(api_request, base_url, f"standard:{song_id}", retries),
        _amp_get_json(api_request, extended_url, f"extended:{song_id}", retries),
    )
    return {"standard": standard, "extended": extended}


async def fetch_deezer_upc_by_isrc(
    http_client: httpx.AsyncClient,
    isrc: str,
) -> Optional[str]:
    """Cerca su Deezer per ISRC e restituisce l'UPC dell'album, se trovato."""
    try:
        response = await http_client.get(
            "https://api.deezer.com/search",
            params={"q": f"isrc:{isrc}"},
            timeout=15.0,
        )
        if response.status_code != 200:
            return None
        data = response.json()
        for item in data.get("data") or []:
            upc = item.get("upc")
            if upc:
                return str(upc)
        return None
    except Exception:
        return None


# ===========================================================================
# Estrazione link tracce via Playwright (usato solo come fallback)
# ===========================================================================

async def extract_song_links(page: Page, album_url: str) -> list[dict]:
    await page.goto(album_url, wait_until="domcontentloaded", timeout=60000)
    await page.wait_for_selector(
        'a[data-testid="click-action"][href*="/song/"]',
        timeout=30000,
    )

    song_elements = await page.query_selector_all(
        'a[data-testid="click-action"][href*="/song/"]'
    )

    songs: list[dict] = []
    seen: set[str] = set()
    for element in song_elements:
        href = await element.get_attribute("href")
        if not href:
            continue

        if href.startswith("/"):
            href = "https://music.apple.com" + href

        if href in seen:
            continue
        seen.add(href)

        title_element = await element.query_selector('div[data-testid="track-title"]')
        title = (
            await title_element.inner_text()
            if title_element
            else await element.inner_text()
        )
        song_id = urlparse(href).path.rstrip("/").split("/")[-1]
        songs.append({"id": song_id, "title": title.strip(), "url": href})

    return songs


class LazyBrowserPage:
    """Avvia Chromium solo se il fallback Playwright viene effettivamente richiesto."""

    def __init__(self, playwright: Playwright, headless: bool) -> None:
        self._playwright = playwright
        self._headless = headless
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self._page: Optional[Page] = None

    async def get_page(self) -> Page:
        if self._page is None:
            self._browser = await self._playwright.chromium.launch(
                headless=self._headless
            )
            self._context = await self._browser.new_context(
                user_agent=DEFAULT_USER_AGENT,
                extra_http_headers={"Accept-Language": "en-US,en;q=0.9"},
            )
            self._page = await self._context.new_page()
        return self._page

    async def close(self) -> None:
        if self._context is not None:
            await self._context.close()
        if self._browser is not None:
            await self._browser.close()


# ===========================================================================
# Conversione Merged* -> oggetti ORM
# ===========================================================================

def merged_artist_to_orm(m: MergedArtist) -> AppleMusicArtist:
    return AppleMusicArtist(
        artist_id=m.artist_id or 0,
        artist_name=m.artist_name,
        artist_type=m.artist_type,
        artist_link_url=m.artist_link_url,
        amg_artist_id=m.amg_artist_id,
        primary_genre_name=m.primary_genre_name,
        primary_genre_id=m.primary_genre_id,
        amp_metadata=m.amp_metadata,
    )


def merged_album_to_orm(m: MergedAlbum) -> AppleMusicAlbum:
    return AppleMusicAlbum(
        collection_id=m.collection_id or 0,
        artist_id=m.artist_id,
        amg_artist_id=m.amg_artist_id,
        artist_name=m.artist_name,
        collection_name=m.collection_name,
        collection_censored_name=m.collection_censored_name,
        collection_explicitness=m.collection_explicitness,
        content_advisory_rating=m.content_advisory_rating,
        track_count=m.track_count,
        country=m.country,
        currency=m.currency,
        release_date=m.release_date,
        primary_genre_name=m.primary_genre_name,
        copyright=m.copyright,
        wrapper_type=m.wrapper_type,
        collection_type=m.collection_type,
        record_label=m.record_label,
        upc=m.upc,
        is_compilation=m.is_compilation,
        is_single=m.is_single,
        amp_metadata=m.amp_metadata,
    )


def merged_track_to_orm(m: MergedTrack) -> AppleMusicTrack:
    return AppleMusicTrack(
        track_id=m.track_id or 0,
        artist_id=m.artist_id,
        collection_id=m.collection_id,
        artist_name=m.artist_name,
        collection_name=m.collection_name,
        collection_censored_name=m.collection_censored_name,
        track_name=m.track_name,
        track_censored_name=m.track_censored_name,
        collection_artist_name=m.collection_artist_name,
        wrapper_type=m.wrapper_type,
        kind=m.kind,
        artwork_url=m.artwork_url,
        track_explicitness=m.track_explicitness,
        collection_explicitness=m.collection_explicitness,
        content_advisory_rating=m.content_advisory_rating,
        disc_count=m.disc_count,
        disc_number=m.disc_number,
        track_count=m.track_count,
        track_number=m.track_number,
        track_time_millis=m.track_time_millis,
        country=m.country,
        currency=m.currency,
        release_date=m.release_date,
        primary_genre_name=m.primary_genre_name,
        isrc=m.isrc,
        composer_name=m.composer_name,
        preview_url=m.preview_url,
        has_lyrics=m.has_lyrics,
        amp_metadata=m.amp_metadata,
    )


# ===========================================================================
# Salvataggio DB
# ===========================================================================

async def save_artist_to_db(session: AsyncSession, artist: AppleMusicArtist) -> None:
    await ArtistService.bulk_upsert(session, [artist])


async def save_album_to_db(session: AsyncSession, album: AppleMusicAlbum) -> None:
    await AlbumService.bulk_upsert(session, [album])


async def save_track_to_db(session: AsyncSession, track: AppleMusicTrack) -> None:
    await TrackService.bulk_upsert(session, [track])


# ===========================================================================
# Elaborazione singolo album (con commit indipendente)
# ===========================================================================

async def process_album(
    album_id: str,
    album_url: str,
    storefront: str,
    country: str,
    api_request: APIRequestContext,
    lazy_browser: LazyBrowserPage,
    itunes_client: ITunesLookupClient,
    deezer_client: httpx.AsyncClient,
    session_factory,
    delay: float = 0.5,
) -> tuple[int, int, list[dict]]:
    """Elabora un singolo album e fa commit sul DB.

    Restituisce (totale_canzoni, salvate, lista_canzoni_fallite).
    """
    print(f"\n1. Estrazione tracce per album {album_id} ({album_url})")
    songs = await fetch_album_tracks(api_request, storefront, album_id)

    if not songs:
        print("   API AMP non ha restituito tracce, provo fallback Playwright...")
        try:
            page = await lazy_browser.get_page()
            songs = await extract_song_links(page, album_url)
        except Exception as e:
            print(f"   ERRORE fallback Playwright per {album_url}: {e}", file=sys.stderr)
            return 0, 0, []

    if not songs:
        print(
            f"   ATTENZIONE: Nessuna canzone trovata per album {album_id}.",
            file=sys.stderr,
        )
        return 0, 0, []

    print(f"   Trovate {len(songs)} canzoni (storefront: {storefront}).")

    # Pass 1: raccogli dati AMP per tutte le canzoni dell'album
    amp_payloads: list[dict] = []
    failed_songs: list[dict] = []

    for i, song in enumerate(songs, 1):
        song_id = song["id"]
        print(f"   [{i}/{len(songs)}] AMP: {song['title']} ({song_id})")

        amp_data = await fetch_amp_song(api_request, storefront, song_id)
        std = amp_data.get("standard")
        ext = amp_data.get("extended")

        if not std and not ext:
            print("      ATTENZIONE: Entrambe le chiamate AMP sono fallite.")
            failed_songs.append(song)
            continue

        resources: dict = {}
        for source in (std, ext):
            if not source:
                continue
            res = source.get("resources") or {}
            for k, v in res.items():
                if k not in resources:
                    resources[k] = v

        amp_payloads.append({
            "song": song,
            "song_id": song_id,
            "resources": resources,
        })

        if i < len(songs) and delay > 0:
            await asyncio.sleep(delay)

    if not amp_payloads:
        return len(songs), 0, failed_songs

    # Pass 2: iTunes Lookup batch per collection_id
    collection_ids: list[str] = []
    seen_collections: set[str] = set()
    for payload in amp_payloads:
        resources = payload["resources"]
        albums_res = resources.get("albums")
        if isinstance(albums_res, dict):
            # Supporta sia formato map ({id: obj}) sia lista in 'data'
            data_list = albums_res.get("data")
            if isinstance(data_list, list):
                for entry in data_list:
                    cid = str(entry.get("id")) if entry.get("id") else None
                    if cid and cid not in seen_collections:
                        seen_collections.add(cid)
                        collection_ids.append(cid)
            else:
                for cid in albums_res.keys():
                    cid_str = str(cid)
                    if cid_str not in seen_collections:
                        seen_collections.add(cid_str)
                        collection_ids.append(cid_str)

    itunes_by_collection: dict[str, Optional[dict]] = {}
    if collection_ids:
        print(f"2. iTunes Lookup batch per {len(collection_ids)} album...")
        itunes_data = await itunes_client.lookup_batch(collection_ids, country)
        if itunes_data:
            for res in itunes_data.get("results") or []:
                if res.get("wrapperType") == "collection":
                    cid = str(res.get("collectionId"))
                    itunes_by_collection[cid] = res

    itunes_by_track: dict[str, Optional[dict]] = {}
    track_ids = [str(p["song_id"]) for p in amp_payloads]
    if track_ids:
        print(f"2b. iTunes Lookup batch per {len(track_ids)} tracce...")
        itunes_track_data = await itunes_client.lookup_batch(
            track_ids, country, entity="song"
        )
        if itunes_track_data:
            for res in itunes_track_data.get("results") or []:
                if res.get("wrapperType") == "track":
                    tid = str(res.get("trackId"))
                    if tid:
                        itunes_by_track[tid] = res

    # Pass 3: costruisci e salva oggetti ORM (artista, album, traccia)
    print("3. Salvataggio su database...")
    saved_count = 0

    async with session_factory() as session:
        tracks_by_collection: dict[int, list[tuple[int, Optional[int]]]] = {}

        for payload in amp_payloads:
            song = payload["song"]
            song_id = payload["song_id"]
            resources = payload["resources"]

            try:
                song_resource = None
                songs_res = resources.get("songs")
                if isinstance(songs_res, dict):
                    song_resource = songs_res.get(song_id)

                # --- Artista ---
                artist_id = None
                if song_resource:
                    rels = song_resource.get("relationships") or {}
                    artists_data = (rels.get("artists") or {}).get("data") or []
                    if artists_data:
                        artist_id_raw = artists_data[0].get("id")
                        if artist_id_raw:
                            artist_id = int(artist_id_raw)
                            merged_artist = merge_artist(str(artist_id), resources)
                            orm_artist = merged_artist_to_orm(merged_artist)
                            await save_artist_to_db(session, orm_artist)

                # --- Album ---
                collection_id = None
                if song_resource:
                    rels = song_resource.get("relationships") or {}
                    albums_data = (rels.get("albums") or {}).get("data") or []
                    if albums_data:
                        cid_raw = albums_data[0].get("id")
                        if cid_raw:
                            collection_id = int(cid_raw)

                itunes_collection = (
                    itunes_by_collection.get(str(collection_id))
                    if collection_id
                    else None
                )

                merged_album = None
                if collection_id:
                    merged_album = merge_album(
                        str(collection_id),
                        resources,
                        storefront,
                        itunes_collection,
                    )
                    if artist_id:
                        merged_album.artist_id = artist_id
                    orm_album = merged_album_to_orm(merged_album)
                    await save_album_to_db(session, orm_album)

                # --- Traccia ---
                merged_track = merge_track(
                    song_id,
                    resources,
                    storefront,
                    itunes_by_track.get(str(song_id)),
                    album_disc_numbers=None,
                )
                if artist_id:
                    merged_track.artist_id = artist_id
                if collection_id:
                    merged_track.collection_id = collection_id

                if not merged_track.upc and merged_album and merged_album.upc:
                    merged_track.upc = merged_album.upc

                orm_track = merged_track_to_orm(merged_track)
                print(
                    f"   DEBUG preview_url track {song_id}: "
                    f"merged={merged_track.preview_url!r} "
                    f"orm={orm_track.preview_url!r} "
                    f"artwork={orm_track.artwork_url!r}"
                )
                await save_track_to_db(session, orm_track)
                print(
                    f"   Traccia salvata: {orm_track.track_name} "
                    f"(id={orm_track.track_id})"
                )

                # Deezer: recupero UPC per ISRC solo se ancora mancante.
                # L'UPC e' di album: lo memorizziamo su apple_music_albums
                # (collection_id) invece che su ogni riga track, analogamente
                # a is_compilation. `merged_track.upc` resta solo in memoria
                # per il log (non viene piu' persisto per traccia).
                if not merged_track.upc and merged_track.isrc:
                    deezer_upc = await fetch_deezer_upc_by_isrc(
                        deezer_client, merged_track.isrc
                    )
                    if deezer_upc:
                        merged_track.upc = deezer_upc
                        if collection_id:
                            await AlbumService.update(
                                session, collection_id, {"upc": deezer_upc}
                            )
                        print(
                            f"   UPC da Deezer (ISRC {merged_track.isrc}): {deezer_upc}"
                        )

                saved_count += 1

                if collection_id is not None and merged_track.disc_number is not None:
                    tracks_by_collection.setdefault(collection_id, []).append(
                        (orm_track.track_id, merged_track.disc_number)
                    )

            except Exception as e:
                print(f"   ERRORE salvataggio {song_id}: {e}", file=sys.stderr)
                failed_songs.append(song)
                continue

        # --- Calcolo disc_count per album (spec §5.1) ---
        for cid, tracks in tracks_by_collection.items():
            valid = [d for _, d in tracks if d is not None]
            if not valid:
                continue
            max_disc = max(valid)
            for track_id, _ in tracks:
                stmt = (
                    update(AppleMusicTrack)
                    .where(AppleMusicTrack.track_id == track_id)
                    .values(disc_count=max_disc)
                )
                await session.execute(stmt)

        await session.commit()

    return len(songs), saved_count, failed_songs


# ===========================================================================
# Pipeline principale: rileva /artist/ o /album/ e orchestra il lavoro
# ===========================================================================

async def run(
    url: str,
    bearer_token: str,
    headless: bool = True,
    delay: float = 0.5,
    album_delay: float = 1.5,
) -> None:
    storefront = extract_storefront(url)
    country = storefront.upper() if len(storefront) == 2 else storefront
    is_artist = "/artist/" in url

    engine = create_engine(
        database_url=os.getenv("DATABASE_URL"),
        pool_size=int(os.getenv("DATABASE_POOL_SIZE", "5")),
        max_overflow=int(os.getenv("DATABASE_MAX_OVERFLOW", "5")),
    )
    session_factory = create_session_factory(engine)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with async_playwright() as p:
        lazy_browser = LazyBrowserPage(p, headless=headless)

        api_request = await p.request.new_context(
            extra_http_headers={
                **AMP_HEADERS,
                "Authorization": f"Bearer {bearer_token}",
                "Cookie": "geo=IT",
            }
        )

        itunes_client = ITunesLookupClient(timeout=15.0, cache_albums=True)
        deezer_client = httpx.AsyncClient(
            headers={"Accept": "application/json"},
            timeout=httpx.Timeout(15.0),
        )

        total_songs = 0
        total_saved = 0
        all_failed: list[dict] = []
        failed_albums: list[dict] = []

        try:
            if is_artist:
                artist_id = extract_entity_id(url)
                print(
                    f"Modalita' ARTISTA: recupero discografia per artist_id={artist_id} "
                    f"(storefront: {storefront})..."
                )
                albums = await fetch_artist_albums(api_request, storefront, artist_id)
                if not albums:
                    print(
                        "ERRORE: Nessun album trovato per questo artista.",
                        file=sys.stderr,
                    )
                    return
                print(f"Trovati {len(albums)} album/singoli/EP.")
            else:
                album_id = extract_entity_id(url)
                albums = [{"id": album_id, "name": album_id, "url": url}]

            for idx, album in enumerate(albums, 1):
                if len(albums) > 1:
                    print(
                        f"\n============================================================"
                        f"\nAlbum [{idx}/{len(albums)}]: {album['name']} (id={album['id']})"
                        f"\n============================================================"
                    )

                try:
                    n_songs, n_saved, failed = await process_album(
                        album_id=album["id"],
                        album_url=album["url"],
                        storefront=storefront,
                        country=country,
                        api_request=api_request,
                        lazy_browser=lazy_browser,
                        itunes_client=itunes_client,
                        deezer_client=deezer_client,
                        session_factory=session_factory,
                        delay=delay,
                    )
                    total_songs += n_songs
                    total_saved += n_saved
                    all_failed.extend(failed)
                except Exception as e:
                    print(
                        f"ERRORE imprevisto su album {album['name']} ({album['id']}): {e}",
                        file=sys.stderr,
                    )
                    failed_albums.append(album)

                if idx < len(albums) and album_delay > 0:
                    await asyncio.sleep(album_delay)

        finally:
            await itunes_client.aclose()
            await deezer_client.aclose()
            await api_request.dispose()
            await lazy_browser.close()
            await engine.dispose()

    print("\nElaborazione completata.")
    print(f"Tracce salvate: {total_saved}/{total_songs} | Tracce fallite: {len(all_failed)}")

    if failed_albums:
        print(f"Album falliti completamente ({len(failed_albums)}):")
        for a in failed_albums:
            print(f"  - {a['name']} ({a['id']})")

    if all_failed:
        print("Canzoni fallite:")
        for s in all_failed:
            print(f"  - {s['title']} ({s['id']})")


# ===========================================================================
# CLI
# ===========================================================================

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Scraper Apple Music: estrae tracce da un album o dall'intera discografia "
            "di un artista AMP e le salva su database PostgreSQL (nessun JSON su disco)."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "url",
        help=(
            "URL della pagina album o artista Apple Music "
            "(es. https://music.apple.com/us/artist/travis-scott/549236696)"
        ),
    )
    parser.add_argument(
        "--token",
        default=None,
        help=(
            "Bearer token per amp-api.music.apple.com. Se omesso si usa "
            "AMP_BEARER_TOKEN da .env/env, poi DEFAULT_BEARER_TOKEN."
        ),
    )
    parser.add_argument(
        "--show-browser",
        action="store_true",
        help="Mostra Chromium durante la navigazione (usato solo se scatta il fallback Playwright)",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.5,
        help="Pausa in secondi tra una chiamata AMP canzone e la successiva",
    )
    parser.add_argument(
        "--album-delay",
        type=float,
        default=1.5,
        help="Pausa in secondi tra un album e il successivo in modalita' artista",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    valid_host = "music.apple.com" in args.url
    valid_path = "/album/" in args.url or "/artist/" in args.url
    if not valid_host or not valid_path:
        print(
            f"ERRORE: URL non valido: {args.url}\n"
            "Deve essere un link a un album ('/album/') o a un artista ('/artist/') di music.apple.com.",
            file=sys.stderr,
        )
        sys.exit(1)

    bearer_token = (
        args.token
        or os.getenv("AMP_BEARER_TOKEN")
        or DEFAULT_BEARER_TOKEN
    )

    asyncio.run(
        run(
            url=args.url,
            bearer_token=bearer_token,
            headless=not args.show_browser,
            delay=args.delay,
            album_delay=args.album_delay,
        )
    )


if __name__ == "__main__":
    main()