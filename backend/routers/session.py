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


class CreateSessionResponse(BaseModel):
    session_id: str
    guest_id: str
    problem_id: str


@router.post("/session", response_model=CreateSessionResponse, status_code=status.HTTP_201_CREATED)
async def create_session(payload: CreateSessionRequest, db: AsyncSession = Depends(get_db)) -> CreateSessionResponse:
    valid_problem_ids = {problem["id"] for problem in PROBLEMS}
    if payload.problem_id not in valid_problem_ids:
        raise HTTPException(status_code=404, detail="problem_id not found")

    created = await repo.create_session(db=db, problem_id=payload.problem_id)
    return CreateSessionResponse(
        session_id=created.session_id,
        guest_id=created.guest_id,
        problem_id=created.problem_id,
    )
