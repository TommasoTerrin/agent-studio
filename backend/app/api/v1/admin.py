import uuid
from datetime import datetime

from fastapi import APIRouter, Response
from pydantic import BaseModel, EmailStr, Field

from app.api.deps import AdminUser, SessionDep
from app.modules.credits.service import CreditService

router = APIRouter(prefix="/admin", tags=["admin"])


class CreditGrantRequest(BaseModel):
    email: EmailStr = Field(max_length=254)
    amount: int = Field(ge=1, le=10000)
    reason: str = Field(min_length=1, max_length=500)
    idempotency_key: str = Field(min_length=1, max_length=100)


class CreditGrantOut(BaseModel):
    id: uuid.UUID
    amount: int
    balance_after: int
    reason: str | None
    created_at: datetime


@router.post("/credit-grants", status_code=201)
async def create_credit_grant(
    body: CreditGrantRequest, response: Response, admin: AdminUser, session: SessionDep
) -> CreditGrantOut:
    entry, created = await CreditService(session).grant_by_email(
        body.email, body.amount, body.reason, body.idempotency_key, admin.id
    )
    await session.commit()
    if not created:
        response.status_code = 200
    return CreditGrantOut(
        id=entry.id,
        amount=entry.amount,
        balance_after=entry.balance_after,
        reason=entry.reason,
        created_at=entry.created_at,
    )
