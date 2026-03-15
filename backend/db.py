from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase


load_dotenv()


@dataclass(frozen=True)
class Settings:
    app_env: str
    database_url: str
    max_concurrent_sessions: int
    session_timeout_seconds: int
    context_compaction_token_threshold: int
    context_recent_events_limit: int
    default_session_duration_minutes: int
    default_insight_quota_total: int
    default_reserved_summary_calls: int
    default_grace_clarifications: int


class Base(DeclarativeBase):
    pass


def _default_sqlite_url() -> str:
    # Pin DB location to backend/data to avoid ambiguity when running from repo root.
    backend_root = Path(__file__).resolve().parent
    db_path = backend_root / "data" / "ai_interviewer.db"
    return f"sqlite+aiosqlite:///{db_path.as_posix()}"


def get_settings() -> Settings:
    return Settings(
        app_env=os.getenv("APP_ENV", "development"),
        database_url=os.getenv("DATABASE_URL", _default_sqlite_url()),
        max_concurrent_sessions=int(os.getenv("MAX_CONCURRENT_SESSIONS", "5")),
        session_timeout_seconds=int(os.getenv("SESSION_TIMEOUT_SECONDS", "3600")),
        context_compaction_token_threshold=int(
            os.getenv("CONTEXT_COMPACTION_TOKEN_THRESHOLD", "6000")
        ),
        context_recent_events_limit=int(os.getenv("CONTEXT_RECENT_EVENTS_LIMIT", "300")),
        default_session_duration_minutes=int(os.getenv("DEFAULT_SESSION_DURATION_MINUTES", "45")),
        default_insight_quota_total=int(os.getenv("DEFAULT_INSIGHT_QUOTA_TOTAL", "30")),
        default_reserved_summary_calls=int(os.getenv("DEFAULT_RESERVED_SUMMARY_CALLS", "1")),
        default_grace_clarifications=int(os.getenv("DEFAULT_GRACE_CLARIFICATIONS", "1")),
    )


settings = get_settings()

# Ensure local SQLite parent directory exists for MVP dev environments.
if settings.database_url.startswith("sqlite"):
    db_path = settings.database_url.split("///", maxsplit=1)[-1]
    if db_path and db_path != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)


engine = create_async_engine(settings.database_url, future=True)
AsyncSessionLocal = async_sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


async def get_db() -> AsyncSession:
    async with AsyncSessionLocal() as session:
        yield session


async def init_db() -> None:
    # Import models before create_all so SQLAlchemy metadata is registered.
    from core import models  # noqa: F401

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
