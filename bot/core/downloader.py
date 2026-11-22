import asyncio
import os
from typing import Optional

import yt_dlp

from bot.config.loader import YtdlpSettings
from bot.models.song import Song


class _YtdlpLogger:
    """Intercetta gli errori di yt-dlp per rilevare blocchi HTTP (es. 403)."""

    def __init__(self) -> None:
        self.found_403 = False

    def debug(self, msg: str) -> None:
        pass

    def warning(self, msg: str) -> None:
        pass

    def error(self, msg: str) -> None:
        text = str(msg)
        if "403" in text or "Forbidden" in text or "HTTP Error" in text:
            self.found_403 = True


class Downloader:
    """Gestisce il download audio tramite yt-dlp con priorità a M4A nativo.

    Strategia audio:
    - Prima cerca uno stream audio nativo M4A con bitrate >= 125 kbps
      (copre i 128k/130k/140k+ di YouTube senza ricodificare).
    - Se non è disponibile, sceglie il miglior stream audio in assoluto
      ordinato per bitrate (abr) e sample rate (asr), e lo converte una sola
      volta in M4A tramite FFmpeg per compatibilità con il tagging MP4.

    Le API pubbliche sono async e delegano il lavoro sincrono di yt-dlp a
    `asyncio.to_thread` per non bloccare l'event loop.
    """

    TARGET_CODEC = "m4a"
    MIN_NATIVE_M4A_KBPS = 120
    FALLBACK_TRANSCODE_KBPS = "125"

    # Cascata di player_client: parte dal default di yt-dlp per accedere a tutti
    # gli stream migliori, usando gli altri solo come fallback.
    _FALLBACK_CLIENTS: list[list[str]] = [
        [],
        ["web", "mweb"],
        ["android", "ios"],
        ["tv"],
    ]

    def __init__(
        self,
        output_dir: str,
        logger,
        ytdlp_settings: Optional[YtdlpSettings] = None,
    ) -> None:
        self.output_dir = output_dir
        self.logger = logger
        self.ytdlp = ytdlp_settings or YtdlpSettings()
        # Mantenuto per compatibilità con configurazioni esistenti.
        self.QUALITY = self.ytdlp.audio_quality

        self._cookies_disabled = True
        self._cookie_warned = False
        if self.ytdlp.cookies_enabled:
            has_file = bool(
                self.ytdlp.cookies_file
                and self._is_valid_netscape_cookies(self.ytdlp.cookies_file)
            )
            has_browser = bool(self.ytdlp.cookies_from_browser)
            if has_file or has_browser:
                self._cookies_disabled = False

    # ── API async ────────────────────────────────────────────────────────

    async def download_url(self, url: str) -> list[Song]:
        """Scarica un URL o una playlist senza bloccare l'event loop."""
        return await asyncio.to_thread(self._download_url_sync, url)

    async def expand_urls(self, urls: list[str]) -> list[str]:
        """Espande le playlist (extract_flat) senza bloccare l'event loop."""
        return await asyncio.to_thread(self._expand_urls_sync, urls)

    # ── Costruzione opzioni yt-dlp ───────────────────────────────────────

    def _apply_common_network_opts(self, opts: dict) -> None:
        if self.ytdlp.proxy:
            opts["proxy"] = self.ytdlp.proxy

        if self._cookies_disabled:
            return

        if self.ytdlp.cookies_file:
            if self._is_valid_netscape_cookies(self.ytdlp.cookies_file):
                opts["cookiefile"] = self.ytdlp.cookies_file
            elif not self._cookie_warned:
                self.logger.warning(
                    f"[Downloader] YTDLP_COOKIES_FILE non valido, ignorato: "
                    f"{self.ytdlp.cookies_file!r}. Proseguo senza cookie."
                )
                self._cookie_warned = True

        if self.ytdlp.cookies_from_browser:
            opts["cookiesfrombrowser"] = self.ytdlp.cookies_from_browser

    def _base_opts(self) -> dict:
        """Opzioni comuni di yt-dlp per il download audio e conversione in M4A."""
        opts: dict = {
            "format": (
                f"bestaudio[ext={self.TARGET_CODEC}]"
                f"[abr>={self.MIN_NATIVE_M4A_KBPS}]/bestaudio/best"
            ),
            "format_sort": ["abr", "asr"],
            "postprocessors": [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": self.TARGET_CODEC,
                    "preferredquality": self.FALLBACK_TRANSCODE_KBPS,
                }
            ],
            "noplaylist": False,
            "ignoreerrors": True,
            "retries": 10,
            "fragment_retries": 10,
            "file_access_retries": 5,
            "continuedl": True,
            "nooverwrites": True,
            "socket_timeout": 30,
            "quiet": True,
            "no_warnings": True,
            "concurrent_fragment_downloads": 1,
        }
        self._apply_common_network_opts(opts)
        return opts

    @staticmethod
    def _is_valid_netscape_cookies(path: str) -> bool:
        """Verifica leggera che il file sia un cookies.txt in formato Netscape."""
        if not os.path.isfile(path):
            return False
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                for _ in range(10):
                    line = f.readline(256)
                    if not line:
                        break
                    if (
                        "# Netscape" in line
                        or "HTTP Cookie File" in line
                        or "#HttpOnly_" in line
                        or len(line.rstrip("\r\n").split("\t")) == 7
                    ):
                        return True
        except OSError:
            return False
        return False

    def _client_variants(self) -> list[dict]:
        """Restituisce le varianti di `extractor_args` da provare in cascata."""
        raw_clients: list[list[str]] = []
        if self.ytdlp.player_clients:
            raw_clients.append(list(self.ytdlp.player_clients))
        raw_clients.extend(list(c) for c in self._FALLBACK_CLIENTS)

        seen: set[tuple[str, ...]] = set()
        variants: list[dict] = []
        for clients in raw_clients:
            key = tuple(clients)
            if key in seen:
                continue
            seen.add(key)
            variants.append({"youtube": {"player_client": clients}})
        return variants

    # ── Implementazione sincrona ─────────────────────────────────────────

    def _build_song(
        self,
        entry: dict,
        parent_info: dict,
        ydl: yt_dlp.YoutubeDL,
        captured: dict[str, str],
        is_ytmusic_source: bool,
    ) -> Song:
        vid = entry.get("id", "")
        filepath = ""

        req_downloads = entry.get("requested_downloads")
        if req_downloads and isinstance(req_downloads, list):
            filepath = req_downloads[0].get("filepath", "")

        if not filepath or not os.path.isfile(filepath):
            filepath = captured.get(vid, "")

        if not filepath or not os.path.isfile(filepath):
            prepared = ydl.prepare_filename(entry)
            filepath = f"{os.path.splitext(prepared)[0]}.{self.TARGET_CODEC}"

        raw_title = entry.get("title", "")
        raw_artist = entry.get("artist") or ""
        if not raw_artist and " - " not in raw_title:
            raw_artist = entry.get("uploader") or ""

        entry_url = entry.get("webpage_url") or entry.get("original_url") or ""
        is_ytmusic = is_ytmusic_source or "music.youtube.com" in entry_url.lower()

        song = Song(video_id=vid)
        song.path_original = filepath
        song.set_path(filepath)
        song.raw = {
            "title": raw_title,
            "artist": raw_artist,
            "album": entry.get("album") or "",
            "release_year": entry.get("release_year"),
            "upload_date": entry.get("upload_date"),
            "track_number": entry.get("track_number"),
            "thumbnail": entry.get("thumbnail") or "",
            "isrc": entry.get("isrc") or "",
            "video_id": vid,
            "playlist_id": entry.get("playlist_id") or parent_info.get("id") or "",
            "playlist_title": entry.get("playlist_title") or parent_info.get("title") or "",
            "is_ytmusic": is_ytmusic,
        }
        return song

    def _download_url_sync(self, url: str) -> list[Song]:
        os.makedirs(self.output_dir, exist_ok=True)
        is_ytmusic_source = "music.youtube.com" in url.lower()
        outtmpl = os.path.join(self.output_dir, "%(id)s.%(ext)s")

        variants = self._client_variants()
        best_songs: list[Song] = []
        best_real_count = -1
        best_client_label = "nessuno"

        for idx, variant in enumerate(variants):
            client_list = variant.get("youtube", {}).get("player_client", [])
            client_label = ",".join(client_list) if client_list else "default"
            captured: dict[str, str] = {}
            yt_logger = _YtdlpLogger()

            def _postprocessor_hook(hook_info: dict) -> None:
                if hook_info.get("status") != "finished":
                    return
                info_dict = hook_info.get("info_dict") or {}
                vid = info_dict.get("id") or hook_info.get("id", "")
                fpath = info_dict.get("filepath") or hook_info.get("filepath", "")
                if vid and fpath:
                    captured[vid] = fpath

            opts = {
                **self._base_opts(),
                "outtmpl": outtmpl,
                "extractor_args": variant,
                "postprocessor_hooks": [_postprocessor_hook],
                "logger": yt_logger,
            }

            local_songs: list[Song] = []
            try:
                with yt_dlp.YoutubeDL(opts) as ydl:
                    info = ydl.extract_info(url, download=True)
                    if not info:
                        self.logger.warning(
                            f"[Downloader] Nessuna informazione per {url} "
                            f"(client {client_label})"
                        )
                        continue

                    entries = info.get("entries") or [info]
                    for entry in entries:
                        if not entry:
                            continue
                        song = self._build_song(
                            entry=entry,
                            parent_info=info,
                            ydl=ydl,
                            captured=captured,
                            is_ytmusic_source=is_ytmusic_source,
                        )
                        local_songs.append(song)
                        abr = entry.get("abr") or "?"
                        ext = entry.get("ext") or "?"
                        self.logger.debug(
                            f"[Downloader] Scaricato: {song.video_id} -> "
                            f"{song.path_original} (sorgente: {ext}, {abr} kbps)"
                        )
            except Exception as exc:
                msg = str(exc)
                if "failed to load cookies" in msg.lower():
                    if not self._cookie_warned:
                        self.logger.warning(
                            f"[Downloader] Cookie non validi per {url}, disabilito "
                            f"i cookie per i tentativi successivi."
                        )
                        self._cookie_warned = True
                    self._cookies_disabled = True
                self.logger.warning(
                    f"[Downloader] Tentativo fallito (client {client_label}) "
                    f"per {url}: {msg}"
                )
                continue

            real_count = sum(
                1 for s in local_songs
                if s.path_original and os.path.isfile(s.path_original)
            )

            if real_count > best_real_count:
                best_real_count = real_count
                best_songs = local_songs
                best_client_label = client_label

            if yt_logger.found_403 and real_count == 0:
                self.logger.warning(
                    f"[Downloader] 403 rilevato con client {client_label} per {url}, "
                    f"provo client successivo..."
                )
                continue

            if local_songs and real_count == len(local_songs):
                break

            if real_count == 0 and idx < len(variants) - 1:
                continue

            break

        if not best_songs:
            self.logger.error(f"[Downloader] Nessun file scaricato per {url}")
            return []

        self.logger.info(
            f"[Downloader] Completato {url}: {best_real_count}/{len(best_songs)} "
            f"file scaricati (client {best_client_label})."
        )
        return best_songs

    def _expand_urls_sync(self, urls: list[str]) -> list[str]:
        opts: dict = {
            "extract_flat": "in_playlist",
            "quiet": True,
            "no_warnings": True,
            "ignoreerrors": True,
        }
        self._apply_common_network_opts(opts)

        flat: list[str] = []
        with yt_dlp.YoutubeDL(opts) as ydl:
            for u in urls:
                try:
                    info = ydl.extract_info(u, download=False)
                except Exception as exc:
                    self.logger.warning(
                        f"[Downloader] URL non valido, scartato: {u}: {exc}"
                    )
                    continue

                if not info:
                    self.logger.warning(
                        f"[Downloader] Nessuna informazione, scartato: {u}"
                    )
                    continue

                entries = info.get("entries")
                if entries:
                    for entry in entries:
                        if entry and entry.get("url"):
                            flat.append(entry["url"])
                        elif entry is None:
                            self.logger.debug(
                                f"[Downloader] Entry non disponibile in playlist {u}"
                            )
                else:
                    flat.append(u)
        return flat