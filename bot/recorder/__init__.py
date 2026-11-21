"""Registrazione audio da Spotify Desktop (MPRIS + PulseAudio).

Modulo **solo Linux**: richiede `playerctl`, `pactl` e `ffmpeg` sul PATH e
Spotify Desktop in esecuzione. I file registrati non vengono taggati qui: la
modalità CLI `--record-spotify`/`--record-file` li passa alla pipeline
metadati esistente (`bot.pipeline`) per tag e rinomina.
"""

from bot.recorder.spotify import RecorderError, SpotifyRecorder
from bot.recorder.utils import (
    check_dependencies,
    clean_mpris_artist,
    clean_mpris_value,
    extract_track_id,
    monitor_to_sink,
    read_track_ids,
    resolve_monitor_sink,
    run_cmd,
)

__all__ = [
    "RecorderError",
    "SpotifyRecorder",
    "check_dependencies",
    "clean_mpris_artist",
    "clean_mpris_value",
    "extract_track_id",
    "monitor_to_sink",
    "read_track_ids",
    "resolve_monitor_sink",
    "run_cmd",
]
