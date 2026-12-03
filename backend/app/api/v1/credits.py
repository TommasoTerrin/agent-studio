import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.api.deps import CurrentUser, SessionDep
from app.modules.credits.service import CreditService

router = APIRouter(prefix="/credits", tags=["credits"])


class LedgerEntryOut(BaseModel):
    id: uuid.UUID
    type: str
    amount: int
    balance_after: int
    reason: str | None
    run_id: uuid.UUID | None
    created_at: datetime


class CreditsOut(BaseModel):
    balance: int
    entries: list[LedgerEntryOut]
    page: int
    page_size: int
    total: int


@router.get("")
async def get_credits(
    user: CurrentUser,
    session: SessionDep,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> CreditsOut:
    service = CreditService(session)
    entries, total = await service.history(user.id, page, page_size)
    return CreditsOut(
        balance=await service.balance(user.id),
        entries=[
            LedgerEntryOut(
                id=e.id,
                type=e.type,
                amount=e.amount,
                balance_after=e.balance_after,
                reason=e.reason,
                run_id=e.run_id,
                created_at=e.created_at,
            )
            for e in entries
        ],
        page=page,
        page_size=page_size,
        total=total,
    )
