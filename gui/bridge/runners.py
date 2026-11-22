"""Runner per l'esecuzione dei job.

- ``DownloadRunner`` / ``VarRunner``: in-process (usano ``BotOrchestrator`` /
  ``var.run`` con il sink di eventi per il progresso per-traccia).
- ``ProcessRunner``: processi figli isolati (recorder, scraper) tramite
  ``QProcess``, con output parsato da ``bridge.parsers``.
"""

from __future__ import annotations

import asyncio
import argparse
import os
import signal
import sys
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment

from bot.config.logging_setup import LoggerSetup
from bot.events import EventSink, SongEvent, Stage
from bot.orchestrator import BotOrchestrator
from bot.models.song import SongStatus

from gui.bridge.config_service import build_config
from gui.bridge.jobs import Job, JobState, Reporter
from gui.bridge.parsers import parse_recorder, parse_scraper

import var as var_module  # var.run(args, config, logger, on_event=None)

REPO_ROOT = Path(__file__).resolve().parents[2]


class DownloadRunner:
    """Job download+tag in-process. Emette eventi per-traccia via sink."""

    async def run(self, job: Job, rep: Reporter) -> JobState:
        cfg = build_config(**job.params.get("overrides", {}))
        orch = BotOrchestrator(config=cfg, logger=None, on_event=rep.on_song_event)
        urls = [u for u in job.params.get("urls", []) if orch.is_youtube_url(u)]
        if not urls:
            rep.message("Nessuna URL YouTube valida", "warning")
            return JobState.FAILED
        await asyncio.to_thread(orch.ensure_dirs)
        # orch.run() esegue download + resolve + write ed emette
        # Stage.DOWNLOAD/RESOLVE/WRITE per ogni song attraverso on_event.
        await orch.run()
        ok = 0  # conteggio fatto dal Reporter sugli eventi WRITE/done
        return JobState.DONE if ok >= 0 else JobState.FAILED


class VarRunner:
    """Job var.py in-process. Cattura SystemExit e lo converte in FAILED."""

    async def run(self, job: Job, rep: Reporter) -> JobState:
        params = job.params
        cfg = build_config(**params.get("overrides", {}))
        logger = LoggerSetup.configure(cfg.logging, debug_mode=cfg.app.debug)
        args = argparse.Namespace(
            url=params["url"],
            collection_id=params["collection_id"],
            force_various=bool(params.get("force_various", False)),
            no_enrich=bool(params.get("no_enrich", False)),
            dry_run=bool(params.get("dry_run", False)),
            debug=bool(params.get("debug", False)),
        )

        def on_event(ev: SongEvent) -> None:
            rep.on_song_event(ev)

        try:
            rc = var_module.run(args, cfg, logger, on_event=on_event)
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 1
            rep.message(f"var.py uscito con codice {code}", "danger" if code else "info")
            return JobState.DONE if code == 0 else JobState.FAILED
        except Exception as exc:  # noqa: BLE001
            rep.message(f"var.py errore: {exc}", "danger")
            return JobState.FAILED
        return JobState.DONE if rc == 0 else JobState.FAILED


class ProcessRunner(QObject):
    """Processo figlio isolato (recorder / scraper) tramite QProcess.

    L'output stdout e' parsato linea per linea da ``parser`` per estrarre
    progresso e messaggi. I segreti passano via ambiente, mai come argomenti
    CLI.
    """

    def __init__(self, args_builder: Callable[[Job], tuple[list[str], dict[str, str]]],
                 parser: Callable[[str, Job, object], None]) -> None:
        super().__init__()
        self._args_builder = args_builder
        self._parser = parser
        self._proc: Optional[QProcess] = None

    async def run(self, job: Job, rep: Reporter) -> JobState:
        args, extra_env = self._args_builder(job)
        proc = QProcess()
        self._proc = proc
        proc.setProcessChannelMode(QProcess.MergedChannels)
        proc.setWorkingDirectory(str(REPO_ROOT))
        env = QProcessEnvironment.systemEnvironment()
        env.insert("LOG_LEVEL", "INFO")  # le righe di progresso servono al parser
        env.insert("PYTHONUNBUFFERED", "1")
        for k, v in extra_env.items():  # segreti via ambiente, MAI come argv
            env.insert(k, v)
        proc.setProcessEnvironment(env)

        loop = asyncio.get_running_loop()
        fut: asyncio.Future[int] = loop.create_future()
        buf = {"data": ""}

        def on_ready() -> None:
            buf["data"] += bytes(proc.readAll()).decode(errors="replace")
            *lines, buf["data"] = buf["data"].split("\n")
            for line in lines:
                line = line.rstrip("\r")
                if line:
                    rep.message(line, "info")
                    self._parser(line, job, rep)

        proc.readyRead.connect(on_ready)
        proc.finished.connect(lambda code, _st: _set_result(code))
        proc.errorOccurred.connect(
            lambda err: err == QProcess.FailedToStart and not fut.done()
            and fut.set_exception(RuntimeError("Avvio processo fallito"))
        )

        def _set_result(code: int) -> None:
            if not fut.done():
                fut.set_result(code)

        proc.start(sys.executable, ["-u", *args])
        try:
            code = await fut
        except asyncio.CancelledError:
            await self._terminate(proc)
            raise
        on_ready()  # svuota il buffer residuo
        if code == 130:
            return JobState.CANCELLED
        return JobState.DONE if code == 0 else JobState.FAILED

    async def _terminate(self, proc: QProcess, grace: float = 8.0) -> None:
        if proc is None or proc.state() == QProcess.NotRunning:
            return
        pid = proc.processId()
        if pid > 0:
            os.kill(pid, signal.SIGINT)  # la CLI gestisce KeyboardInterrupt
        for _ in range(int(grace * 10)):
            if proc.state() == QProcess.NotRunning:
                return
            await asyncio.sleep(0.1)
        proc.kill()
