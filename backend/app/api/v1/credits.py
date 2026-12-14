import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, SessionDep
from app.core.errors import AppError
from app.core.settings import Settings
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
    topup_max: int


class TopUpRequest(BaseModel):
    amount: int = Field(ge=1)
    idempotency_key: str = Field(min_length=1, max_length=100)


class TopUpOut(BaseModel):
    id: uuid.UUID
    amount: int
    balance_after: int
    created_at: datetime


@router.post("/top-ups", status_code=201)
async def create_top_up(
    body: TopUpRequest, request: Request, response: Response, user: CurrentUser, session: SessionDep
) -> TopUpOut:
    settings: Settings = request.app.state.settings
    if body.amount > settings.credits_topup_max:
        raise AppError(
            "invalid_topup_amount",
            422,
            "Invalid top-up amount",
            f"At most {settings.credits_topup_max} credits per top-up.",
        )
    entry, created = await CreditService(session).top_up(user.id, body.amount, body.idempotency_key)
    await session.commit()
    if not created:
        response.status_code = 200
    return TopUpOut(
        id=entry.id,
        amount=entry.amount,
        balance_after=entry.balance_after,
        created_at=entry.created_at,
    )


@router.get("")
async def get_credits(
    request: Request,
    user: CurrentUser,
    session: SessionDep,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> CreditsOut:
    settings: Settings = request.app.state.settings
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
        topup_max=settings.credits_topup_max,
    )
