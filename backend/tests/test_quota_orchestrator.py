from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import tempfile
import unittest

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from core.models import Base, InterviewState
from core.orchestrator import InterviewOrchestrator
from repositories.session_repo import SessionRepository


class SessionQuotaRepositoryTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_file = Path(self.tmp.name) / "test.db"
        self.engine = create_async_engine(f"sqlite+aiosqlite:///{self.db_file}")
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.session_maker = async_sessionmaker(bind=self.engine, expire_on_commit=False)
        self.repo = SessionRepository()

    async def asyncTearDown(self) -> None:
        await self.engine.dispose()
        self.tmp.cleanup()

    async def test_grace_clarification_does_not_decrement_paid_quota(self) -> None:
        async with self.session_maker() as db:
            session = await self.repo.create_session(db=db, problem_id="p1")
            before = await self.repo.get_budget_snapshot(db=db, session_id=session.session_id)
            assert before is not None

            ok, mode, after = await self.repo.consume_call(
                db=db,
                session_id=session.session_id,
                reason="clarification",
            )

            self.assertTrue(ok)
            self.assertEqual(mode, "grace")
            assert after is not None
            self.assertEqual(after.insight_quota_remaining, before.insight_quota_remaining)
            self.assertEqual(after.grace_clarifications_remaining, before.grace_clarifications_remaining - 1)

    async def test_reserved_summary_is_protected_from_auto_usage(self) -> None:
        async with self.session_maker() as db:
            session = await self.repo.create_session(db=db, problem_id="p1")
            # Spend all paid quota until only reserved call remains.
            for _ in range(max(0, session.insight_quota_total - session.reserved_summary_calls)):
                ok, _, _ = await self.repo.consume_call(
                    db=db,
                    session_id=session.session_id,
                    reason="auto",
                )
                self.assertTrue(ok)

            ok, blocked, snapshot = await self.repo.consume_call(
                db=db,
                session_id=session.session_id,
                reason="auto",
            )
            self.assertFalse(ok)
            self.assertEqual(blocked, "quota_exhausted")
            assert snapshot is not None
            self.assertEqual(snapshot.insight_quota_remaining, snapshot.reserved_summary_calls)

    async def test_summary_consumes_reserved_slot_once(self) -> None:
        async with self.session_maker() as db:
            session = await self.repo.create_session(db=db, problem_id="p1")
            # Drain non-reserved calls.
            for _ in range(max(0, session.insight_quota_total - session.reserved_summary_calls)):
                ok, _, _ = await self.repo.consume_call(
                    db=db,
                    session_id=session.session_id,
                    reason="auto",
                )
                self.assertTrue(ok)

            ok, mode, snapshot = await self.repo.consume_call(
                db=db,
                session_id=session.session_id,
                reason="summary",
            )
            self.assertTrue(ok)
            self.assertEqual(mode, "paid")
            assert snapshot is not None
            self.assertEqual(snapshot.reserved_summary_calls, 0)


@dataclass
class _Clock:
    value: float

    def now(self) -> float:
        return self.value


class OrchestratorFallbackTest(unittest.IsolatedAsyncioTestCase):
    async def test_fallback_invokes_after_idle(self) -> None:
        sent: list[dict] = []
        clock = _Clock(value=500.0)

        async def send_json(msg: dict) -> None:
            sent.append(msg)

        async def complete(system_prompt: str, context: dict) -> str:
            return "Fallback prompt"

        async def quota_consumer(kind: str) -> dict:
            return {
                "allowed": True,
                "mode": "paid",
                "status": {
                    "duration_minutes": 45,
                    "insight_quota_total": 30,
                    "insight_quota_remaining": 29,
                    "reserved_summary_calls": 1,
                    "grace_clarifications_remaining": 1,
                    "auto_insights_paused_until": None,
                },
            }

        orchestrator = InterviewOrchestrator(
            session_id="s1",
            problem={"id": "p1", "title": "Problem"},
            send_json=send_json,
            gemini=type("Gemini", (), {"complete": staticmethod(complete)})(),
            quota_consumer=quota_consumer,
            now_fn=clock.now,
        )
        orchestrator._last_llm_call_ts = 100.0
        orchestrator._last_speech_ts = 100.0

        await orchestrator.maybe_invoke_fallback()
        self.assertTrue(any(msg.get("type") == "ai_text" for msg in sent))

    async def test_fallback_does_not_run_while_waiting_for_end(self) -> None:
        sent: list[dict] = []
        clock = _Clock(value=500.0)

        async def send_json(msg: dict) -> None:
            sent.append(msg)

        async def complete(system_prompt: str, context: dict) -> str:
            return "Should not happen"

        async def quota_consumer(kind: str) -> dict:
            return {"allowed": True, "mode": "paid", "status": {}}

        orchestrator = InterviewOrchestrator(
            session_id="s1",
            problem={"id": "p1", "title": "Problem"},
            send_json=send_json,
            gemini=type("Gemini", (), {"complete": staticmethod(complete)})(),
            quota_consumer=quota_consumer,
            now_fn=clock.now,
        )
        orchestrator._last_llm_call_ts = 100.0
        orchestrator._last_speech_ts = 100.0
        orchestrator.controller_state = orchestrator.controller_state.WAITING_FOR_END

        await orchestrator.maybe_invoke_fallback()
        self.assertFalse(any(msg.get("type") == "ai_text" for msg in sent))


class OrchestratorContextShapeTest(unittest.TestCase):
    def test_context_uses_window_and_summary_not_full_history(self) -> None:
        async def send_json(_: dict) -> None:
            return None

        async def complete(system_prompt: str, context: dict) -> str:
            return "ok"

        orchestrator = InterviewOrchestrator(
            session_id="s1",
            problem={"id": "p1", "title": "Problem"},
            send_json=send_json,
            gemini=type("Gemini", (), {"complete": staticmethod(complete)})(),
        )
        orchestrator.interview_state = InterviewState.CLARIFICATION
        orchestrator.transcript_history = [
            type("T", (), {"role": "user", "text": "one", "timestamp": 1.0})(),
            type("T", (), {"role": "ai", "text": "two", "timestamp": 2.0})(),
            type("T", (), {"role": "user", "text": "three", "timestamp": 3.0})(),
            type("T", (), {"role": "ai", "text": "four", "timestamp": 4.0})(),
            type("T", (), {"role": "user", "text": "five", "timestamp": 5.0})(),
        ]

        context = orchestrator._build_context(pending_user_text="latest")
        self.assertIn("transcript_window", context)
        self.assertIn("transcript_summary", context)
        self.assertNotIn("transcript_history", context)


if __name__ == "__main__":
    unittest.main()
