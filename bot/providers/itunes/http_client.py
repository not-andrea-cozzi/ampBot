from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from bot.core.http_client import BaseHttpClient
from bot.database.models.itunes import AppleMusicTrack
from bot.database.services.track import TrackService


@dataclass(frozen=True)
class ItunesProviderUrls:
    BASE: str = "https://itunes.apple.com"
    SEARCH: str = BASE + "/search"
    LOOKUP: str = BASE + "/lookup"


class ITunesHttpClient(BaseHttpClient):
    """
    Incapsula tutto l'accesso HTTP a iTunes Search/Lookup API:
    throttle, retry con backoff, fallback paese, query primitives.
    Nessuna logica di scoring/matching qui.
    """

    ITUNES_LIMIT: int = 500
    _FALLBACK_COUNTRIES: List[str] = ["US", "IT", "ES"]

    def __init__(
        self,
        session: Optional[httpx.AsyncClient] = None,
        logger: Optional[logging.Logger] = None,
        min_request_interval: float = 1.0,
        country: str = "US",
        db_session: Optional[AsyncSession] = None,
        retries: int = 3,
    ) -> None:
        super().__init__(
            min_request_interval=min_request_interval,
            timeout=10.0,
            logger=logger,
            retries=retries,
            retry_status_codes=(429, 403, 503),
        )
        # session iniettata dall'esterno: il client non è di nostra proprietà
        if session is not None:
            self._client = session
            self._owns_client = False
        self.country = country.upper()
        self.db_session: Optional[AsyncSession] = db_session

    # ------------------------------------------------------------------
    # Lifecycle (client, close, __aenter__, __aexit__ ereditati da BaseHttpClient)
    # ------------------------------------------------------------------

    def set_country(self, country: str) -> None:
        if country:
            self.country = country.upper()

    # ------------------------------------------------------------------
    # Throttle & retry (_throttle e _retry_request ereditati da BaseHttpClient)
    # ------------------------------------------------------------------

    async def _get_with_retry(self, url: str, params: Dict, max_retries: int = 3) -> List[Dict]:
        async def _fetch() -> httpx.Response:
            return await self.client.get(url, params=params)

        # iTunes incapsula i risultati in {"results": [...]}: l'extractor
        # evita di duplicare qui la gestione di status/retry (in BaseHttpClient).
        return await self._retry_request(
            _fetch,
            max_retries=max_retries,
            extract=lambda payload: payload.get("results", []) if isinstance(payload, dict) else [],
            default=[],
        )

    async def get(self, url: str, params: Dict, use_fallback_countries: bool = True) -> List[Dict]:
        countries = [self.country]
        if use_fallback_countries:
            countries += [c for c in self._FALLBACK_COUNTRIES if c != self.country]

        for country in countries:
            results = await self._get_with_retry(url, {**params, "country": country})
            if results:
                if country != self.country:
                    self.logger.debug(f"[iTunes] Usato paese fallback: {country}")
                return results
        return []

    # ------------------------------------------------------------------
    # Query primitives
    # ------------------------------------------------------------------
    async def search_songs(self, term: str, limit: int = ITUNES_LIMIT, attribute: str = "") -> List[Dict]:
        params = {
            "term": term, "media": "music", "entity": "song",
            "limit": limit, "version": 2, "explicit": "Yes",
        }
        if attribute:
            params["attribute"] = attribute
        return await self.get(ItunesProviderUrls.SEARCH, params)

    async def search_albums(self, term: str, limit: int = 10) -> List[Dict]:
        return await self.get(ItunesProviderUrls.SEARCH, {
            "term": term, "media": "music", "entity": "album",
            "attribute": "albumTerm", "limit": limit, "version": 2,
        })

    async def lookup_artist_songs(self, artist_id: int, limit: int = ITUNES_LIMIT, sort: str = "recent") -> List[Dict]:
        params: Dict[str, Any] = {"id": artist_id, "entity": "song", "limit": limit}
        if sort:
            params["sort"] = sort
        return await self.get(ItunesProviderUrls.LOOKUP, params)

    async def lookup_album_songs(self, collection_id: int) -> List[Dict]:
        """DB-first: se le tracce sono già in cache locale, evita la chiamata a iTunes."""
        self.logger.debug(f"[iTunes] Lookup tracce per collectionId={collection_id}")

        if self.db_session:
            db_tracks = await TrackService.get_by_album(self.db_session, collection_id)
            if db_tracks:
                self.logger.debug(f"[iTunes] Cache DB hit collectionId={collection_id} ({len(db_tracks)} tracce)")
                return [self._track_model_to_dict(t) for t in db_tracks]

        return await self.get(ItunesProviderUrls.LOOKUP, {"id": collection_id, "entity": "song"})

    async def lookup_album_by_id(self, collection_id: int) -> Optional[Dict]:
        """
        Lookup diretta sull'item "collection" (entity=album) dato un
        collectionId già noto. A differenza di lookup_album_songs (che
        restituisce le tracce, entity=song), questo endpoint restituisce
        l'oggetto album/collection completo — è l'UNICA fonte affidabile
        per campi come "copyright" e "currency", che iTunes non espone mai
        sugli item "track" (vedi ITunesPersistence.album_record_from_track).

        Non usa la cache DB locale (a differenza di lookup_album_songs):
        lo scopo qui è arricchire/aggiornare il record album persistito,
        non risparmiare una chiamata quando i dati potrebbero essere
        incompleti (es. Copyright ancora NULL da una persistenza precedente
        fatta solo con album_record_from_track).
        """
        if not collection_id:
            return None
        results = await self.get(ItunesProviderUrls.LOOKUP, {"id": collection_id, "entity": "album"})
        for item in results:
            if item.get("wrapperType") == "collection" and item.get("collectionId") == collection_id:
                return item
        return results[0] if results else None

    @staticmethod
    def _track_model_to_dict(t: AppleMusicTrack) -> Dict:
        return {
            "wrapperType": "track", "kind": "song",
            "trackId": t.track_id, "artistId": t.artist_id, "collectionId": t.collection_id,
            "artistName": t.artist_name, "collectionName": t.collection_name, "trackName": t.track_name,
            "collectionArtistName": t.collection_artist_name, "artworkUrl100": t.artwork_url,
            "trackExplicitness": t.track_explicitness, "discCount": t.disc_count,
            "discNumber": t.disc_number, "trackCount": t.track_count, "trackNumber": t.track_number,
            "trackTimeMillis": t.track_time_millis, "primaryGenreName": t.primary_genre_name,
            "isrc": t.isrc,
        }

    async def lookup_artist_id(self, artist_name: str) -> Optional[int]:
        from bot.matching.text_cleaner import TextCleaner

        results = await self.get(ItunesProviderUrls.SEARCH, {
            "term": artist_name, "media": "music", "entity": "musicArtist",
            "attribute": "artistTerm", "limit": 5, "version": 2,
        })
        norm_target = TextCleaner.normalize(artist_name)
        for item in results:
            if item.get("wrapperType") == "artist" and TextCleaner.normalize(item.get("artistName", "")) == norm_target:
                return item.get("artistId")
        return next((item.get("artistId") for item in results if item.get("artistId")), None)
