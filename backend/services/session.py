from __future__ import annotations

from datetime import datetime, timezone, timedelta
from typing import Any, Callable, Awaitable

from sqlalchemy import delete

from db import AsyncSessionLocal, settings
from repositories.session_repo import SessionRepository


repo = SessionRepository()


class SessionStore:
    """High-level session store used by routers and orchestrator.

    Provides convenience wrappers around `SessionRepository` and creates the
    async callbacks the `Orchestrator` expects for quota and event persistence.
    """

    async def create(self, problem_id: str, **kwargs: Any):
        async with AsyncSessionLocal() as db:
            return await repo.create_session(db=db, problem_id=problem_id, **kwargs)

    async def get(self, session_id: str):
        async with AsyncSessionLocal() as db:
            return await repo.get_session(db=db, session_id=session_id)

    async def delete(self, session_id: str) -> bool:
        async with AsyncSessionLocal() as db:
            result = await db.execute(delete(repo.SessionORM).where(repo.SessionORM.session_id == session_id))
            await db.commit()
            return result.rowcount > 0

    async def cleanup_expired(self) -> int:
        """Remove sessions that have been inactive longer than configured timeout.

        Returns the number of removed sessions.
        """
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=settings.session_timeout_seconds)
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                delete(repo.SessionORM).where(repo.SessionORM.last_active_at < cutoff)
            )
            await db.commit()
            return result.rowcount or 0

    def make_quota_consumer(self, session_id: str) -> Callable[[str], Awaitable[dict[str, Any]]]:
        """Return an async function suitable as `quota_consumer(invocation_kind)`.

        The returned dict matches the orchestrator expectation: at minimum it
        contains 'allowed': bool and 'status': str. When allowed, it also
        includes the 'mode' and a 'status' snapshot.
        """

        async def _consumer(invocation_kind: str) -> dict[str, Any]:
            async with AsyncSessionLocal() as db:
                allowed, status, snapshot = await repo.consume_call(
                    db=db, session_id=session_id, reason=invocation_kind
                )
                out = {"allowed": bool(allowed), "status": status}
                if allowed:
                    out["mode"] = status
                if snapshot:
                    out["snapshot"] = snapshot.to_dict()
                return out

        return _consumer

    def make_quota_reader(self, session_id: str) -> Callable[[], Awaitable[dict | None]]:
        async def _reader() -> dict | None:
            async with AsyncSessionLocal() as db:
                snapshot = await repo.get_budget_snapshot(db=db, session_id=session_id)
                return snapshot.to_dict() if snapshot else None

        return _reader

    def make_event_sink(self, session_id: str) -> Callable[[str, dict], Awaitable[None]]:
        async def _sink(event_type: str, payload: dict) -> None:
            async with AsyncSessionLocal() as db:
                try:
                    await repo.append_event(db=db, session_id=session_id, event_type=event_type, payload=payload)
                except Exception:
                    # Failure to persist an event should not crash orchestrator; log in production.
                    return

        return _sink


session_store = SessionStore()
