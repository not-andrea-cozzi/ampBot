from typing import Any, Dict, Optional
from datetime import datetime
from sqlalchemy import BigInteger, DateTime, JSON, String, text
from sqlalchemy.orm import Mapped, mapped_column

from bot.database.models.base import Base


class DeezerAlbumMeta(Base):
    __tablename__ = 'deezer_album_cache'

    deezer_album_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    upc: Mapped[Optional[str]] = mapped_column(String(20))
    fetched_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, server_default=text("CURRENT_TIMESTAMP")
    )
