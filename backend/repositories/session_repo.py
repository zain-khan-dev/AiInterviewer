from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from sqlalchemy import func
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.models import (
    InterviewState,
    ScorecardORM,
    ScorecardResult,
    SessionCompactionORM,
    SessionEventORM,
    SessionORM,
)
from db import settings


@dataclass
class SessionBudgetSnapshot:
    session_id: str
    duration_minutes: int
    insight_quota_total: int
    insight_quota_remaining: int
    reserved_summary_calls: int
    grace_clarifications_remaining: int
    auto_insights_paused_until: str | None

    def to_dict(self) -> dict[str, int | str | None]:
        return {
            "session_id": self.session_id,
            "duration_minutes": self.duration_minutes,
            "insight_quota_total": self.insight_quota_total,
            "insight_quota_remaining": self.insight_quota_remaining,
            "reserved_summary_calls": self.reserved_summary_calls,
            "grace_clarifications_remaining": self.grace_clarifications_remaining,
            "auto_insights_paused_until": self.auto_insights_paused_until,
        }


class SessionRepository:
    async def create_session(
        self,
        db: AsyncSession,
        problem_id: str,
        duration_minutes: int | None = None,
        insight_quota_total: int | None = None,
        reserved_summary_calls: int | None = None,
        grace_clarifications_remaining: int | None = None,
    ) -> SessionORM:
        configured_duration = duration_minutes or settings.default_session_duration_minutes
        configured_quota = insight_quota_total or settings.default_insight_quota_total
        configured_reserved_summary = (
            reserved_summary_calls
            if reserved_summary_calls is not None
            else settings.default_reserved_summary_calls
        )
        configured_grace_clarifications = (
            grace_clarifications_remaining
            if grace_clarifications_remaining is not None
            else settings.default_grace_clarifications
        )
        session = SessionORM(
            session_id=uuid4().hex,
            guest_id=f"g-{uuid4().hex[:12]}",
            problem_id=problem_id,
            state=InterviewState.IDLE.value,
            transcript_history=[],
            canvas_snapshots=[],
            rubric_scores={},
            duration_minutes=configured_duration,
            insight_quota_total=configured_quota,
            insight_quota_remaining=configured_quota,
            reserved_summary_calls=configured_reserved_summary,
            grace_clarifications_remaining=configured_grace_clarifications,
        )
        db.add(session)
        await db.commit()
        await db.refresh(session)
        return session

    async def get_session(self, db: AsyncSession, session_id: str) -> SessionORM | None:
        result = await db.execute(select(SessionORM).where(SessionORM.session_id == session_id))
        return result.scalar_one_or_none()

    async def get_budget_snapshot(
        self,
        db: AsyncSession,
        session_id: str,
    ) -> SessionBudgetSnapshot | None:
        session = await self.get_session(db=db, session_id=session_id)
        if not session:
            return None
        return _to_budget_snapshot(session)

    async def pause_auto_insights(
        self,
        db: AsyncSession,
        session_id: str,
        minutes: int,
    ) -> SessionBudgetSnapshot | None:
        paused_until = datetime.now(timezone.utc) + timedelta(minutes=minutes)
        result = await db.execute(
            update(SessionORM)
            .where(SessionORM.session_id == session_id)
            .values(auto_insights_paused_until=paused_until)
        )
        if result.rowcount == 0:
            await db.rollback()
            return None
        await db.commit()
        return await self.get_budget_snapshot(db=db, session_id=session_id)

    async def can_invoke(
        self,
        db: AsyncSession,
        session_id: str,
        reason: str,
    ) -> tuple[bool, str, SessionBudgetSnapshot | None]:
        snapshot = await self.get_budget_snapshot(db=db, session_id=session_id)
        if not snapshot:
            return False, "session_not_found", None
        now = datetime.now(timezone.utc)
        if reason == "auto":
            if snapshot.auto_insights_paused_until:
                paused_until = datetime.fromisoformat(snapshot.auto_insights_paused_until)
                if paused_until > now:
                    return False, "auto_paused", snapshot
        if reason == "clarification" and snapshot.grace_clarifications_remaining > 0:
            return True, "grace", snapshot
        if reason == "summary":
            if snapshot.insight_quota_remaining <= 0:
                return False, "quota_exhausted", snapshot
            if snapshot.reserved_summary_calls <= 0:
                return False, "no_reserved_summary", snapshot
            return True, "paid", snapshot
        usable_paid = snapshot.insight_quota_remaining - snapshot.reserved_summary_calls
        if usable_paid <= 0:
            return False, "quota_exhausted", snapshot
        return True, "paid", snapshot

    async def consume_call(
        self,
        db: AsyncSession,
        session_id: str,
        reason: str,
    ) -> tuple[bool, str, SessionBudgetSnapshot | None]:
        allowed, mode, _ = await self.can_invoke(db=db, session_id=session_id, reason=reason)
        if not allowed:
            snapshot = await self.get_budget_snapshot(db=db, session_id=session_id)
            return False, mode, snapshot

        if reason == "clarification" and mode == "grace":
            result = await db.execute(
                update(SessionORM)
                .where(
                    SessionORM.session_id == session_id,
                    SessionORM.grace_clarifications_remaining > 0,
                )
                .values(
                    grace_clarifications_remaining=SessionORM.grace_clarifications_remaining - 1,
                )
            )
        elif reason == "summary":
            result = await db.execute(
                update(SessionORM)
                .where(
                    SessionORM.session_id == session_id,
                    SessionORM.insight_quota_remaining > 0,
                    SessionORM.reserved_summary_calls > 0,
                )
                .values(
                    insight_quota_remaining=SessionORM.insight_quota_remaining - 1,
                    reserved_summary_calls=SessionORM.reserved_summary_calls - 1,
                )
            )
        else:
            result = await db.execute(
                update(SessionORM)
                .where(
                    SessionORM.session_id == session_id,
                    SessionORM.insight_quota_remaining - SessionORM.reserved_summary_calls > 0,
                )
                .values(
                    insight_quota_remaining=SessionORM.insight_quota_remaining - 1,
                )
            )

        if result.rowcount == 0:
            await db.rollback()
            snapshot = await self.get_budget_snapshot(db=db, session_id=session_id)
            return False, "race_lost", snapshot
        await db.commit()
        snapshot = await self.get_budget_snapshot(db=db, session_id=session_id)
        return True, mode, snapshot

    async def save_scorecard(
        self,
        db: AsyncSession,
        session_id: str,
        result: ScorecardResult,
    ) -> ScorecardORM:
        existing = await db.execute(select(ScorecardORM).where(ScorecardORM.session_id == session_id))
        scorecard = existing.scalar_one_or_none()

        if scorecard is None:
            scorecard = ScorecardORM(
                session_id=session_id,
                overall_score=result.overall_score,
                duration_seconds=result.duration_seconds,
                categories=result.categories,
                strengths=result.strengths,
                improvements=result.improvements,
                summary=result.summary,
            )
            db.add(scorecard)
        else:
            scorecard.overall_score = result.overall_score
            scorecard.duration_seconds = result.duration_seconds
            scorecard.categories = result.categories
            scorecard.strengths = result.strengths
            scorecard.improvements = result.improvements
            scorecard.summary = result.summary

        await db.commit()
        await db.refresh(scorecard)
        return scorecard

    async def get_scorecard(self, db: AsyncSession, session_id: str) -> ScorecardORM | None:
        result = await db.execute(select(ScorecardORM).where(ScorecardORM.session_id == session_id))
        return result.scalar_one_or_none()

    async def append_event(
        self,
        db: AsyncSession,
        session_id: str,
        event_type: str,
        payload: dict,
    ) -> int:
        max_attempts = 3
        for attempt in range(max_attempts):
            max_seq_result = await db.execute(
                select(func.max(SessionEventORM.seq)).where(SessionEventORM.session_id == session_id)
            )
            max_seq = max_seq_result.scalar_one_or_none() or 0
            next_seq = int(max_seq) + 1

            event = SessionEventORM(
                session_id=session_id,
                seq=next_seq,
                event_type=event_type,
                payload_json=payload,
            )
            db.add(event)
            try:
                await db.commit()
                return next_seq
            except IntegrityError:
                await db.rollback()
                if attempt == max_attempts - 1:
                    raise

        raise RuntimeError("Failed to append event after retries")

    async def get_events_after(
        self,
        db: AsyncSession,
        session_id: str,
        after_seq: int,
        limit: int,
    ) -> list[SessionEventORM]:
        result = await db.execute(
            select(SessionEventORM)
            .where(
                SessionEventORM.session_id == session_id,
                SessionEventORM.seq > after_seq,
            )
            .order_by(SessionEventORM.seq.asc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_last_event_seq(self, db: AsyncSession, session_id: str) -> int:
        result = await db.execute(
            select(func.max(SessionEventORM.seq)).where(SessionEventORM.session_id == session_id)
        )
        return int(result.scalar_one_or_none() or 0)

    async def get_latest_compaction(
        self,
        db: AsyncSession,
        session_id: str,
    ) -> SessionCompactionORM | None:
        result = await db.execute(
            select(SessionCompactionORM)
            .where(SessionCompactionORM.session_id == session_id)
            .order_by(SessionCompactionORM.up_to_seq.desc(), SessionCompactionORM.id.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def save_compaction(
        self,
        db: AsyncSession,
        session_id: str,
        up_to_seq: int,
        summary_text: str,
        summary_json: dict,
        token_estimate: int,
    ) -> SessionCompactionORM:
        compaction = SessionCompactionORM(
            session_id=session_id,
            up_to_seq=up_to_seq,
            summary_text=summary_text,
            summary_json=summary_json,
            token_estimate=token_estimate,
        )
        db.add(compaction)
        await db.commit()
        await db.refresh(compaction)
        return compaction


def _to_budget_snapshot(session: SessionORM) -> SessionBudgetSnapshot:
    paused_until = (
        session.auto_insights_paused_until.isoformat()
        if session.auto_insights_paused_until
        else None
    )
    return SessionBudgetSnapshot(
        session_id=session.session_id,
        duration_minutes=session.duration_minutes,
        insight_quota_total=session.insight_quota_total,
        insight_quota_remaining=session.insight_quota_remaining,
        reserved_summary_calls=session.reserved_summary_calls,
        grace_clarifications_remaining=session.grace_clarifications_remaining,
        auto_insights_paused_until=paused_until,
    )
