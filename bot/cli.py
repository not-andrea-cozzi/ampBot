"""Interfaccia a riga di comando (`python -m bot` / `python main.py`).

Le opzioni sovrascrivono i valori letti da `.env`; la configurazione viene
validata **prima** di aprire qualsiasi risorsa di rete o toccare i file.
"""
from __future__ import annotations

import argparse
import asyncio
import dataclasses
import json
import sys
from typing import Sequence

from bot import __version__
from bot.config.loader import AppConfig, ConfigError, ConfigLoader
from bot.config.logging_setup import LoggerSetup


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m bot",
        description=(
            "Scarica audio da YouTube / YouTube Music, risolve i metadati e "
            "scrive tag M4A in stile iTunes."
        ),
        epilog=(
            "I valori di .env restano i default; le opzioni indicate qui li "
            "sovrascrivono solo per questa esecuzione."
        ),
    )
    parser.add_argument(
        "-i", "--input", dest="input_file", metavar="FILE",
        help="file di input con una URL per riga",
    )
    parser.add_argument(
        "-l", "--link", dest="single_link", metavar="URL",
        help="scarica solo questa URL YouTube (salta il file di input)",
    )
    parser.add_argument(
        "-o", "--output", dest="output_dir", metavar="DIR",
        help="cartella di output dei file finali",
    )
    parser.add_argument(
        "--country", metavar="CC",
        help="paese dello store iTunes (default: APP_DOWNLOAD_COUNTRY)",
    )
    parser.add_argument(
        "--workers-download", type=int, metavar="N",
        help="download concorrenti (default: APP_DOWNLOAD_WORKERS)",
    )
    parser.add_argument(
        "--workers-tag", type=int, metavar="N",
        help="song elaborate in concorrenza (default: APP_TAG_WORKERS)",
    )
    parser.add_argument(
        "--no-db", action="store_true",
        help="disabilita la cache MySQL per questa esecuzione",
    )
    parser.add_argument(
        "--no-spotify", action="store_true",
        help="disabilita Spotify anche se configurato",
    )
    parser.add_argument(
        "--record-spotify", dest="record_spotify", action="append", metavar="TRACK",
        help=(
            "registra una traccia Spotify Desktop (Track ID, URI o URL); "
            "ripetibile. Registra solo l'audio del player (gli altri suoni "
            "restano fuori). Richiede playerctl, pactl e ffmpeg"
        ),
    )
    parser.add_argument(
        "--record-file", dest="record_file", metavar="FILE",
        help="file con un Track ID/URL Spotify per riga per la registrazione",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="valida la configurazione e stampa i valori effettivi, senza scaricare",
    )
    parser.add_argument(
        "-d", "--debug", action="store_true",
        help="log a livello DEBUG (console e file)",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}",
    )
    return parser


def apply_overrides(config: AppConfig, args: argparse.Namespace) -> AppConfig:
    """Applica gli argomenti CLI restituendo una nuova `AppConfig` immutabile."""
    app = config.app
    database = config.database
    pipeline = config.pipeline
    recorder = config.recorder

    if args.input_file:
        app = dataclasses.replace(app, input_file=args.input_file)
    if args.single_link:
        app = dataclasses.replace(app, single_link=args.single_link)
    if args.output_dir:
        app = dataclasses.replace(app, output_dir=args.output_dir)
    if args.country:
        app = dataclasses.replace(app, country=args.country.upper())
    if args.workers_download is not None:
        app = dataclasses.replace(app, download_workers=args.workers_download)
    if args.workers_tag is not None:
        app = dataclasses.replace(app, tag_workers=args.workers_tag)
    if args.debug:
        app = dataclasses.replace(app, debug=True)
    if args.no_db:
        database = dataclasses.replace(database, url="")
    if args.no_spotify:
        pipeline = dataclasses.replace(pipeline, use_spotify=False)
    if args.record_spotify:
        recorder = dataclasses.replace(
            recorder, track_ids=tuple(args.record_spotify)
        )
    if args.record_file:
        recorder = dataclasses.replace(recorder, track_file=args.record_file)

    return dataclasses.replace(
        config, app=app, database=database, pipeline=pipeline, recorder=recorder
    )


def _redacted(config: AppConfig) -> dict:
    """Serializza la configurazione nascondendo credenziali e password."""
    data = dataclasses.asdict(config)

    for key in ("spotify_client_secret", "acoustid_api_key"):
        if data["api"].get(key):
            data["api"][key] = "***"

    if data["database"]["url"]:
        from sqlalchemy.engine import make_url

        data["database"]["url"] = make_url(
            data["database"]["url"]
        ).render_as_string(hide_password=True)

    data["logging"]["module_levels"] = [
        f"{name}={level}" for name, level in data["logging"]["module_levels"]
    ]
    return data


# Alias pubblico per la GUI (valori effettivi senza segreti).
redacted_config = _redacted


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point del CLI. Ritorna il codice di uscita del processo."""
    args = build_parser().parse_args(argv)

    recording = bool(args.record_spotify or args.record_file)
    if recording and (args.input_file or args.single_link):
        print(
            "Configurazione non valida: --record-spotify/--record-file non si "
            "combinano con -i/--input o -l/--link.",
            file=sys.stderr,
        )
        return 2

    loader = ConfigLoader()
    try:
        # Con --link non serve il file di input: si scarica solo l'URL indicata.
        # In modalità registrazione l'input YouTube non viene letto affatto.
        config = apply_overrides(loader.load(), args)
        config.validate(
            require_input=not args.dry_run and not args.single_link and not recording,
            create_dirs=not args.dry_run,
            require_recorder=recording,
        )
    except ConfigError as exc:
        print(f"Configurazione non valida: {exc}", file=sys.stderr)
        return 2

    logger = LoggerSetup.configure(config.logging, debug_mode=config.app.debug)
    for warning in loader.warnings:
        logger.warning(warning)

    if args.dry_run:
        print(json.dumps(_redacted(config), indent=2, ensure_ascii=False))
        # Flush dei log anche in dry-run: il listener non resta appeso fino all'atexit.
        LoggerSetup.shutdown()
        return 0

    if recording:
        # Import ritardato: la modalità download non paga i moduli del recorder.
        from bot.recorder.runner import RecorderRunner
        from bot.recorder.utils import RecorderError

        try:
            code = asyncio.run(RecorderRunner(config=config, logger=logger).run())
        except ConfigError as exc:
            print(f"Configurazione non valida: {exc}", file=sys.stderr)
            return 2
        except RecorderError as exc:
            logger.error(f"[Recorder] {exc}")
            print(f"Registrazione non avviata: {exc}", file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            logger.warning("Registrazione interrotta dall'utente.")
            return 130
        finally:
            LoggerSetup.shutdown()
        return code

    # Import ritardato: --help/--version non pagano il costo di httpx/SQLAlchemy.
    from bot.orchestrator import BotOrchestrator

    try:
        asyncio.run(BotOrchestrator(config=config, logger=logger).run())
    except KeyboardInterrupt:
        logger.warning("Esecuzione interrotta dall'utente.")
        return 130
    finally:
        LoggerSetup.shutdown()

    return 0
