"""Cache in-memory dei metadati risolti, valida per un singolo run.

Quando la stessa registrazione compare più volte nella lista di input (URL
diversi, playlist e video singolo, doppio canale), non ha senso rieseguire
l'intera pipeline di risoluzione: i metadati già trovati vengono riapplicati
alla song successiva. La cache vive solo in memoria e non viene persistita.

Chiave:
- `isrc:<ISRC>` se l'ISRC è noto (identifica la registrazione);
- altrimenti `txt:<titolo>|<artista>|<album>` normalizzati.

I campi "di release" che dipendono dal singolo file (numero traccia/disco,
numero totale, `video_id`) non vengono copiati: restano quelli del seed.
"""
from __future__ import annotations

from collections import OrderedDict
from typing import Dict, Optional

from bot.matching.text_cleaner import TextCleaner
from bot.models.song_meta import SongMeta

# Campi sicuri da riusare su una registrazione già risolta.
CACHEABLE_FIELDS = frozenset({
    "title", "artist", "album", "album_artist", "year", "release_date",
    "genre", "label", "country", "artist_collection", "raw_artist_name",
    "composer", "copyright",
    "explicit", "compilation", "media_type", "matched", "duration_ms",
    "cover_url", "preview_url", "isrc", "upc",
    "sort_title", "sort_artist", "sort_album", "sort_album_artist",
    "itunes_track_id", "itunes_artist_id", "itunes_collection_id",
    "mb_track_id", "mb_album_id", "mb_artist_id", "mb_album_artist_id",
    "mb_release_group_id",
})

def _is_empty(value: object) -> bool:
    """True per i valori che non vale la pena salvare in cache.

    Nota sui bool: `True == 1` in Python, quindi un semplice `value in (0, False)`
    scarterebbe anche `explicit=True`. I bool sono trattati a parte.
    """
    if value is None or value == "" or value is False:
        return True
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == 0


class MetadataCache:
    """Cache LRU per-run con statistiche hit/miss."""

    def __init__(self, max_entries: int = 2000) -> None:
        self.max_entries = max_entries
        self._entries: "OrderedDict[str, Dict[str, object]]" = OrderedDict()
        self.hits = 0
        self.misses = 0

    # ------------------------------------------------------------------
    # Chiavi e snapshot
    # ------------------------------------------------------------------

    @staticmethod
    def key_for(
        *,
        isrc: str = "",
        title: str = "",
        artist: str = "",
        album: str = "",
    ) -> Optional[str]:
        isrc = (isrc or "").strip().upper()
        if isrc:
            return f"isrc:{isrc}"

        norm_title = TextCleaner.normalize(title or "")
        norm_artist = TextCleaner.normalize(artist or "")
        if not norm_title or not norm_artist:
            return None
        return f"txt:{norm_title}|{norm_artist}|{TextCleaner.normalize(album or '')}"

    @staticmethod
    def snapshot(meta: SongMeta) -> Dict[str, object]:
        """Estrae da `meta` solo i campi riusabili e non vuoti."""
        data: Dict[str, object] = {}
        for field in CACHEABLE_FIELDS:
            value = getattr(meta, field, None)
            if _is_empty(value):
                continue
            data[field] = value
        return data

    # ------------------------------------------------------------------
    # Accesso
    # ------------------------------------------------------------------

    def get(self, key: Optional[str]) -> Optional[Dict[str, object]]:
        if not key:
            return None
        data = self._entries.get(key)
        if data is None:
            self.misses += 1
            return None
        self.hits += 1
        self._entries.move_to_end(key)
        return dict(data)

    def put(self, key: Optional[str], meta: SongMeta) -> None:
        if not key:
            return
        data = self.snapshot(meta)
        if not data:
            return
        if key in self._entries:
            self._entries.move_to_end(key)
        elif len(self._entries) >= self.max_entries:
            self._entries.popitem(last=False)
        self._entries[key] = data

    def __len__(self) -> int:
        return len(self._entries)
