"""Routes messages between Telegram and email, with dedup + delivery logging.

Deduplication: every message is stored with a UNIQUE(source, external_message_id)
constraint, so the same Telegram update or Gmail message is never relayed twice.
"""
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decrypt
from app.models.models import (
    Conversation,
    DeliveryLog,
    EmailAccount,
    Message,
    TelegramAccount,
)
from app.services.gmail_service import gmail_service
from app.services.telegram_service import telegram_service


async def _already_processed(
    db: AsyncSession, source: str, external_id: str
) -> bool:
    existing = await db.scalar(
        select(Message).where(
            Message.source == source,
            Message.external_message_id == external_id,
        )
    )
    return existing is not None


async def route_telegram_to_email(
    db: AsyncSession, chat_id: int, update_id: str, text: str
) -> str:
    """Relay an inbound Telegram message to the linked email address."""
    if await _already_processed(db, "telegram", update_id):
        return "duplicate"

    tg = await db.scalar(
        select(TelegramAccount).where(TelegramAccount.chat_id == chat_id)
    )
    if not tg or not tg.verified:
        return "unknown_or_unverified_chat"

    conversation = await db.scalar(
        select(Conversation).where(
            Conversation.telegram_account_id == tg.id,
            Conversation.status == "active",
        )
    )
    if not conversation:
        return "no_active_conversation"

    message = Message(
        conversation_id=conversation.id,
        source="telegram",
        external_message_id=update_id,
        body=text,
        status="pending",
    )
    db.add(message)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        return "duplicate"

    email_account = await db.get(EmailAccount, conversation.email_account_id)
    try:
        refresh_token = decrypt(email_account.encrypted_refresh_token)
        await gmail_service.send_email(
            refresh_token=refresh_token,
            sender=email_account.email_address,
            to=conversation.allowed_email,
            subject="SecretSender relay",
            body=text,
        )
        message.status = "delivered"
        db.add(DeliveryLog(message_id=message.id, destination="email", status="delivered"))
    except Exception as exc:  # noqa: BLE001 — logged, retried by worker later
        message.status = "failed"
        db.add(
            DeliveryLog(
                message_id=message.id,
                destination="email",
                status="failed",
                error_message=str(exc)[:500],
            )
        )
    await db.commit()
    return message.status
