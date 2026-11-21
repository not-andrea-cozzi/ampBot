from __future__ import annotations

import os
from typing import AsyncGenerator, Optional

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from bot.database.models import Base

# Nota: unica lettura diretta da os.environ tollerata (documentata in AGENTS.md).
# L'orchestratore può comunque passare un URL esplicito da ConfigLoader.
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://user:password@localhost:5432/songdb",
)


def create_engine(
    database_url: Optional[str] = None,
    *,
    pool_size: int = 5,
    max_overflow: int = 5,
    pool_recycle: int = 3600,
) -> AsyncEngine:
    """
    Crea un engine async con un pool dimensionato per l'esecuzione concorrente.

    Un solo engine per processo (o per run) è sufficiente: le sessioni sono
    per-song e vengono chiuse alla fine di ogni brano. Creare un engine per
    ogni song (comportamento v1) significava aprire/chiudere un pool per brano.

    Normalizza l'URL per SQLAlchemy async: ``postgresql://`` diventa
    ``postgresql+psycopg://`` (driver async richiesto da ``create_async_engine``).
    """
    url = database_url or DATABASE_URL
    if url and url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)

    return create_async_engine(
        url,
        echo=False,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_recycle=pool_recycle,
        pool_pre_ping=True,
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Session factory legata all'engine fornito (una sessione per song)."""
    return async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )


# ----------------------------------------------------------------------
# Compatibilità: engine/sessione globali usati dal codice esistente.
# ----------------------------------------------------------------------
engine = create_engine(pool_size=10, max_overflow=20)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def init_db():
    """
    Inizializza il database creando le tabelle se non esistono.
    """
    async with engine.begin() as conn:
        # run_sync esegue l'operazione sincrona in un thread executor separato
        await conn.run_sync(Base.metadata.create_all)


async def dispose_db():
    """Chiude l'engine e rilascia tutte le connessioni del pool."""
    await engine.dispose()
