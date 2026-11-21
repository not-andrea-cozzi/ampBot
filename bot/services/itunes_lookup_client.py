"""Client batch per iTunes Lookup API (arricchimento opzionale, best-effort).

Regole rispettate:
  - Mai una chiamata per singola traccia: una sola chiamata batch per album
    o per lista di ID.
  - Caching in memoria per album (key: collection_id) per evitare doppie chiamate.
  - Timeout breve su ogni chiamata.
  - Gestione errori non bloccante: su errore HTTP, rate limit (403/429) o
    payload vuoto restituisce None e il chiamante continua con i soli dati AMP.
"""

from __future__ import annotations

from typing import Optional

import httpx

ITUNES_LOOKUP_BASE = "https://itunes.apple.com/lookup"


class ITunesLookupClient:
    """Client httpx riusato per tutte le chiamate iTunes Lookup del run."""

    def __init__(
        self,
        timeout: float = 15.0,
        cache_albums: bool = True,
    ) -> None:
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(timeout),
            headers={
                "Accept": "application/json",
                "Accept-Language": "en-US,en;q=0.9",
                "Origin": "https://music.apple.com",
                "Referer": "https://music.apple.com/",
            },
        )
        self._cache_albums = cache_albums
        self._album_cache: dict[str, Optional[dict]] = {}

    async def lookup_batch(
        self,
        ids: list[str],
        country: str,
        entity: str = "song",
    ) -> Optional[dict]:
        """Una sola chiamata iTunes Lookup per una lista di ID.

        Restituisce il JSON parsato o None in caso di errore/rate-limit/
        payload vuoto (best-effort: non solleva eccezioni).
        """
        if not ids:
            return None

        # Se è una singola collection (album), usa la cache
        if self._cache_albums and len(ids) == 1:
            cid = ids[0]
            if cid in self._album_cache:
                return self._album_cache[cid]

        id_param = ",".join(ids)
        params = {"id": id_param, "country": country, "entity": entity}

        try:
            response = await self._client.get(ITUNES_LOOKUP_BASE, params=params)
            if response.status_code != 200:
                return None
            data = response.json()
            results = data.get("results") or []
            if not results:
                return None
            if self._cache_albums and len(ids) == 1:
                self._album_cache[ids[0]] = data
            return data
        except Exception:
            return None

    async def lookup_album(
        self,
        collection_id: str | int,
        country: str,
    ) -> Optional[dict]:
        """Lookup batch per un singolo album (collection_id). Usa la cache."""
        return await self.lookup_batch([str(collection_id)], country, entity="song")

    async def aclose(self) -> None:
        """Chiude il client HTTP."""
        await self._client.aclose()
