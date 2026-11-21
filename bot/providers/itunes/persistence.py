from __future__ import annotations

import logging
from typing import Dict, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from bot.database.models.itunes import AppleMusicAlbum, AppleMusicTrack
from bot.database.services.album import AlbumService
from bot.database.services.track import TrackService


class ITunesPersistence:
    """Scrittura su DB locale dei risultati iTunes: album, tracce, ISRC."""

    def __init__(
        self,
        db_session: Optional[AsyncSession] = None,
        logger: Optional[logging.Logger] = None,
        country: str = "US",
    ) -> None:
        self.db_session = db_session
        self.logger = logger or logging.getLogger(__name__)
        self.country = country

    @staticmethod
    def album_record_from_track(track: Dict) -> Optional[Dict]:
        """
        Costruisce un record "collection-like" a partire da un item "track".
        NOTA: l'item "track" di iTunes non espone MAI "copyright" né
        "currency" — questi campi sono presenti solo sull'item "collection"
        (risultato di search entity=album o lookup su collectionId). Se
        disponibile solo l'item track, questi due campi restano assenti
        qui e vengono eventualmente riempiti da un secondo giro quando
        arriva un item "collection" reale (vedi persist_lookup_results).
        """
        cid = track.get("collectionId")
        if not cid:
            return None
        return {
            "wrapperType": "collection", "collectionId": cid,
            "collectionType": track.get("collectionType"), "artistId": track.get("artistId"),
            "amgArtistId": track.get("amgArtistId"),
            "artistName": track.get("collectionArtistName") or track.get("artistName"),
            "collectionName": track.get("collectionName"),
            "collectionCensoredName": track.get("collectionCensoredName"),
            "collectionExplicitness": track.get("collectionExplicitness"),
            "contentAdvisoryRating": track.get("contentAdvisoryRating"),
            "trackCount": track.get("trackCount"),
            "country": track.get("country"), "currency": track.get("currency"),
            "primaryGenreName": track.get("primaryGenreName"),
            "copyright": track.get("copyright"),
        }

    async def _existing_ids(self, table: str, column: str, ids: list) -> set:
        """Ritorna il sottoinsieme di `ids` presente in `table.column`. Solo nomi interni costanti."""
        if not ids:
            return set()
        res = await self.db_session.execute(
            text(f"SELECT {column} FROM {table} WHERE {column} = ANY(CAST(:ids AS BIGINT[]))"),
            {"ids": ids},
        )
        return {row[0] for row in res}

    async def _prepare_rows(self, album_dicts: list, track_dicts: list) -> tuple:
        """
        Rende i dati compatibili con le foreign key prima della scrittura:
        - aggiunge un album (da album_record_from_track) per le tracce il cui
          collectionId non e' nel batch ne' nel DB (FK tracks -> albums);
        - azzera artistId non presenti in apple_music_artists (FK -> artists,
          ON DELETE SET NULL). Lavora su copie: i dict del chiamante non
          vengono modificati.
        """
        album_dicts = [dict(a) for a in album_dicts]
        track_dicts = [dict(t) for t in track_dicts]

        batch_album_ids = {a["collectionId"] for a in album_dicts}
        needed = list({t["collectionId"] for t in track_dicts if t.get("collectionId")} - batch_album_ids)
        existing_albums = await self._existing_ids("apple_music_albums", "collection_id", needed)
        missing = set(needed) - existing_albums
        for t in track_dicts:
            cid = t.get("collectionId")
            if cid in missing and cid not in batch_album_ids:
                rec = self.album_record_from_track(t)
                if rec:
                    album_dicts.append(rec)
                    batch_album_ids.add(cid)

        rows = album_dicts + track_dicts
        artist_ids = list({r["artistId"] for r in rows if r.get("artistId")})
        known_artists = await self._existing_ids("apple_music_artists", "artist_id", artist_ids)
        for r in rows:
            if r.get("artistId") not in known_artists:
                r["artistId"] = None

        return album_dicts, track_dicts

    async def persist_lookup_results(self, results: list, known_isrc: str = "") -> None:
        if not self.db_session or not results:
            return
        try:
            album_dicts = [r for r in results if r.get("wrapperType") == "collection" and r.get("collectionId")]
            track_dicts = [r for r in results if r.get("wrapperType") == "track" and r.get("trackId")]
            album_dicts, track_dicts = await self._prepare_rows(album_dicts, track_dicts)

            # Estrai is_compilation / is_single da amp_metadata (JSONB AMP) solo
            # per gli album: le tracce NON devono salvarli nel DB record (spazio),
            # verranno presi dall'album in fase di tagging (vedi local_db_matcher).
            for a in album_dicts:
                if a.get("is_compilation") is None and a.get("is_single") is None:
                    amp_md = a.get("amp_metadata") or {}
                    if isinstance(amp_md, dict):
                        if a.get("is_compilation") is None and amp_md.get("isCompilation") is not None:
                            a["is_compilation"] = bool(amp_md["isCompilation"])
                        if a.get("is_single") is None and amp_md.get("isSingle") is not None:
                            a["is_single"] = bool(amp_md["isSingle"])

            for a in album_dicts:
                album = AppleMusicAlbum(
                    collection_id=a["collectionId"], wrapper_type=a.get("wrapperType"),
                    collection_type=a.get("collectionType") or "Album", artist_id=a.get("artistId"),
                    amg_artist_id=a.get("amgArtistId"),
                    artist_name=a.get("artistName"), collection_name=a.get("collectionName"),
                    collection_censored_name=a.get("collectionCensoredName"),
                    collection_explicitness=a.get("collectionExplicitness"),
                    content_advisory_rating=a.get("contentAdvisoryRating"),
                    track_count=a.get("trackCount"), country=a.get("country", self.country),
                    currency=a.get("currency"),
                    primary_genre_name=a.get("primaryGenreName"),
                    copyright=a.get("copyright"),
                    is_compilation=a.get("is_compilation"),
                    is_single=a.get("is_single"),
                )
                await AlbumService.save(self.db_session, album)

            if track_dicts:
                tracks = []
                for t in track_dicts:
                    track = AppleMusicTrack(
                        track_id=t["trackId"], artist_id=t.get("artistId"), collection_id=t.get("collectionId"),
                        artist_name=t.get("artistName"), collection_name=t.get("collectionName"),
                        collection_censored_name=t.get("collectionCensoredName"),
                        track_name=t.get("trackName"),
                        track_censored_name=t.get("trackCensoredName"),
                        collection_artist_name=t.get("collectionArtistName"),
                        wrapper_type=t.get("wrapperType"), kind=t.get("kind"),
                        track_explicitness=t.get("trackExplicitness"),
                        collection_explicitness=t.get("collectionExplicitness"),
                        content_advisory_rating=t.get("contentAdvisoryRating"),
                        disc_count=t.get("discCount"),
                        disc_number=t.get("discNumber"), track_count=t.get("trackCount"),
                        track_number=t.get("trackNumber"), track_time_millis=t.get("trackTimeMillis"),
                        country=t.get("country"), currency=t.get("currency"),
                        primary_genre_name=t.get("primaryGenreName"),
                        upc=t.get("upc"),
                        isrc=known_isrc.upper() if known_isrc else t.get("isrc"),
                    )
                    track.artwork_url = t.get("artworkUrl100")
                    tracks.append(track)
                await TrackService.bulk_upsert(self.db_session, tracks)
        except Exception as exc:
            self.logger.warning(f"[iTunes] Errore persistenza lookup results: {exc}", exc_info=True)
            try:
                await self.db_session.rollback()
            except Exception:
                self.logger.debug("[iTunes] rollback persist_lookup_results fallito", exc_info=True)

    async def persist_best_result(self, item: Optional[Dict], known_isrc: str = "") -> None:
        if not self.db_session or not item:
            return
        if item.get("wrapperType") != "track" or not item.get("trackId"):
            return
        album_record = self.album_record_from_track(item)
        if album_record:
            await self.persist_lookup_results([album_record], known_isrc=known_isrc)
        await self.persist_lookup_results([item], known_isrc=known_isrc)

    async def persist_track_isrc(self, track_id: int, isrc: str) -> None:
        """Aggiorna l'ISRC su una traccia già persistita. Non sovrascrive se già presente."""
        if not self.db_session or not track_id or not isrc:
            return
        try:
            from sqlalchemy import update
            stmt = (
                update(AppleMusicTrack)
                .where(AppleMusicTrack.track_id == track_id)
                .where(AppleMusicTrack.isrc.is_(None))
                .values(isrc=isrc.upper())
            )
            await self.db_session.execute(stmt)
            await self.db_session.commit()
            self.logger.debug(f"[iTunes] ISRC {isrc!r} → track_id={track_id}")
        except Exception as exc:
            self.logger.debug(f"[iTunes] persist_track_isrc fallito: {exc}")
            try:
                await self.db_session.rollback()
            except Exception:
                self.logger.debug("[iTunes] rollback persist_track_isrc fallito", exc_info=True)