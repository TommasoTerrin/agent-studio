"""workout tables

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-23 15:17:39.566434

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the workout plans, exercises, sessions and logged sets tables."""
    op.create_table(
        "workout_plans",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("source_run_id", sa.UUID(), nullable=False),
        sa.Column("title", sa.String(length=80), nullable=False),
        sa.Column("token", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["source_run_id"],
            ["agent_runs.id"],
            name=op.f("fk_workout_plans_source_run_id_agent_runs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_workout_plans_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workout_plans")),
        sa.UniqueConstraint("source_run_id", name=op.f("uq_workout_plans_source_run_id")),
        sa.UniqueConstraint("token", name=op.f("uq_workout_plans_token")),
    )
    op.create_index(
        "ix_workout_plans_user_id_created_at",
        "workout_plans",
        ["user_id", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_table(
        "workout_exercises",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("plan_id", sa.UUID(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("name_key", sa.String(length=60), nullable=False),
        sa.Column("notes", sa.String(length=300), nullable=True),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("sets", sa.Integer(), nullable=True),
        sa.Column("reps_min", sa.Integer(), nullable=True),
        sa.Column("reps_max", sa.Integer(), nullable=True),
        sa.Column("seconds", sa.Integer(), nullable=True),
        sa.Column("load_kg", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("rest_s", sa.Integer(), nullable=True),
        sa.CheckConstraint("kind IN ('reps', 'time')", name=op.f("ck_workout_exercises_kind")),
        sa.CheckConstraint(
            "load_kg IS NULL OR (load_kg >= 0 AND load_kg <= 500)",
            name=op.f("ck_workout_exercises_load_kg"),
        ),
        sa.CheckConstraint("position >= 1", name=op.f("ck_workout_exercises_position_positive")),
        sa.CheckConstraint(
            "reps_max IS NULL OR (reps_max >= 1 AND reps_max <= 100)",
            name=op.f("ck_workout_exercises_reps_max_range"),
        ),
        sa.CheckConstraint(
            "reps_min IS NULL OR (reps_min >= 1 AND reps_min <= 100)",
            name=op.f("ck_workout_exercises_reps_min_range"),
        ),
        sa.CheckConstraint(
            "reps_min IS NULL OR reps_max IS NULL OR reps_max >= reps_min",
            name=op.f("ck_workout_exercises_reps_range"),
        ),
        sa.CheckConstraint(
            "rest_s IS NULL OR (rest_s >= 0 AND rest_s <= 900)",
            name=op.f("ck_workout_exercises_rest_s"),
        ),
        sa.CheckConstraint(
            "seconds IS NULL OR (seconds >= 1 AND seconds <= 3600)",
            name=op.f("ck_workout_exercises_seconds"),
        ),
        sa.CheckConstraint(
            "sets IS NULL OR (sets >= 1 AND sets <= 20)",
            name=op.f("ck_workout_exercises_sets_range"),
        ),
        sa.ForeignKeyConstraint(
            ["plan_id"],
            ["workout_plans.id"],
            name=op.f("fk_workout_exercises_plan_id_workout_plans"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workout_exercises")),
        sa.UniqueConstraint("plan_id", "position", name="uq_workout_exercises_plan_position"),
    )
    op.create_table(
        "workout_sessions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("plan_id", sa.UUID(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('in_progress', 'completed')", name=op.f("ck_workout_sessions_status")
        ),
        sa.ForeignKeyConstraint(
            ["plan_id"],
            ["workout_plans.id"],
            name=op.f("fk_workout_sessions_plan_id_workout_plans"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workout_sessions")),
    )
    op.create_index(
        "ix_workout_sessions_plan_id_started_at",
        "workout_sessions",
        ["plan_id", sa.literal_column("started_at DESC")],
        unique=False,
    )
    op.create_index(
        "ux_workout_sessions_in_progress_plan",
        "workout_sessions",
        ["plan_id"],
        unique=True,
        postgresql_where=sa.text("status = 'in_progress'"),
    )
    op.create_table(
        "workout_sets",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("session_id", sa.UUID(), nullable=False),
        sa.Column("exercise_id", sa.UUID(), nullable=False),
        sa.Column("set_no", sa.Integer(), nullable=False),
        sa.Column("reps", sa.Integer(), nullable=True),
        sa.Column("seconds", sa.Integer(), nullable=True),
        sa.Column("load_kg", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column(
            "logged_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "load_kg IS NULL OR (load_kg >= 0 AND load_kg <= 500)",
            name=op.f("ck_workout_sets_load_kg"),
        ),
        sa.CheckConstraint(
            "reps IS NULL OR (reps >= 1 AND reps <= 100)", name=op.f("ck_workout_sets_reps_range")
        ),
        sa.CheckConstraint(
            "seconds IS NULL OR (seconds >= 1 AND seconds <= 3600)",
            name=op.f("ck_workout_sets_seconds"),
        ),
        sa.CheckConstraint("set_no >= 1", name=op.f("ck_workout_sets_set_no_positive")),
        sa.ForeignKeyConstraint(
            ["exercise_id"],
            ["workout_exercises.id"],
            name=op.f("fk_workout_sets_exercise_id_workout_exercises"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["workout_sessions.id"],
            name=op.f("fk_workout_sets_session_id_workout_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workout_sets")),
        sa.UniqueConstraint(
            "session_id", "exercise_id", "set_no", name="uq_workout_sets_session_set"
        ),
    )
    op.create_index(
        "ix_workout_sets_session_id_exercise_id",
        "workout_sets",
        ["session_id", "exercise_id"],
        unique=False,
    )


def downgrade() -> None:
    """Drop the workout tables (agent runs and conversations of the workout agent remain)."""
    op.drop_index("ix_workout_sets_session_id_exercise_id", table_name="workout_sets")
    op.drop_table("workout_sets")
    op.drop_index(
        "ux_workout_sessions_in_progress_plan",
        table_name="workout_sessions",
        postgresql_where=sa.text("status = 'in_progress'"),
    )
    op.drop_index("ix_workout_sessions_plan_id_started_at", table_name="workout_sessions")
    op.drop_table("workout_sessions")
    op.drop_table("workout_exercises")
    op.drop_index("ix_workout_plans_user_id_created_at", table_name="workout_plans")
    op.drop_table("workout_plans")
