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
    duration_minutes: Mapped[int] = mapped_column(Integer, default=45)
    insight_quota_total: Mapped[int] = mapped_column(Integer, default=30)
    insight_quota_remaining: Mapped[int] = mapped_column(Integer, default=30)
    reserved_summary_calls: Mapped[int] = mapped_column(Integer, default=1)
    grace_clarifications_remaining: Mapped[int] = mapped_column(Integer, default=1)
    auto_insights_paused_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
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


class SessionEventORM(Base):
    __tablename__ = "session_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("sessions.session_id", ondelete="CASCADE"),
        index=True,
    )
    seq: Mapped[int] = mapped_column(Integer)
    event_type: Mapped[str] = mapped_column(String(64), index=True)
    payload_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SessionCompactionORM(Base):
    __tablename__ = "session_compactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("sessions.session_id", ondelete="CASCADE"),
        index=True,
    )
    up_to_seq: Mapped[int] = mapped_column(Integer)
    summary_text: Mapped[str] = mapped_column(Text)
    summary_json: Mapped[dict] = mapped_column(JSON, default=dict)
    token_estimate: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
