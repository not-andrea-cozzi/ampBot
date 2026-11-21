from __future__ import annotations

import asyncio
import io
import logging
from collections import OrderedDict
from typing import Optional

import httpx

try:
    from PIL import Image
    _PILLOW_OK = True
except ImportError:
    _PILLOW_OK = False

_UA = "ScariMusicBot/5.0 (your-email@example.com)"

# Lato massimo dell'immagine di copertina scritta nei tag.
_TARGET_SIZE = 1500


class CoverManager:
    """
    Download + cache LRU delle copertine, interamente async.

    - Il client httpx è async e può essere iniettato (condiviso con il resto del run).
      Se creato internamente viene chiuso da `close()`.
    - La cache è protetta da `asyncio.Lock`: tutte le operazioni girano nello
      stesso event loop, quindi niente lock di threading.
    - Il ridimensionamento Pillow è CPU-bound: viene eseguito in un thread
      dedicato con `asyncio.to_thread` per non bloccare il loop.
    """

    def __init__(
        self,
        maxsize: int = 200,
        timeout: float = 15.0,
        client: Optional[httpx.AsyncClient] = None,
        logger: Optional[logging.Logger] = None,
    ) -> None:
        self.maxsize = maxsize
        self._cache: OrderedDict[str, bytes] = OrderedDict()
        self._lock = asyncio.Lock()
        self._client = client
        self._owns_client = client is None
        self._timeout = timeout
        self._logger = logger or logging.getLogger(__name__)

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                headers={"User-Agent": _UA},
                timeout=self._timeout,
                follow_redirects=True,
            )
        return self._client

    async def close(self) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    # ------------------------------------------------------------------
    # Cache
    # ------------------------------------------------------------------

    async def _get(self, url: str) -> Optional[bytes]:
        async with self._lock:
            if url in self._cache:
                self._cache.move_to_end(url)
                return self._cache[url]
        return None

    async def _set(self, url: str, data: bytes) -> None:
        async with self._lock:
            if url in self._cache:
                self._cache.move_to_end(url)
            else:
                if len(self._cache) >= self.maxsize:
                    self._cache.popitem(last=False)
                self._cache[url] = data

    # ------------------------------------------------------------------
    # Fetch
    # ------------------------------------------------------------------

    async def fetch(self, url: str) -> Optional[bytes]:
        if not url:
            return None
        cached = await self._get(url)
        if cached is not None:
            return cached
        try:
            r = await self.client.get(url)
            data = (
                r.content
                if r.status_code == 200 and "image" in r.headers.get("content-type", "")
                else None
            )
        except Exception as exc:
            self._logger.debug(f"[CoverManager] fetch fallita per {url}: {exc}")
            data = None
        if data:
            await self._set(url, data)
        return data

    @staticmethod
    def _resize_sync(data: bytes, size: int = _TARGET_SIZE) -> bytes:
        if not _PILLOW_OK or not data:
            return data
        try:
            img = Image.open(io.BytesIO(data)).convert("RGB")

            # thumbnail ridimensiona l'immagine in modo che il lato più lungo
            # sia al massimo 'size', mantenendo intatte le proporzioni originali.
            # Non effettua alcun ritaglio forzato.
            img.thumbnail((size, size), Image.Resampling.LANCZOS)

            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=90)
            return buf.getvalue()
        except Exception:
            return data

    async def resize(self, data: bytes, size: int = _TARGET_SIZE) -> bytes:
        """Ridimensiona fuori dal thread del loop (Pillow è CPU-bound)."""
        return await asyncio.to_thread(self._resize_sync, data, size)

    async def fetch_and_resize(self, url: str) -> Optional[bytes]:
        data = await self.fetch(url)
        return await self.resize(data) if data else None

    async def fetch_cascade(
        self,
        mbid: str = "",
        rgid: str = "",
        ytdlp_url: str = "",
        meta_cover_url: str = "",
    ) -> Optional[bytes]:
        """
        Priorità:
          1. meta_cover_url  (iTunes/Deezer — escluso thumbnail YouTube)
          2. Cover Art Archive release-group
          3. Cover Art Archive release
          4. ytdlp_url (thumbnail YouTube, last resort)
        """
        candidates = filter(None, [
            meta_cover_url if meta_cover_url and not meta_cover_url.startswith("https://i.ytimg.com") else None,
            rgid and f"https://coverartarchive.org/release-group/{rgid}/front",
            mbid and f"https://coverartarchive.org/release/{mbid}/front",
            ytdlp_url,
        ])
        for url in candidates:
            result = await self.fetch_and_resize(url)
            if result:
                return result
        return None
