from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from db import get_db
from repositories.session_repo import SessionRepository

router = APIRouter(tags=["scorecard"])
repo = SessionRepository()


@router.get("/session/{session_id}/scorecard")
async def get_session_scorecard(session_id: str, db: AsyncSession = Depends(get_db)) -> dict:
    scorecard = await repo.get_scorecard(db=db, session_id=session_id)
    if scorecard is None:
        raise HTTPException(status_code=404, detail="scorecard not found")

    return {
        "overall_score": scorecard.overall_score,
        "duration_seconds": scorecard.duration_seconds,
        "categories": scorecard.categories,
        "strengths": scorecard.strengths,
        "improvements": scorecard.improvements,
        "summary": scorecard.summary,
    }
