"""self topup

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-14 15:47:42.438231

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ALLOWED = "type IN ('signup_grant', 'admin_grant', 'run_debit', 'run_refund', 'self_topup')"
_PREVIOUS = "type IN ('signup_grant', 'admin_grant', 'run_debit', 'run_refund')"


def upgrade() -> None:
    """Allow self-service top-ups in the ledger."""
    op.drop_constraint(op.f("ck_credit_transactions_type"), "credit_transactions", type_="check")
    op.create_check_constraint(op.f("ck_credit_transactions_type"), "credit_transactions", _ALLOWED)


def downgrade() -> None:
    """Restore the narrower constraint, refusing when self top-ups would be invalid."""
    existing = op.get_bind().execute(
        sa.text("SELECT count(*) FROM credit_transactions WHERE type = 'self_topup'")
    )
    if existing.scalar_one() > 0:
        raise RuntimeError("self_topup entries exist; refusing to downgrade")
    op.drop_constraint(op.f("ck_credit_transactions_type"), "credit_transactions", type_="check")
    op.create_check_constraint(
        op.f("ck_credit_transactions_type"), "credit_transactions", _PREVIOUS
    )
