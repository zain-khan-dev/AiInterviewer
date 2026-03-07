from __future__ import annotations

from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.models import InterviewState, ScorecardORM, ScorecardResult, SessionORM


class SessionRepository:
    async def create_session(self, db: AsyncSession, problem_id: str) -> SessionORM:
        session = SessionORM(
            session_id=uuid4().hex,
            guest_id=f"g-{uuid4().hex[:12]}",
            problem_id=problem_id,
            state=InterviewState.IDLE.value,
            transcript_history=[],
            canvas_snapshots=[],
            rubric_scores={},
        )
        db.add(session)
        await db.commit()
        await db.refresh(session)
        return session

    async def get_session(self, db: AsyncSession, session_id: str) -> SessionORM | None:
        result = await db.execute(select(SessionORM).where(SessionORM.session_id == session_id))
        return result.scalar_one_or_none()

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
