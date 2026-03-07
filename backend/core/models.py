from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from db import Base


class InterviewState(str, Enum):
    IDLE = "IDLE"
    INTRO = "INTRO"
    PROBLEM_STATEMENT = "PROBLEM_STATEMENT"
    CLARIFICATION = "CLARIFICATION"
    HIGH_LEVEL_DESIGN = "HIGH_LEVEL_DESIGN"
    DEEP_DIVE = "DEEP_DIVE"
    TRADEOFFS = "TRADEOFFS"
    WRAP_UP = "WRAP_UP"
    COMPLETE = "COMPLETE"


@dataclass
class ScorecardResult:
    overall_score: float
    duration_seconds: int
    categories: dict[str, float]
    strengths: list[str]
    improvements: list[str]
    summary: str


class SessionORM(Base):
    __tablename__ = "sessions"

    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    guest_id: Mapped[str] = mapped_column(String(64), index=True)
    problem_id: Mapped[str] = mapped_column(String(64), index=True)
    state: Mapped[str] = mapped_column(String(32), default=InterviewState.IDLE.value)
    transcript_history: Mapped[list] = mapped_column(JSON, default=list)
    canvas_snapshots: Mapped[list] = mapped_column(JSON, default=list)
    rubric_scores: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_active_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class ScorecardORM(Base):
    __tablename__ = "scorecards"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("sessions.session_id", ondelete="CASCADE"),
        unique=True,
        index=True,
    )
    overall_score: Mapped[float] = mapped_column(Float)
    duration_seconds: Mapped[int] = mapped_column(Integer)
    categories: Mapped[dict] = mapped_column(JSON, default=dict)
    strengths: Mapped[list] = mapped_column(JSON, default=list)
    improvements: Mapped[list] = mapped_column(JSON, default=list)
    summary: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
