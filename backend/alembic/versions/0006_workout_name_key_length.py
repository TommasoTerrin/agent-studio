"""widen workout_exercises.name_key for casefold expansion

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-28 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """casefold() can lengthen a 60-character name up to three times ("ß" -> "ss")."""
    op.alter_column(
        "workout_exercises",
        "name_key",
        existing_type=sa.String(length=60),
        type_=sa.String(length=180),
        existing_nullable=False,
    )


def downgrade() -> None:
    op.alter_column(
        "workout_exercises",
        "name_key",
        existing_type=sa.String(length=180),
        type_=sa.String(length=60),
        existing_nullable=False,
    )
