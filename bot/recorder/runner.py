"""Modalità CLI di registrazione Spotify.

Il runner colleziona i Track ID (CLI + file), registra l'audio e passa le
`Song` risultanti a `BotOrchestrator.process_songs`, la stessa pipeline usata
dai download YouTube: tag iTunes/MusicBrainz/Deezer, copertina e rinomina.
"""
from __future__ import annotations

import logging
import os
from typing import List

from bot.config.loader import AppConfig, ConfigError
from bot.models.song import Song, SongStatus
from bot.orchestrator import BotOrchestrator
from bot.recorder.spotify import SpotifyRecorder
from bot.recorder.utils import extract_track_id, read_track_ids


class RecorderRunner:
    """Orchestrazione end-to-end della modalità `--record-spotify`."""

    def __init__(self, config: AppConfig, logger: logging.Logger) -> None:
        self.config = config
        self.logger = logger

    # ------------------------------------------------------------------
    # Input
    # ------------------------------------------------------------------

    def collect_track_ids(self) -> List[str]:
        """Raccoglie e normalizza i Track ID da CLI e file, senza duplicati."""
        track_ids: List[str] = []

        for value in self.config.recorder.track_ids:
            track_id = extract_track_id(value)
            if track_id:
                track_ids.append(track_id)
            else:
                self.logger.warning(
                    f"[Recorder] Track ID/URL Spotify ignorato: {value!r}"
                )

        track_file = self.config.recorder.track_file
        if track_file:
            valid, invalid = read_track_ids(track_file)
            track_ids.extend(valid)
            for line in invalid:
                self.logger.warning(
                    f"[Recorder] Riga ignorata nel file tracce (non è un Track ID): {line!r}"
                )

        # Dedup preservando l'ordine di inserimento.
        unique: List[str] = []
        seen: set[str] = set()
        for track_id in track_ids:
            if track_id not in seen:
                seen.add(track_id)
                unique.append(track_id)

        if not unique:
            raise ConfigError(
                "Nessun Track ID Spotify valido. Usa --record-spotify ID/URL "
                "oppure --record-file con un ID per riga."
            )
        return unique

    # ------------------------------------------------------------------
    # Esecuzione
    # ------------------------------------------------------------------

    async def run(self) -> int:
        """Registra le tracce e le passa alla pipeline metadati.

        Ritorna `0` se almeno una traccia è stata registrata ed elaborata,
        `1` se la registrazione non ha prodotto nulla.
        """
        track_ids = self.collect_track_ids()
        output_dir = os.path.expanduser(
            self.config.recorder.output_dir or self.config.app.output_dir
        )
        temp_dir = os.path.join(output_dir, ".temp_record")

        orchestrator = BotOrchestrator(config=self.config, logger=self.logger)
        # La pipeline deve rinominare i file nella cartella del recorder, che
        # può essere diversa da APP_OUTPUT_DIR (RECORDER_OUTPUT_DIR).
        orchestrator.output_dir = output_dir

        recorder = SpotifyRecorder(
            settings=self.config.recorder,
            logger=self.logger,
            temp_dir=temp_dir,
        )

        self.logger.info(
            f"--- Registrazione Spotify: {len(track_ids)} tracce "
            f"({self.config.recorder.bitrate}k, output {output_dir}) ---"
        )

        try:
            await recorder.prepare()
            songs: List[Song] = await recorder.record_tracks(track_ids)
        finally:
            await recorder.close()

        if not songs:
            self.logger.error(
                "[Recorder] Nessuna traccia registrata: controllo i log sopra "
                "(Spotify in riproduzione, sink PulseAudio, pubblicità)."
            )
            return 1

        await orchestrator.process_songs(songs)
        recorder.cleanup_temp_dir()

        done = sum(1 for song in songs if song.status is SongStatus.DONE)
        failed = len(songs) - done
        self.logger.info(
            f"[Recorder] Riepilogo: {done} completate, {failed} con errori, "
            f"{len(track_ids)} tracce richieste."
        )
        for song in songs:
            if song.status is SongStatus.ERROR:
                self.logger.warning(
                    f"[Recorder] Errore su {song.video_id}: {song.error}"
                )

        return 0 if done else 1
