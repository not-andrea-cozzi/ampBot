from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Awaitable, Callable, Optional, Tuple

import httpx

# Funzione che estrae il payload utile dal JSON di risposta.
# Esempi: iTunes -> data["results"], Deezer -> data["data"], MusicBrainz -> data intero.
Extractor = Callable[[Any], Any]


class BaseHttpClient:
    """
    Classe base per tutti i client HTTP async del progetto.

    Fornisce:
    - rate-limiting tra richieste consecutive (`min_request_interval`) protetto da lock,
      così due richieste concorrenti non possono "sfondare" il limite;
    - retry esponenziale su errori di rete e su codici HTTP temporanei (default 429/403);
    - lifecycle del client httpx (context manager async) con supporto a client iniettato:
      se il client arriva dall'esterno NON viene chiuso da `close()`, perché è condiviso
      tra più componenti dello stesso run;
    - hook `extract` per adattare la forma del payload senza duplicare la logica di retry.

    Non contiene logica di dominio (query, scoring, mapping): solo trasporto HTTP.
    """

    def __init__(
        self,
        min_request_interval: float = 1.0,
        timeout: float = 10.0,
        logger: Optional[logging.Logger] = None,
        client: Optional[httpx.AsyncClient] = None,
        headers: Optional[dict] = None,
        retry_status_codes: Tuple[int, ...] = (429, 403),
        retries: int = 3,
    ) -> None:
        self._min_request_interval = min_request_interval
        self._last_request_time = 0.0
        # Lock legato al loop: creato in __init__ ma usato solo dentro un loop attivo.
        self._request_lock = asyncio.Lock()
        self._client: Optional[httpx.AsyncClient] = client
        self._owns_client = client is None
        self._headers = dict(headers or {})
        self._retry_status_codes = tuple(retry_status_codes)
        self.retries = max(1, retries)
        self.timeout = timeout
        self.logger = logger or logging.getLogger(__name__)

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    @property
    def client(self) -> httpx.AsyncClient:
        """Client httpx, creato lazy se non è stato iniettato."""
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=self.timeout, headers=self._headers)
        return self._client

    def set_client(self, client: httpx.AsyncClient) -> None:
        """Inietta un client condiviso: da questo momento non ne siamo più proprietari."""
        self._client = client
        self._owns_client = False

    async def close(self) -> None:
        """Chiude il client solo se è stato creato da questa istanza."""
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    async def __aenter__(self) -> "BaseHttpClient":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.close()

    # ------------------------------------------------------------------
    # Throttle & retry
    # ------------------------------------------------------------------

    async def _throttle(self) -> None:
        """Attende il tempo minimo tra due richieste consecutive (serializzato dal lock)."""
        if self._min_request_interval <= 0:
            return
        async with self._request_lock:
            elapsed = time.monotonic() - self._last_request_time
            if elapsed < self._min_request_interval:
                await asyncio.sleep(self._min_request_interval - elapsed)
            self._last_request_time = time.monotonic()

    async def _retry_request(
        self,
        fetch_func: Callable[[], Awaitable[Any]],
        *,
        max_retries: Optional[int] = None,
        retry_status_codes: Optional[Tuple[int, ...]] = None,
        extract: Optional[Extractor] = None,
        default: Any = None,
    ) -> Any:
        """
        Esegue `fetch_func` con throttle e retry esponenziale.

        - `max_retries`: numero di tentativi; se omesso usa `self.retries`
          (impostato da `NETWORK_RETRIES`).
        - `retry_status_codes`: codici HTTP su cui ripetere (default: quelli dell'istanza).
        - `extract`: trasforma il JSON di risposta nel valore restituito. Se è None
          viene restituita la `httpx.Response` originale (utile per chiamate non JSON).
        - `default`: valore restituito quando la richiesta fallisce definitivamente.
        """
        attempts = self.retries if max_retries is None else max(1, max_retries)
        status_codes = (
            retry_status_codes if retry_status_codes is not None else self._retry_status_codes
        )

        for attempt in range(attempts):
            await self._throttle()
            try:
                response = await fetch_func()

                # Risposta non-HTTP (es. funzione già "estrattrice"): la si restituisce così com'è.
                if not hasattr(response, "status_code"):
                    return extract(response) if extract is not None else response

                if response.status_code in status_codes:
                    wait = 2 ** attempt + 1
                    self.logger.warning(
                        f"Rate limit ({response.status_code}), attendo {wait}s "
                        f"(tentativo {attempt + 1}/{attempts})"
                    )
                    await asyncio.sleep(wait)
                    continue

                if response.status_code != 200:
                    self.logger.debug(f"HTTP {response.status_code}")
                    return default

                if extract is None:
                    return response

                try:
                    return extract(response.json())
                except ValueError:
                    self.logger.debug("JSON non valido")
                    return default

            except (httpx.RequestError, httpx.HTTPStatusError) as exc:
                self.logger.debug(f"Tentativo {attempt + 1} fallito: {exc}")
                if attempt < attempts - 1:
                    await asyncio.sleep(1)

        return default
