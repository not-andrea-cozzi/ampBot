"""Costruzione configurazione di job a partire dalle impostazioni GUI.

Riusa ``bot.cli.apply_overrides`` per non duplicare la logica di override.
La config viene riletta da .env ad ogni job: le modifiche dalle Impostazioni
valgono subito. Dopo aver scritto .env, aggiornare anche ``os.environ`` per le
chiavi modificate, altrimenti ``build_config`` non vede il nuovo valore
(ConfigLoader usa ``load_dotenv(override=False)``).
"""

from __future__ import annotations

import argparse
from typing import Optional

from bot.cli import apply_overrides
from bot.config.loader import AppConfig, ConfigLoader

_BASE_NS: dict[str, Optional[object]] = dict(
    input_file=None,
    single_link=None,
    output_dir=None,
    country=None,
    workers_download=None,
    workers_tag=None,
    no_db=False,
    no_spotify=False,
    record_spotify=None,
    record_file=None,
    debug=False,
)


def build_config(*, require_recorder: bool = False, **overrides) -> AppConfig:
    """Costruisce e valida una AppConfig per un job.

    ``require_recorder=True`` impone la presenza delle dipendenze recorder
    (ffmpeg, playerctl, pactl). Solleva ``ConfigError`` se la validazione
    fallisce; il chiamante lo trasforma in un Banner d'errore.
    """
    ns = argparse.Namespace(**{**_BASE_NS, **overrides})
    cfg = apply_overrides(ConfigLoader().load(), ns)
    cfg.validate(require_input=False, require_recorder=require_recorder)
    return cfg
