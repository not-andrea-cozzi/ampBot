"""Test di connettivita' per il pannello Impostazioni.

- ``test_database``: apre una connessione al DATABASE_URL e verifica la
  presenza delle tabelle AMP. Il messaggio d'errore non contiene mai la
  password (usa ``make_url(...).render_as_string(hide_password=True)``).
- ``test_spotify``: verifica che Client ID / Secret producano un access token
  valido (Spotify Client Credentials).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.engine import make_url

from bot.database.session import create_engine


@dataclass(frozen=True)
class TestResult:
    ok: bool
    message: str


async def test_database(url: str, timeout: float = 6.0) -> TestResult:
    if not url or not url.strip():
        return TestResult(False, "DATABASE_URL vuoto")
    safe = make_url(url).render_as_string(hide_password=True)
    engine = create_engine(url, pool_size=1, max_overflow=0)
    try:

        async def _probe():
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
                missing: list[str] = []
                for t in ("apple_music_tracks", "apple_music_albums", "apple_music_artists"):
                    r = await conn.execute(text("SELECT to_regclass(:n)"), {"n": t})
                    if r.scalar() is None:
                        missing.append(t)
                return missing

        missing = await asyncio.wait_for(_probe(), timeout)
        if missing:
            return TestResult(False, f"Connesso a {safe}, tabelle mancanti: {', '.join(missing)}")
        return TestResult(True, f"Connesso a {safe}")
    except Exception as exc:  # noqa: BLE001
        return TestResult(False, f"{type(exc).__name__}: {exc}")
    finally:
        await engine.dispose()


def _spotify_sync(client_id: str, client_secret: str) -> None:
    from spotipy.cache_handler import MemoryCacheHandler
    from spotipy.oauth2 import SpotifyClientCredentials

    auth = SpotifyClientCredentials(
        client_id=client_id,
        client_secret=client_secret,
        cache_handler=MemoryCacheHandler(),  # evita il file .cache nella cwd
    )
    auth.get_access_token(as_dict=False)  # solleva se le credenziali sono errate


async def test_spotify(client_id: str, client_secret: str) -> TestResult:
    if not (client_id and client_secret):
        return TestResult(False, "Client ID / Secret mancanti")
    try:
        await asyncio.wait_for(
            asyncio.to_thread(_spotify_sync, client_id, client_secret), 10.0
        )
        return TestResult(True, "Credenziali Spotify valide")
    except Exception as exc:  # noqa: BLE001
        return TestResult(False, f"{type(exc).__name__}: {exc}")
