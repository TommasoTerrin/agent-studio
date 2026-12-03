"""Credit wallet and ledger. Methods run inside the caller's transaction (the caller commits)."""

import uuid

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.models.credits import CreditTransaction, CreditWallet


class InsufficientCredits(AppError):
    def __init__(self) -> None:
        super().__init__(
            "insufficient_credits", 402, "Insufficient credits", "Not enough credits for this run."
        )


class CreditService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def open_wallet(self, user_id: uuid.UUID, grant: int) -> None:
        """Create the wallet with the signup grant (idempotency key `signup:<user_id>`)."""
        self.session.add(CreditWallet(user_id=user_id, balance=grant))
        self.session.add(
            CreditTransaction(
                user_id=user_id,
                type="signup_grant",
                amount=grant,
                balance_after=grant,
                reason="Initial grant",
                idempotency_key=f"signup:{user_id}",
            )
        )
        await self.session.flush()

    async def balance(self, user_id: uuid.UUID) -> int:
        result = await self.session.execute(
            select(CreditWallet.balance).where(CreditWallet.user_id == user_id)
        )
        return result.scalar_one_or_none() or 0

    async def ledger_sum(self, user_id: uuid.UUID) -> int:
        result = await self.session.execute(
            select(func.coalesce(func.sum(CreditTransaction.amount), 0)).where(
                CreditTransaction.user_id == user_id
            )
        )
        return int(result.scalar_one())

    async def debit_for_run(self, user_id: uuid.UUID, run_id: uuid.UUID, cost: int) -> int:
        """Atomically spend `cost` credits; returns the new balance.

        The conditional UPDATE takes the wallet row lock, so concurrent debits serialise and
        never overspend. On insufficiency nothing is written (the caller rolls back).
        """
        result = await self.session.execute(
            update(CreditWallet)
            .where(CreditWallet.user_id == user_id, CreditWallet.balance >= cost)
            .values(balance=CreditWallet.balance - cost, updated_at=func.now())
            .returning(CreditWallet.balance)
        )
        new_balance = result.scalar_one_or_none()
        if new_balance is None:
            raise InsufficientCredits()
        self.session.add(
            CreditTransaction(
                user_id=user_id,
                type="run_debit",
                amount=-cost,
                balance_after=new_balance,
                reason="Agent run",
                run_id=run_id,
                idempotency_key=f"run:{run_id}:debit",
            )
        )
        await self.session.flush()
        return new_balance
