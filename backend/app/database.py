from __future__ import annotations
import logging
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from app.config import settings

logger = logging.getLogger("mcaffeine_po.db")


def _prepare_async_db_url(raw_url: str) -> tuple[str, dict]:
    """Convert standard postgres:// or postgresql:// URLs to asyncpg format with SSL."""
    if not raw_url:
        return "postgresql+asyncpg://localhost:5432/postgres", {}

    if raw_url.startswith("postgres://"):
        raw_url = raw_url.replace("postgres://", "postgresql+asyncpg://", 1)
    elif raw_url.startswith("postgresql://") and "+asyncpg" not in raw_url:
        raw_url = raw_url.replace("postgresql://", "postgresql+asyncpg://", 1)

    if not raw_url.startswith("postgresql+asyncpg://"):
        return raw_url, {}

    parsed = urlparse(raw_url)
    query_params = dict(parse_qsl(parsed.query))
    sslmode = query_params.pop("sslmode", None)
    query_params.pop("channel_binding", None)

    clean_url = urlunparse(parsed._replace(query=urlencode(query_params)))
    connect_args = {}
    if sslmode and sslmode != "disable":
        connect_args["ssl"] = True
    return clean_url, connect_args


db_url, connect_args = _prepare_async_db_url(settings.DATABASE_URL)

engine = create_async_engine(
    db_url,
    echo=False,
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=5,
    connect_args=connect_args,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    pass


async def get_db():
    async with AsyncSessionLocal() as session:
        yield session


async def check_db_connection() -> bool:
    if not settings.DATABASE_URL:
        logger.warning("Health check failed: DATABASE_URL is not configured.")
        return False
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception as exc:
        logger.error("Health check database ping failed: %s", str(exc))
        return False
