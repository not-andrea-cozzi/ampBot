from __future__ import annotations

import atexit
import json
import logging
import logging.handlers
import queue
from typing import Optional

from bot.config.loader import LoggingSettings


class _JsonFormatter(logging.Formatter):
    """Formatta ogni record come una riga JSON (utile per log strutturati)."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


class LoggerSetup:
    """
    Configura e restituisce l'istanza globale del logger.

    Il logger è asincrono-friendly: `QueueHandler` mette i record in una coda
    e un thread dedicato (`QueueListener`) fa l'I/O reale su console e file.
    In questo modo un `logger.info()` chiamato dentro una coroutine non blocca
    l'event loop su una scrittura su disco.

    Il file di log usa `RotatingFileHandler` (append + rotazione): a differenza
    della v1 il file non viene più sovrascritto a ogni run.
    """

    _listener: Optional[logging.handlers.QueueListener] = None

    @staticmethod
    def configure(
        settings: LoggingSettings | None = None,
        *,
        debug_mode: bool = False,
    ) -> logging.Logger:
        settings = settings or LoggingSettings()

        level_name = settings.level.strip().upper() if settings.level else ""
        if debug_mode:
            level_name = "DEBUG"
        level = logging.getLevelName(level_name or "WARNING")
        if not isinstance(level, int):
            raise ValueError(f"LOG_LEVEL non valido: {settings.level!r}")

        logger = logging.getLogger("ScariMusicBot")
        logger.setLevel(level)

        # Evita di aggiungere handler duplicati se il metodo viene chiamato più volte
        if not logger.handlers:
            if settings.json:
                formatter: logging.Formatter = _JsonFormatter()
            else:
                fmt_str = (
                    "%(asctime)s - %(levelname)s: %(message)s"
                    if debug_mode
                    else "%(levelname)s: %(message)s"
                )
                formatter = logging.Formatter(fmt_str, datefmt="%H:%M:%S")

            # Handler per la console
            console_handler = logging.StreamHandler()
            console_handler.setFormatter(formatter)

            # Handler per il file di log: append + rotazione a dimensione.
            file_handler = logging.handlers.RotatingFileHandler(
                settings.file,
                maxBytes=settings.max_bytes,
                backupCount=settings.backup_count,
                encoding="utf-8",
                mode="a",
            )
            file_handler.setFormatter(formatter)

            # I/O spostato su un thread dedicato: il loop non aspetta il disco.
            log_queue: queue.Queue = queue.Queue(-1)
            logger.addHandler(logging.handlers.QueueHandler(log_queue))

            LoggerSetup._listener = logging.handlers.QueueListener(
                log_queue, console_handler, file_handler, respect_handler_level=True
            )
            LoggerSetup._listener.start()
            atexit.register(LoggerSetup.shutdown)

        # Livelli per modulo (es. bot.providers=DEBUG): la gerarchia dei logger
        # li rende effettivi anche per i logger figli.
        for name, module_level in settings.module_levels:
            logging.getLogger(name).setLevel(logging.getLevelName(module_level.upper()))

        return logger

    @classmethod
    def shutdown(cls) -> None:
        """Ferma il listener (flush dei record in coda). Idempotente."""
        if cls._listener is not None:
            cls._listener.stop()
            cls._listener = None
