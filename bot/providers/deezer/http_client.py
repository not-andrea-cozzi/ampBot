from __future__ import annotations

import asyncio
import logging
from typing import Optional

import httpx

from bot.core.http_client import BaseHttpClient


class DeezerHttpClient(BaseHttpClient):
    """
    Incapsula tutto l'accesso HTTP a Deezer: throttle, retry, cache album.

    Throttle/retry/lifecycle arrivano da `BaseHttpClient`; qui restano solo
    gli endpoint e la cache in-memory di album/track.
    Nessuna logica di matching/scoring.
    """

    SEARCH_URL = "https://api.deezer.com/search"
    SEARCH_ALBUM_URL = "https://api.deezer.com/search/album"
    SEARCH_ISRC: str = "https://api.deezer.com/2.0/track/isrc:{isrc}"

    _MIN_INTERVAL = 0.25

    def __init__(
        self,
        client: Optional[httpx.AsyncClient] = None,
        timeout: float = 10.0,
        logger: Optional[logging.Logger] = None,
        retries: int = 3,
    ) -> None:
        super().__init__(
            min_request_interval=self._MIN_INTERVAL,
            timeout=timeout,
            logger=logger,
            client=client,
            retries=retries,
        )
        # Alias storico usato internamente da questa classe.
        self.log = self.logger
        self._album_data_cache: dict[int, dict] = {}
        self._album_data_cache_lock = asyncio.Lock()

    # ------------------------------------------------------------------
    # GET con payload {"data": [...]} (formato lista Deezer)
    # ------------------------------------------------------------------
    async def get_list(self, url: str, params: dict, *, _retry: bool = True) -> list:
        async def _fetch() -> httpx.Response:
            return await self.client.get(url, params=params)

        return await self._retry_request(
            _fetch,
            max_retries=2 if _retry else 1,
            extract=lambda payload: payload.get("data", []) if isinstance(payload, dict) else [],
            default=[],
        )

    # ------------------------------------------------------------------
    # GET che ritorna l'intero JSON (per /album/{id} e /track/{id})
    # ------------------------------------------------------------------
    async def get_object(self, url: str) -> dict:
        async def _fetch() -> httpx.Response:
            return await self.client.get(url)

        return await self._retry_request(
            _fetch,
            max_retries=2,
            extract=lambda payload: payload if isinstance(payload, dict) else {},
            default={},
        )

    # ------------------------------------------------------------------
    # Album data (cached in-memory) — include 'upc' nella risposta grezza Deezer
    # ------------------------------------------------------------------
    async def get_album_data(self, album_id: int) -> dict:
        if not album_id:
            return {}

        async with self._album_data_cache_lock:
            if album_id in self._album_data_cache:
                return self._album_data_cache[album_id]

        album_data = await self.get_object(f"https://api.deezer.com/album/{album_id}")
        if not album_data:
            return {}

        async with self._album_data_cache_lock:
            self._album_data_cache[album_id] = album_data

        return album_data

    async def get_track_data(self, track_id: int) -> dict:
        return await self.get_object(f"https://api.deezer.com/track/{track_id}")

    # ------------------------------------------------------------------
    # Search helpers
    # ------------------------------------------------------------------
    @staticmethod
    def build_query(quoted: bool, **fields: str) -> str:
        from bot.providers.deezer.text_utils import clean_query_term
        if quoted:
            parts = []
            for field, value in fields.items():
                if value:
                    clean = clean_query_term(value)
                    if clean:
                        parts.append(f'{field}:"{clean}"')
            return " ".join(parts)
        return " ".join(clean_query_term(v) for v in fields.values() if v)

    async def search_with_fallback(self, limit: int, **fields: str) -> list:
        query = self.build_query(True, **fields)
        data = await self.get_list(self.SEARCH_URL, {"q": query, "limit": limit}) if query else []
        if not data:
            free_query = self.build_query(False, **fields)
            if free_query and free_query != query:
                data = await self.get_list(self.SEARCH_URL, {"q": free_query, "limit": limit})
        return data

    async def get_isrc(self, isrc: str) -> dict:
        url = self.SEARCH_ISRC.format(isrc=isrc)
        return await self.get_object(url)
