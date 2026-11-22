"""Parser dell'output stdout dei processi figli (recorder, scraper).

I job a processo non espongono eventi per-traccia: il parser estrae solo
progresso aggregato e messaggi di log dalle righe stdout. Regex verificate
contro l'output reale di ``scraper.py`` e del recorder.
"""

from __future__ import annotations

import re
from typing import Callable

# Recorder: "[Recorder] === Traccia N/M: Titolo"
RECORDER_TRACK = re.compile(r"\[Recorder\] === Traccia (\d+)/(\d+):")
# Recorder: "[Recorder] In registrazione (...): Titolo"
RECORDER_REC = re.compile(r"\[Recorder\] In registrazione \([^)]*\): (.+)")
# Scraper: "Album [N/M]: nome (id=...)"
SCRAPER_ALBUM = re.compile(r"Album \[(\d+)/(\d+)\]")
# Scraper: "   [N/M] AMP: Titolo (id)"
SCRAPER_SONG = re.compile(r"^\s*\[(\d+)/(\d+)\] AMP: (.+)$")


def parse_recorder(
    line: str,
    job,
    rep: "ReporterProtocol",
) -> None:
    if m := RECORDER_TRACK.search(line):
        done = int(m.group(1)) - 1
        total = int(m.group(2))
        rep.progress(done, total)
    elif m := RECORDER_REC.search(line):
        rep.message(f"Registrazione: {m.group(1)}", "info")


def parse_scraper(
    line: str,
    job,
    rep: "ReporterProtocol",
) -> None:
    if m := SCRAPER_SONG.search(line):
        rep.message(f"AMP {m.group(1)}/{m.group(2)}: {m.group(3)}", "info")
    elif m := SCRAPER_ALBUM.search(line):
        done = int(m.group(1)) - 1
        total = int(m.group(2))
        rep.progress(done, total)


class ReporterProtocol:  # pragma: no cover - solo typing
    def progress(self, done: int, total: int) -> None: ...
    def message(self, text: str, level: str = "info") -> None: ...
