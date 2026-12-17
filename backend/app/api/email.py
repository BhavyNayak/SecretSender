"""Email endpoints: send outbound mail, and receive Gmail push notifications.

The inbound Pub/Sub handler is a stub for now — wiring Gmail `users.watch` to a
Google Cloud Pub/Sub topic and processing history ids is the next milestone.
"""
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decrypt
from app.database.session import get_db
from app.models.models import EmailAccount
from app.services.gmail_service import gmail_service

router = APIRouter(prefix="/email", tags=["email"])


class SendEmailRequest(BaseModel):
    email_account_id: uuid.UUID
    to: EmailStr
    subject: str = "SecretSender relay"
    body: str


@router.post("/send")
async def send_email(
    payload: SendEmailRequest, db: AsyncSession = Depends(get_db)
) -> dict:
    account = await db.get(EmailAccount, payload.email_account_id)
    if not account or account.status != "active":
        raise HTTPException(status_code=404, detail="email account not found")

    refresh_token = decrypt(account.encrypted_refresh_token)
    result = await gmail_service.send_email(
        refresh_token=refresh_token,
        sender=account.email_address,
        to=payload.to,
        subject=payload.subject,
        body=payload.body,
    )
    return {"status": "sent", "gmail_message_id": result.get("id")}


@router.post("/pubsub")
async def email_pubsub() -> dict:
    """Receive Gmail change notifications via Google Cloud Pub/Sub.

    Planned: verify the push JWT, read the stored history id, fetch new
    messages, validate the sender, and relay to Telegram. Not yet implemented.
    """
    raise HTTPException(status_code=501, detail="email inbound not implemented yet")
