"""Registrazione di tracce Spotify Desktop via MPRIS + PulseAudio.

Il flusso è quello del progetto originale (`recorder.zip`), adattato alle
convenzioni di questo repo:

* l'audio del player viene isolato in un sink PulseAudio dedicato (con
  `RECORDER_ISOLATE_APP=true`, default) e solo il monitor di quel sink viene
  registrato con `ffmpeg` in AAC/M4A: Firefox e gli altri programmi restano
  sul sink di default e non finiscono nella registrazione;
* pubblicità e cambi traccia interrompono la registrazione e attivano i retry;
* il file prodotto resta nella cartella temporanea e viene restituito come
  `Song`: tag, copertina e rinomina sono responsabilità della pipeline
  metadati esistente (`BotOrchestrator.process_songs`).
"""
from __future__ import annotations

import asyncio
import logging
import shutil
import signal
from pathlib import Path
from typing import Any, Dict, List, Optional

from bot.config.loader import RecorderSettings
from bot.models.song import Song
from bot.recorder.utils import (
    DEFAULT_SINK,
    AppAudioRouter,
    RecorderError,
    check_dependencies,
    clean_mpris_artist,
    clean_mpris_value,
    extract_track_id,
    resolve_playback_sink,
    run_cmd,
)


class SpotifyRecorder:
    """Registra una o più tracce Spotify in file M4A temporanei."""

    _DELIM = "|||"
    _FORMAT_STR = _DELIM.join(
        [
            "{{status}}",
            "{{mpris:trackid}}",
            "{{xesam:artist}}",
            "{{xesam:albumArtist}}",
            "{{xesam:title}}",
            "{{xesam:album}}",
            "{{mpris:artUrl}}",
            "{{xesam:trackNumber}}",
            "{{xesam:discNumber}}",
            "{{mpris:length}}",
            "{{xesam:contentCreated}}",
            "{{position}}",
        ]
    )

    def __init__(
        self,
        settings: RecorderSettings,
        logger: logging.Logger,
        temp_dir: str,
    ) -> None:
        self.settings = settings
        self.logger = logger
        self.temp_dir = Path(temp_dir).expanduser().resolve()
        self._lock = asyncio.Lock()
        self._monitor_sink = ""
        self._sink_name = ""
        self._router: Optional[AppAudioRouter] = None
        self._player_proc: Optional[asyncio.subprocess.Process] = None

    # ------------------------------------------------------------------
    # Preparazione / ambiente
    # ------------------------------------------------------------------

    async def prepare(self) -> str:
        """Verifica le dipendenze e prepara il sink di registrazione."""
        if self._monitor_sink:
            return self._monitor_sink

        missing = check_dependencies()
        if missing:
            raise RecorderError(
                "Dipendenze mancanti per la registrazione Spotify: "
                + ", ".join(missing)
                + ". Installale e riprova (playerctl, pactl/PulseAudio, ffmpeg)."
            )

        playback_sink = await resolve_playback_sink(self.settings.sink)

        if self.settings.isolate_app:
            router = AppAudioRouter(
                (self.settings.player,), playback_sink, self.logger
            )
            try:
                monitor = await router.start()
            except RecorderError as exc:
                self.logger.warning(
                    f"[Recorder] {exc} Ripiego sul monitor di {playback_sink}: "
                    "gli altri suoni del sistema (Firefox, notifiche, ...) "
                    "potrebbero finire nella registrazione."
                )
            else:
                self._router = router
                self._monitor_sink = monitor
                # Il mute agisce solo sul sink isolato: gli altri programmi
                # restano udibili e fuori dalla registrazione.
                self._sink_name = router.sink_name
                self.temp_dir.mkdir(parents=True, exist_ok=True)
                self.logger.info(
                    f"[Recorder] Registro solo '{self.settings.player}' da "
                    f"{monitor} (ascolto su {playback_sink})"
                )
                return monitor

        # Fallback (o RECORDER_ISOLATE_APP=false): monitor del sink reale.
        self._monitor_sink = f"{playback_sink}.monitor"
        self._sink_name = playback_sink
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self.logger.info(
            f"[Recorder] Monitor sink: {self._monitor_sink} "
            f"(mute su {self._sink_name})"
        )
        return self._monitor_sink

    async def _route_audio(self) -> None:
        """Sposta nel sink isolato gli stream del player, se presenti."""
        if self._router is not None:
            await self._router.route()

    async def ensure_player_running(self) -> None:
        """Avvia il player (Spotify) se `playerctl` non lo vede."""
        player = self.settings.player
        _, players = await run_cmd("playerctl", "-l")
        lines = [line.strip() for line in players.splitlines() if line.strip()]
        if any(line == player or player in line for line in lines):
            return

        self.logger.info(f"[Recorder] Avvio di {player} in corso...")
        if shutil.which(player) is None:
            raise RecorderError(
                f"Player '{player}' non in esecuzione e comando non trovato sul PATH."
            )
        self._player_proc = await asyncio.create_subprocess_exec(
            player,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        for _ in range(30):
            await asyncio.sleep(0.5)
            _, players = await run_cmd("playerctl", "-l")
            lines = [line.strip() for line in players.splitlines() if line.strip()]
            if any(line == player or player in line for line in lines):
                break
        await asyncio.sleep(2.0)

    async def _set_mute(self, mute: bool) -> None:
        value = "1" if mute else "0"
        code, _ = await run_cmd("pactl", "set-sink-mute", self._sink_name, value)
        if code != 0:
            if self._router is not None:
                # Non ricadere su @DEFAULT_SINK@: muterebbe anche Firefox e
                # gli altri programmi, annullando l'isolamento.
                self.logger.debug(
                    f"[Recorder] Mute del sink isolato {self._sink_name} fallito."
                )
                return
            await run_cmd("pactl", "set-sink-mute", DEFAULT_SINK, value)

    # ------------------------------------------------------------------
    # MPRIS
    # ------------------------------------------------------------------

    @staticmethod
    def _to_int(value: str, default: int = 0) -> int:
        return int(value) if value.strip().isdigit() else default

    @classmethod
    def parse_snapshot(cls, output: str) -> Dict[str, Any]:
        """Converte l'output di `playerctl metadata --format` in un dizionario."""
        stopped: Dict[str, Any] = {
            "status": "Stopped",
            "trackid": "",
            "artist": "",
            "album_artist": "",
            "title": "",
            "album": "",
            "art_url": "",
            "track_number": 0,
            "disc_number": 1,
            "duration_sec": 300.0,
            "release_date": "",
            "position_sec": 0.0,
        }
        parts = (output or "").split(cls._DELIM)
        if len(parts) < 12:
            return stopped

        artist = clean_mpris_artist(parts[2])
        album_artist = clean_mpris_artist(parts[3]) or artist
        length_us = cls._to_int(parts[9])
        position_us = cls._to_int(parts[11])

        return {
            "status": parts[0].strip(),
            "trackid": parts[1].strip(),
            "artist": artist,
            "album_artist": album_artist,
            "title": clean_mpris_value(parts[4]),
            "album": clean_mpris_value(parts[5]),
            "art_url": parts[6].strip(),
            "track_number": cls._to_int(parts[7]),
            "disc_number": cls._to_int(parts[8], 1),
            "duration_sec": (length_us / 1_000_000) if length_us > 0 else 300.0,
            "release_date": parts[10].split("T")[0] if parts[10] else "",
            "position_sec": position_us / 1_000_000,
        }

    async def _get_player_snapshot(self) -> Dict[str, Any]:
        code, out = await run_cmd(
            "playerctl", "-p", self.settings.player, "metadata", "--format", self._FORMAT_STR
        )
        if code != 0 or not out:
            return self.parse_snapshot("")
        return self.parse_snapshot(out)

    @staticmethod
    def _is_ad_snapshot(snapshot: Dict[str, Any], expected_track_id: str) -> bool:
        trackid = (snapshot.get("trackid") or "").lower()
        artist = (snapshot.get("artist") or "").lower()
        title = (snapshot.get("title") or "").lower()

        if ":ad:" in trackid:
            return True
        if not artist or artist in ("unknown", "unknown artist", "spotify"):
            return True
        if title in ("advertisement", "spotify"):
            return True
        if expected_track_id and expected_track_id.lower() not in trackid:
            return True
        return False

    async def _wait_for_ad_to_finish(self) -> None:
        self.logger.warning(
            "[Recorder] Pubblicità rilevata: audio in muto, attendo la fine dello spot..."
        )
        await self._set_mute(True)
        await run_cmd("playerctl", "-p", self.settings.player, "play")

        loop = asyncio.get_running_loop()
        start_wait = loop.time()
        while (loop.time() - start_wait) < 120.0:
            snapshot = await self._get_player_snapshot()
            trackid = (snapshot.get("trackid") or "").lower()
            artist = (snapshot.get("artist") or "").lower()
            if ":ad:" not in trackid and artist not in ("", "unknown", "unknown artist"):
                break
            if snapshot.get("status") != "Playing":
                break
            await asyncio.sleep(0.5)

        self.logger.info("[Recorder] Pubblicità terminata. Riprovo il caricamento del brano.")

    async def _stop_ffmpeg_safely(self, proc: asyncio.subprocess.Process) -> None:
        if proc.returncode is not None:
            return
        try:
            proc.send_signal(signal.SIGINT)
            await asyncio.wait_for(proc.wait(), timeout=4.0)
        except ProcessLookupError:
            return
        except asyncio.TimeoutError:
            self.logger.warning(
                "[Recorder] FFmpeg non ha risposto a SIGINT, forzo SIGKILL."
            )
            proc.kill()
            await proc.wait()

    # ------------------------------------------------------------------
    # Registrazione
    # ------------------------------------------------------------------

    async def record_track(self, track_id: str) -> Optional[Song]:
        """Registra una traccia e restituisce una `Song` col file temporaneo."""
        normalized = extract_track_id(track_id)
        if not normalized:
            self.logger.error(
                f"[Recorder] Track ID non valido: {track_id!r}"
            )
            return None
        track_id = normalized

        await self.prepare()
        if not self._monitor_sink:
            raise RecorderError("Monitor sink non risolto: chiamare prepare() prima.")

        track_uri = f"spotify:track:{track_id}"
        temp_audio = self.temp_dir / f"spotify_{track_id}.m4a"
        meta: Dict[str, Any] = {}

        async with self._lock:
            temp_audio.unlink(missing_ok=True)
            await self.ensure_player_running()
            attempts = 0

            try:
                while attempts < self.settings.max_ad_retries:
                    attempts += 1
                    await self._set_mute(True)
                    await run_cmd(
                        "playerctl", "-p", self.settings.player, "open", track_uri
                    )
                    await asyncio.sleep(1.1)
                    # Sposta lo stream del player nel sink isolato prima di
                    # registrare: gli altri programmi restano sul default sink.
                    await self._route_audio()

                    snapshot = await self._get_player_snapshot()
                    if snapshot.get("status") == "Stopped" and not snapshot.get("trackid"):
                        self.logger.warning(
                            "[Recorder] Player non disponibile o traccia non caricata. "
                            "Riprovo."
                        )
                        await asyncio.sleep(1.0)
                        continue

                    if self._is_ad_snapshot(snapshot, track_id):
                        await self._wait_for_ad_to_finish()
                        continue

                    await run_cmd("playerctl", "-p", self.settings.player, "pause")
                    await asyncio.sleep(0.25)
                    await run_cmd(
                        "playerctl", "-p", self.settings.player, "position", "0"
                    )
                    await asyncio.sleep(0.25)

                    meta = await self._get_player_snapshot()
                    if not meta.get("title"):
                        self.logger.warning(
                            "[Recorder] Metadati MPRIS assenti: riprovo il caricamento."
                        )
                        await asyncio.sleep(1.0)
                        continue
                    meta.update({"track_total": 0, "disc_total": 0})
                    await self._route_audio()
                    if self._router is not None and not self._router.routed_inputs:
                        self.logger.warning(
                            "[Recorder] Nessuno stream audio di "
                            f"'{self.settings.player}' nel sink isolato: la "
                            "registrazione potrebbe essere vuota."
                        )

                    ffmpeg_proc = await asyncio.create_subprocess_exec(
                        "ffmpeg", "-y", "-loglevel", "error",
                        "-f", "pulse", "-i", self._monitor_sink,
                        "-af",
                        "silenceremove=start_periods=1:start_duration=0:"
                        f"start_threshold={self.settings.silence_threshold}",
                        "-c:a", "aac", "-b:a", f"{self.settings.bitrate}k",
                        "-movflags", "+faststart",
                        str(temp_audio),
                    )
                    await asyncio.sleep(0.25)

                    if ffmpeg_proc.returncode is not None:
                        self.logger.error(
                            "[Recorder] ffmpeg non è partito (sink PulseAudio o "
                            "parametri non validi)."
                        )
                        await run_cmd("playerctl", "-p", self.settings.player, "pause")
                        temp_audio.unlink(missing_ok=True)
                        return None

                    await self._set_mute(False)
                    self.logger.info(
                        f"[Recorder] In registrazione ({self.settings.bitrate}k): "
                        f"{meta['artist']} - {meta['title']}"
                    )
                    await run_cmd("playerctl", "-p", self.settings.player, "play")
                    await asyncio.sleep(0.8)

                    ad_interrupted = False
                    max_record_time = meta["duration_sec"] + 30.0
                    loop = asyncio.get_running_loop()
                    start_rec = loop.time()
                    last_valid_position = 0.0
                    last_route = start_rec

                    try:
                        while True:
                            elapsed = loop.time() - start_rec
                            if elapsed > max_record_time:
                                self.logger.warning(
                                    "[Recorder] Superato il tempo massimo traccia, "
                                    "interrompo la registrazione."
                                )
                                break

                            # Se Spotify ricrea lo stream (es. dopo una
                            # pubblicità) lo riportiamo nel sink isolato.
                            if loop.time() - last_route >= 1.0:
                                await self._route_audio()
                                last_route = loop.time()

                            current = await self._get_player_snapshot()
                            current_artist = (current.get("artist") or "").lower()

                            if track_id.lower() in (current.get("trackid") or "").lower():
                                last_valid_position = max(
                                    last_valid_position,
                                    current.get("position_sec", 0.0),
                                    elapsed,
                                )

                            is_ad_now = (
                                ":ad:" in (current.get("trackid") or "").lower()
                                or current_artist in ("", "unknown", "unknown artist")
                            )
                            track_changed = (
                                track_id.lower()
                                not in (current.get("trackid") or "").lower()
                                or current.get("status") != "Playing"
                            )

                            if is_ad_now or track_changed:
                                if last_valid_position >= (meta["duration_sec"] * 0.85):
                                    self.logger.info(
                                        "[Recorder] Fine traccia naturale raggiunta."
                                    )
                                    break
                                if is_ad_now:
                                    ad_interrupted = True
                                break

                            await asyncio.sleep(self.settings.poll_interval)
                    finally:
                        await self._stop_ffmpeg_safely(ffmpeg_proc)

                    if ad_interrupted:
                        self.logger.warning(
                            "[Recorder] Spot pubblicitario durante l'avvio: "
                            "scarto il file e riprovo."
                        )
                        temp_audio.unlink(missing_ok=True)
                        await self._wait_for_ad_to_finish()
                        continue

                    await run_cmd("playerctl", "-p", self.settings.player, "pause")
                    break
                else:
                    self.logger.error(
                        f"[Recorder] Superato il limite tentativi "
                        f"({self.settings.max_ad_retries}) per {track_id}."
                    )
                    return None

                if (
                    not temp_audio.exists()
                    or temp_audio.stat().st_size < self.settings.min_valid_file_size
                ):
                    self.logger.error("[Recorder] File audio assente o corrotto.")
                    temp_audio.unlink(missing_ok=True)
                    return None

                return self._build_song(track_id, temp_audio, meta)
            finally:
                await self._set_mute(False)

    def _build_song(
        self, track_id: str, temp_audio: Path, meta: Dict[str, Any]
    ) -> Song:
        """Crea la `Song` con i metadati MPRIS come seed per la pipeline."""
        song = Song(video_id=track_id)
        song.path_original = str(temp_audio)
        song.set_path(str(temp_audio))
        song.raw = {
            "title": meta.get("title", ""),
            "artist": meta.get("artist", ""),
            "album_artist": meta.get("album_artist", ""),
            "album": meta.get("album", ""),
            "release_date": meta.get("release_date", ""),
            "release_year": (meta.get("release_date") or "")[:4],
            "year": (meta.get("release_date") or "")[:4],
            "track_number": meta.get("track_number", 0),
            "disc_number": meta.get("disc_number", 0),
            "track_total": meta.get("track_total", 0),
            "disc_total": meta.get("disc_total", 0),
            "duration": meta.get("duration_sec"),
            "thumbnail": meta.get("art_url", ""),
            "isrc": "",
            # I dati MPRIS sono già titolo/artista "puliti": la pipeline non
            # deve applicare l'estrazione artista-da-titolo usata per YouTube.
            "trusted_metadata": True,
            "source": "spotify",
        }
        return song

    async def record_tracks(self, track_ids: List[str]) -> List[Song]:
        """Registra le tracce in sequenza, con retry per singola traccia."""
        queue = list(track_ids)
        saved: List[Song] = []
        failures: Dict[str, int] = {}
        total = len(queue)
        index = 1

        while queue:
            current = queue[0]
            self.logger.info(f"[Recorder] === Traccia {index}/{total}: {current} ===")
            result = await self.record_track(current)

            if result is not None:
                queue.pop(0)
                saved.append(result)
                index += 1
                if queue:
                    await asyncio.sleep(self.settings.delay_between_tracks)
            else:
                failures[current] = failures.get(current, 0) + 1
                if failures[current] >= self.settings.max_track_retries:
                    self.logger.error(
                        f"[Recorder] Traccia {current} fallita "
                        f"{self.settings.max_track_retries} volte: rimossa."
                    )
                    queue.pop(0)
                    index += 1
                else:
                    self.logger.warning(
                        "[Recorder] Riprovo la traccia tra 2 secondi..."
                    )
                    await asyncio.sleep(2.0)

        return saved

    # ------------------------------------------------------------------
    # Chiusura
    # ------------------------------------------------------------------

    def cleanup_temp_dir(self) -> None:
        """Rimuove la cartella temporanea se è rimasta vuota."""
        try:
            self.temp_dir.rmdir()
        except OSError:
            pass

    async def close(self) -> None:
        if self._sink_name:
            await self._set_mute(False)
        if self._router is not None:
            await self._router.stop()
            self._router = None
        self.cleanup_temp_dir()
