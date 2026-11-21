"""Provider Deezer: orchestrazione, HTTP e utility testuali."""

from bot.providers.deezer.http_client import DeezerHttpClient
from bot.providers.deezer.provider import DeezerProvider

__all__ = ["DeezerProvider", "DeezerHttpClient"]
