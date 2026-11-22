from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable, Optional


class Stage(str, Enum):
    DOWNLOAD = "download"
    RESOLVE = "resolve"
    WRITE = "write"


@dataclass(frozen=True)
class SongEvent:
    song_id: str
    video_id: str
    stage: Stage
    status: str            # "start" | "done" | "error"
    title: str = ""
    error: Optional[str] = None


EventSink = Callable[[SongEvent], None]
