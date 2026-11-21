"""Provider iTunes: orchestrazione, HTTP, scoring candidati e persistenza."""

from bot.providers.itunes.http_client import ITunesHttpClient
from bot.providers.itunes.provider import ITunesProvider

__all__ = ["ITunesProvider", "ITunesHttpClient"]
