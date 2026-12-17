"""Credit wallet and ledger. Methods run inside the caller's transaction (the caller commits)."""

import uuid

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, NotFoundError
from app.models.credits import CreditTransaction, CreditWallet
from app.models.user import User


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

        A cost of 0 writes no ledger entry and returns the current balance. The conditional
        UPDATE takes the wallet row lock, so concurrent debits serialise and never overspend.
        On insufficiency nothing is written (the caller rolls back).
        """
        if cost < 0:
            raise ValueError("credit cost must not be negative")
        if cost == 0:
            return await self.balance(user_id)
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

    async def refund_run(self, run_id: uuid.UUID) -> bool:
        """Credit back what the run's debit took, at most once; returns whether it refunded.

        Locking the wallet row first serialises concurrent refunds; the unique idempotency key
        (`run:<id>:refund`) is the second guard. A run without a debit entry is a no-op.
        """
        debit = (
            await self.session.execute(
                select(CreditTransaction).where(
                    CreditTransaction.idempotency_key == f"run:{run_id}:debit"
                )
            )
        ).scalar_one_or_none()
        if debit is None:
            return False
        refund = -debit.amount
        current = (
            await self.session.execute(
                select(CreditWallet.balance)
                .where(CreditWallet.user_id == debit.user_id)
                .with_for_update()
            )
        ).scalar_one()
        inserted = (
            await self.session.execute(
                pg_insert(CreditTransaction)
                .values(
                    id=uuid.uuid4(),
                    user_id=debit.user_id,
                    type="run_refund",
                    amount=refund,
                    balance_after=current + refund,
                    reason="Run failed: credit refunded",
                    run_id=run_id,
                    idempotency_key=f"run:{run_id}:refund",
                )
                .on_conflict_do_nothing(index_elements=["idempotency_key"])
                .returning(CreditTransaction.id)
            )
        ).scalar_one_or_none()
        if inserted is None:
            return False
        await self.session.execute(
            update(CreditWallet)
            .where(CreditWallet.user_id == debit.user_id)
            .values(balance=CreditWallet.balance + refund, updated_at=func.now())
        )
        await self.session.flush()
        return True

    async def grant_by_email(
        self, email: str, amount: int, reason: str, key: str, actor_id: uuid.UUID
    ) -> tuple[CreditTransaction, bool]:
        """Admin grant to the user with `email`; returns (entry, created).

        Replaying the same idempotency key returns the original entry without crediting again.
        An unknown email raises 404 and writes nothing.
        """
        user_id = (
            await self.session.execute(select(User.id).where(User.email == email.strip().lower()))
        ).scalar_one_or_none()
        if user_id is None:
            raise NotFoundError(title="User not found", detail="No user has that email.")
        ledger_key = f"admin_grant:{key}"
        # The wallet row lock serialises concurrent grants for the same user.
        current = (
            await self.session.execute(
                select(CreditWallet.balance)
                .where(CreditWallet.user_id == user_id)
                .with_for_update()
            )
        ).scalar_one()
        inserted = (
            await self.session.execute(
                pg_insert(CreditTransaction)
                .values(
                    id=uuid.uuid4(),
                    user_id=user_id,
                    type="admin_grant",
                    amount=amount,
                    balance_after=current + amount,
                    reason=reason,
                    actor_id=actor_id,
                    idempotency_key=ledger_key,
                )
                .on_conflict_do_nothing(index_elements=["idempotency_key"])
                .returning(CreditTransaction.id)
            )
        ).scalar_one_or_none()
        created = inserted is not None
        if created:
            await self.session.execute(
                update(CreditWallet)
                .where(CreditWallet.user_id == user_id)
                .values(balance=CreditWallet.balance + amount, updated_at=func.now())
            )
        entry = (
            await self.session.execute(
                select(CreditTransaction)
                .where(CreditTransaction.idempotency_key == ledger_key)
                .execution_options(populate_existing=True)
            )
        ).scalar_one()
        await self.session.flush()
        return entry, created

    async def top_up(
        self, user_id: uuid.UUID, amount: int, key: str
    ) -> tuple[CreditTransaction, bool]:
        """Self-service top-up, at most once per (user, key); returns (entry, created).

        The wallet row lock serialises concurrent calls and the per-user idempotency key makes a
        replay return the original entry without crediting again.
        """
        ledger_key = f"topup:{user_id}:{key}"
        current = (
            await self.session.execute(
                select(CreditWallet.balance)
                .where(CreditWallet.user_id == user_id)
                .with_for_update()
            )
        ).scalar_one()
        inserted = (
            await self.session.execute(
                pg_insert(CreditTransaction)
                .values(
                    id=uuid.uuid4(),
                    user_id=user_id,
                    type="self_topup",
                    amount=amount,
                    balance_after=current + amount,
                    reason="Self-service top-up",
                    idempotency_key=ledger_key,
                )
                .on_conflict_do_nothing(index_elements=["idempotency_key"])
                .returning(CreditTransaction.id)
            )
        ).scalar_one_or_none()
        created = inserted is not None
        if created:
            await self.session.execute(
                update(CreditWallet)
                .where(CreditWallet.user_id == user_id)
                .values(balance=CreditWallet.balance + amount, updated_at=func.now())
            )
        entry = (
            await self.session.execute(
                select(CreditTransaction)
                .where(CreditTransaction.idempotency_key == ledger_key)
                .execution_options(populate_existing=True)
            )
        ).scalar_one()
        await self.session.flush()
        return entry, created

    async def history(
        self, user_id: uuid.UUID, page: int = 1, page_size: int = 20
    ) -> tuple[list[CreditTransaction], int]:
        """The user's ledger entries, newest first, plus the total count."""
        total = (
            await self.session.execute(
                select(func.count())
                .select_from(CreditTransaction)
                .where(CreditTransaction.user_id == user_id)
            )
        ).scalar_one()
        rows = (
            await self.session.execute(
                select(CreditTransaction)
                .where(CreditTransaction.user_id == user_id)
                .order_by(CreditTransaction.created_at.desc(), CreditTransaction.id.desc())
                .limit(page_size)
                .offset((page - 1) * page_size)
            )
        ).scalars()
        return list(rows), int(total)
