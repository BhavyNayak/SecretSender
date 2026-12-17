"""Email endpoints: send outbound mail, and receive Gmail push notifications.

Inbound flow: Gmail `users.watch` publishes change notifications to a Cloud
Pub/Sub topic; a push subscription POSTs them here, and we relay new mail to
Telegram via routing_service.route_email_to_telegram.
"""
import base64
import binascii
import json
import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import decrypt
from app.database.session import get_db
from app.models.models import EmailAccount
from app.services.gmail_service import gmail_service
from app.services.routing_service import route_email_to_telegram

logger = logging.getLogger(__name__)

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
async def email_pubsub(
    request: Request,
    token: str | None = None,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Receive Gmail change notifications via Google Cloud Pub/Sub.

    The push body is a Pub/Sub envelope:
        {"message": {"data": "<base64(JSON)>", ...}, "subscription": "..."}
    where the decoded data JSON is {"emailAddress": "...", "historyId": "..."}.

    Verification: we check an optional shared-secret `?token=` query param that
    is baked into the push subscription's URL. This is a lightweight guard.
    TODO (hardening): verify the OIDC JWT that Pub/Sub sends in the
    Authorization: Bearer header — validate its signature against Google's
    public keys, the audience (this endpoint URL), and the service-account
    email configured on the push subscription — and drop the shared secret.
    """
    settings = get_settings()
    expected = settings.pubsub_verification_token
    if expected and token != expected:
        raise HTTPException(status_code=403, detail="invalid pubsub token")

    envelope = await request.json()
    message = (envelope or {}).get("message")
    if not message or "data" not in message:
        # Malformed/empty push: ack with 200 so Pub/Sub does not redeliver.
        logger.warning("pubsub push missing message.data")
        return {"ok": True, "result": "ignored"}

    try:
        decoded = base64.b64decode(message["data"])
        notification = json.loads(decoded)
    except (binascii.Error, ValueError, json.JSONDecodeError) as exc:
        logger.warning("pubsub data decode failed: %s", exc)
        return {"ok": True, "result": "ignored"}

    email_address = notification.get("emailAddress")
    history_id = notification.get("historyId")
    if not email_address or history_id is None:
        logger.warning("pubsub notification missing fields: %s", notification)
        return {"ok": True, "result": "ignored"}

    account = await db.scalar(
        select(EmailAccount).where(
            EmailAccount.email_address == email_address,
            EmailAccount.status == "active",
        )
    )
    if not account:
        # Unknown/disabled account: ack so Pub/Sub stops retrying.
        logger.info("pubsub for unknown account %s", email_address)
        return {"ok": True, "result": "unknown_account"}

    result = await route_email_to_telegram(db, account, str(history_id))
    return {"ok": True, "result": result}
