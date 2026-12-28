"""Workout plans, their exercises, the sessions logged against them and the logged sets."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class WorkoutPlan(Base):
    __tablename__ = "workout_plans"
    __table_args__ = (
        Index("ix_workout_plans_user_id_created_at", "user_id", text("created_at DESC")),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    source_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("agent_runs.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    title: Mapped[str] = mapped_column(String(80), nullable=False)
    token: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    exercises: Mapped[list["WorkoutExercise"]] = relationship(
        back_populates="plan",
        order_by="WorkoutExercise.position",
        cascade="all, delete-orphan",
    )


class WorkoutExercise(Base):
    __tablename__ = "workout_exercises"
    __table_args__ = (
        UniqueConstraint("plan_id", "position", name="uq_workout_exercises_plan_position"),
        CheckConstraint("position >= 1", name="position_positive"),
        CheckConstraint("kind IN ('reps', 'time')", name="kind"),
        CheckConstraint("sets IS NULL OR (sets >= 1 AND sets <= 20)", name="sets_range"),
        CheckConstraint(
            "reps_min IS NULL OR (reps_min >= 1 AND reps_min <= 100)", name="reps_min_range"
        ),
        CheckConstraint(
            "reps_max IS NULL OR (reps_max >= 1 AND reps_max <= 100)", name="reps_max_range"
        ),
        CheckConstraint(
            "reps_min IS NULL OR reps_max IS NULL OR reps_max >= reps_min", name="reps_range"
        ),
        CheckConstraint("seconds IS NULL OR (seconds >= 1 AND seconds <= 3600)", name="seconds"),
        CheckConstraint("load_kg IS NULL OR (load_kg >= 0 AND load_kg <= 500)", name="load_kg"),
        CheckConstraint("rest_s IS NULL OR (rest_s >= 0 AND rest_s <= 900)", name="rest_s"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workout_plans.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    # Normalized name (`casefold`, trimmed, inner whitespace collapsed) used by the insights.
    # casefold() can expand a character up to 3 ("ß" -> "ss", ligatures): 3 x the 60-char name.
    name_key: Mapped[str] = mapped_column(String(180), nullable=False)
    notes: Mapped[str | None] = mapped_column(String(300), nullable=True)
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    sets: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reps_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reps_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    load_kg: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    rest_s: Mapped[int | None] = mapped_column(Integer, nullable=True)

    plan: Mapped[WorkoutPlan] = relationship(back_populates="exercises")


class WorkoutSession(Base):
    __tablename__ = "workout_sessions"
    __table_args__ = (
        CheckConstraint("status IN ('in_progress', 'completed')", name="status"),
        Index(
            "ux_workout_sessions_in_progress_plan",
            "plan_id",
            unique=True,
            postgresql_where=text("status = 'in_progress'"),
        ),
        Index("ix_workout_sessions_plan_id_started_at", "plan_id", text("started_at DESC")),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workout_plans.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="in_progress")
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class WorkoutSet(Base):
    __tablename__ = "workout_sets"
    __table_args__ = (
        UniqueConstraint("session_id", "exercise_id", "set_no", name="uq_workout_sets_session_set"),
        CheckConstraint("set_no >= 1", name="set_no_positive"),
        CheckConstraint("reps IS NULL OR (reps >= 1 AND reps <= 100)", name="reps_range"),
        CheckConstraint("seconds IS NULL OR (seconds >= 1 AND seconds <= 3600)", name="seconds"),
        CheckConstraint("load_kg IS NULL OR (load_kg >= 0 AND load_kg <= 500)", name="load_kg"),
        Index("ix_workout_sets_session_id_exercise_id", "session_id", "exercise_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workout_sessions.id", ondelete="CASCADE"), nullable=False
    )
    exercise_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workout_exercises.id", ondelete="CASCADE"), nullable=False
    )
    set_no: Mapped[int] = mapped_column(Integer, nullable=False)
    reps: Mapped[int | None] = mapped_column(Integer, nullable=True)
    seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    load_kg: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    logged_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
