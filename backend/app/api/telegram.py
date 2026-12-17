"""Telegram webhook endpoint.

Telegram echoes our secret in the X-Telegram-Bot-Api-Secret-Token header on
every call; we reject anything that doesn't match before trusting the payload.
"""
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.database.session import get_db
from app.models.models import EmailAccount, TelegramAccount
from app.services.routing_service import route_telegram_to_email
from app.services.telegram_service import telegram_service

router = APIRouter(prefix="/telegram", tags=["telegram"])


class ConnectChatRequest(BaseModel):
    email_account_id: uuid.UUID
    chat_id: int
    telegram_user_id: int | None = None
    username: str | None = None


@router.post("/connect")
async def connect_chat(
    payload: ConnectChatRequest, db: AsyncSession = Depends(get_db)
) -> dict:
    """Register (and mark verified) a Telegram chat for the account's owner.

    The chat_id comes from a message the user already sent the bot (a bot can
    only talk to chats that have started it), so registering it here is enough.
    """
    account = await db.get(EmailAccount, payload.email_account_id)
    if not account:
        raise HTTPException(status_code=404, detail="email account not found")

    existing = await db.scalar(
        select(TelegramAccount).where(
            TelegramAccount.user_id == account.user_id,
            TelegramAccount.chat_id == payload.chat_id,
        )
    )
    if existing:
        existing.verified = True
        if payload.username:
            existing.username = payload.username
        tg = existing
    else:
        tg = TelegramAccount(
            user_id=account.user_id,
            telegram_user_id=payload.telegram_user_id or payload.chat_id,
            chat_id=payload.chat_id,
            username=payload.username,
            verified=True,
        )
        db.add(tg)

    await db.commit()
    await db.refresh(tg)
    return {
        "status": "connected",
        "telegram_account_id": str(tg.id),
        "chat_id": tg.chat_id,
        "verified": tg.verified,
    }


@router.post("/webhook")
async def telegram_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
) -> dict:
    settings = get_settings()
    if (
        not settings.telegram_webhook_secret
        or x_telegram_bot_api_secret_token != settings.telegram_webhook_secret
    ):
        raise HTTPException(status_code=403, detail="invalid webhook secret")

    update = await request.json()
    message = update.get("message") or update.get("edited_message")
    if not message or "text" not in message:
        # Ignore non-text updates (stickers, joins, etc.) for the MVP.
        return {"ok": True, "result": "ignored"}

    chat_id = message["chat"]["id"]
    update_id = str(update["update_id"])
    text = message["text"]

    result = await route_telegram_to_email(db, chat_id, update_id, text)

    # Onboarding helper: if the chat isn't connected yet, tell the sender their
    # chat id so the admin can register them with POST /telegram/connect.
    if result == "unknown_or_unverified_chat":
        try:
            await telegram_service.send_message(
                chat_id=chat_id,
                text=(
                    "You're not connected to SecretSender yet.\n"
                    f"Your chat id is: {chat_id}\n"
                    "Share this id with the admin to get connected."
                ),
            )
        except Exception:  # noqa: BLE001 — best-effort hint, never fail the webhook
            pass

    return {"ok": True, "result": result}
