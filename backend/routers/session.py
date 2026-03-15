from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from data.problems import PROBLEMS
from db import get_db
from repositories.session_repo import SessionRepository

router = APIRouter(tags=["session"])
repo = SessionRepository()


class CreateSessionRequest(BaseModel):
    problem_id: str
    duration_minutes: int | None = None
    insight_quota_total: int | None = None


class CreateSessionResponse(BaseModel):
    session_id: str
    guest_id: str
    problem_id: str
    duration_minutes: int
    insight_quota_total: int
    insight_quota_remaining: int
    reserved_summary_calls: int
    grace_clarifications_remaining: int


@router.post("/session", response_model=CreateSessionResponse, status_code=status.HTTP_201_CREATED)
async def create_session(payload: CreateSessionRequest, db: AsyncSession = Depends(get_db)) -> CreateSessionResponse:
    valid_problem_ids = {problem["id"] for problem in PROBLEMS}
    if payload.problem_id not in valid_problem_ids:
        raise HTTPException(status_code=404, detail="problem_id not found")

    created = await repo.create_session(
        db=db,
        problem_id=payload.problem_id,
        duration_minutes=payload.duration_minutes,
        insight_quota_total=payload.insight_quota_total,
    )
    return CreateSessionResponse(
        session_id=created.session_id,
        guest_id=created.guest_id,
        problem_id=created.problem_id,
        duration_minutes=created.duration_minutes,
        insight_quota_total=created.insight_quota_total,
        insight_quota_remaining=created.insight_quota_remaining,
        reserved_summary_calls=created.reserved_summary_calls,
        grace_clarifications_remaining=created.grace_clarifications_remaining,
    )
