"""Resolver specializzati usati dalla pipeline."""

from bot.pipeline.resolvers.musicbrainz import MusicBrainzResolver
from bot.pipeline.resolvers.year import YearResolver

__all__ = ["MusicBrainzResolver", "YearResolver"]
