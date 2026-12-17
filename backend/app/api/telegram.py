"""Telegram webhook endpoint.

Telegram echoes our secret in the X-Telegram-Bot-Api-Secret-Token header on
every call; we reject anything that doesn't match before trusting the payload.
"""
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.database.session import get_db
from app.services.routing_service import route_telegram_to_email

router = APIRouter(prefix="/telegram", tags=["telegram"])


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
    return {"ok": True, "result": result}
