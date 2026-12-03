"""Credit wallet and ledger. Methods run inside the caller's transaction (the caller commits)."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.credits import CreditWallet


class CreditService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def balance(self, user_id: uuid.UUID) -> int:
        result = await self.session.execute(
            select(CreditWallet.balance).where(CreditWallet.user_id == user_id)
        )
        return result.scalar_one_or_none() or 0
