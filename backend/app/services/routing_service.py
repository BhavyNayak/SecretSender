"""Routes messages between Telegram and email, with dedup + delivery logging.

Deduplication: every message is stored with a UNIQUE(source, external_message_id)
constraint, so the same Telegram update or Gmail message is never relayed twice.
"""
import logging
from email.utils import parseaddr

from sqlalchemy import func, select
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

logger = logging.getLogger(__name__)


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


def _collect_added_message_ids(history_records: list[dict]) -> list[str]:
    """Flatten Gmail history records into an ordered, de-duplicated id list."""
    seen: set[str] = set()
    ordered: list[str] = []
    for record in history_records:
        for added in record.get("messagesAdded", []):
            msg_id = added.get("message", {}).get("id")
            if msg_id and msg_id not in seen:
                seen.add(msg_id)
                ordered.append(msg_id)
    return ordered


async def route_email_to_telegram(
    db: AsyncSession, email_account: EmailAccount, new_history_id: str
) -> dict:
    """Relay inbound Gmail messages for one account to Telegram.

    Driven by a Pub/Sub push: we read the account's stored history cursor,
    fetch everything added since, and for each new message validate the sender
    against a matching Conversation.allowed_email, dedup by Gmail message id,
    relay to the conversation's Telegram chat, and log the delivery. The
    account's last_history_id is advanced to new_history_id at the end.
    """
    summary = {"relayed": 0, "skipped": 0, "failed": 0, "duplicate": 0}

    # First notification for this account: we have no cursor to diff against,
    # so just record where we are and wait for the next change.
    if not email_account.last_history_id:
        email_account.last_history_id = new_history_id
        await db.commit()
        summary["cursor_initialized"] = True
        return summary

    refresh_token = decrypt(email_account.encrypted_refresh_token)
    try:
        history = await gmail_service.get_history(
            refresh_token, email_account.last_history_id
        )
    except Exception as exc:  # noqa: BLE001 — history id may be expired/too old
        logger.warning(
            "history.list failed for %s: %s", email_account.email_address, exc
        )
        # Re-sync the cursor so we don't keep replaying a stale window.
        email_account.last_history_id = new_history_id
        await db.commit()
        summary["history_error"] = str(exc)[:200]
        return summary

    for message_id in _collect_added_message_ids(history):
        if await _already_processed(db, "email", message_id):
            summary["duplicate"] += 1
            continue

        try:
            raw = await gmail_service.get_message(refresh_token, message_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("get_message %s failed: %s", message_id, exc)
            summary["failed"] += 1
            continue

        sender_header, body = gmail_service.extract_sender_and_body(raw)
        sender_email = parseaddr(sender_header)[1].lower()

        conversation = await db.scalar(
            select(Conversation).where(
                Conversation.email_account_id == email_account.id,
                func.lower(Conversation.allowed_email) == sender_email,
                Conversation.status == "active",
            )
        )
        if not conversation:
            # Sender is not whitelisted for any active conversation: drop it.
            summary["skipped"] += 1
            continue

        message = Message(
            conversation_id=conversation.id,
            source="email",
            external_message_id=message_id,
            body=body,
            status="pending",
        )
        db.add(message)
        try:
            await db.flush()
        except IntegrityError:
            await db.rollback()
            summary["duplicate"] += 1
            continue

        tg = await db.get(TelegramAccount, conversation.telegram_account_id)
        try:
            await telegram_service.send_message(chat_id=tg.chat_id, text=body)
            message.status = "delivered"
            db.add(
                DeliveryLog(
                    message_id=message.id,
                    destination="telegram",
                    status="delivered",
                )
            )
            summary["relayed"] += 1
        except Exception as exc:  # noqa: BLE001 — logged, retried by worker
            message.status = "failed"
            db.add(
                DeliveryLog(
                    message_id=message.id,
                    destination="telegram",
                    status="failed",
                    error_message=str(exc)[:500],
                )
            )
            summary["failed"] += 1
        await db.commit()

    # Advance the cursor so the next push only sees newer changes.
    email_account.last_history_id = new_history_id
    await db.commit()
    return summary
