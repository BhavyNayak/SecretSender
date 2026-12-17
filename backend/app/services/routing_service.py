"""Routes messages between Telegram and email, with dedup + delivery logging.

Deduplication: every message is stored with a UNIQUE(source, external_message_id)
constraint, so the same Telegram update or Gmail message is never relayed twice.
"""
import logging
import re
import secrets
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
    ThreadRoute,
)
from app.services.gmail_service import gmail_service
from app.services.telegram_service import telegram_service

logger = logging.getLogger(__name__)

# [#abcd1234] tag embedded in relayed subjects; replies keep the subject.
_TAG_RE = re.compile(r"\[#([0-9a-f]{4,32})\]")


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


async def _record_thread_route(
    db: AsyncSession, gmail_thread_id: str, conversation_id
) -> None:
    """Map a Gmail thread id to its conversation (idempotent upsert)."""
    existing = await db.get(ThreadRoute, gmail_thread_id)
    if existing is None:
        db.add(
            ThreadRoute(
                gmail_thread_id=gmail_thread_id,
                conversation_id=conversation_id,
            )
        )
    elif existing.conversation_id != conversation_id:
        existing.conversation_id = conversation_id


async def _conversation_for_inbound(
    db: AsyncSession,
    email_account: EmailAccount,
    thread_id: str | None,
    subject: str,
    sender_email: str,
) -> Conversation | None:
    """Find which conversation an inbound email belongs to.

    Priority: (1) the Gmail thread id we recorded when relaying out, then
    (2) the [#tag] in the subject, then (3) the sender allowlist (the
    single-contact / first-reply case). Returns None if nothing matches.
    """
    # 1) Thread id recorded on a prior outbound relay.
    if thread_id:
        route = await db.get(ThreadRoute, thread_id)
        if route:
            conv = await db.get(Conversation, route.conversation_id)
            if conv and conv.email_account_id == email_account.id:
                return conv

    # 2) [#tag] carried in the (replied) subject.
    match = _TAG_RE.search(subject or "")
    if match:
        conv = await db.scalar(
            select(Conversation).where(
                Conversation.email_account_id == email_account.id,
                Conversation.reply_tag == match.group(1),
            )
        )
        if conv:
            return conv

    # 3) Fall back to the sender allowlist (single active conversation).
    return await db.scalar(
        select(Conversation).where(
            Conversation.email_account_id == email_account.id,
            func.lower(Conversation.allowed_email) == sender_email,
            Conversation.status == "active",
        )
    )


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

    # Assign a stable reply tag the first time we relay this conversation, so
    # replies can be routed back here by subject even if thread ids don't match.
    if not conversation.reply_tag:
        conversation.reply_tag = secrets.token_hex(4)
    subject = f"[#{conversation.reply_tag}] SecretSender relay"

    email_account = await db.get(EmailAccount, conversation.email_account_id)
    try:
        refresh_token = decrypt(email_account.encrypted_refresh_token)
        sent = await gmail_service.send_email(
            refresh_token=refresh_token,
            sender=email_account.email_address,
            to=conversation.allowed_email,
            subject=subject,
            body=text,
        )
        # Record the Gmail thread so a reply in it routes back to this contact.
        thread_id = sent.get("threadId")
        if thread_id:
            await _record_thread_route(db, thread_id, conversation.id)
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
        subject = gmail_service.get_header(raw, "Subject")
        thread_id = raw.get("threadId")

        conversation = await _conversation_for_inbound(
            db, email_account, thread_id, subject, sender_email
        )
        if not conversation or conversation.status != "active":
            # No conversation owns this message (or it's inactive): drop it.
            summary["skipped"] += 1
            continue

        # Only relay mail actually sent by the human reader. This also stops
        # our own outbound relay copies (From = the relay account) from being
        # looped back into Telegram, since their sender != allowed_email.
        if sender_email != conversation.allowed_email.lower():
            summary["skipped"] += 1
            continue

        # Reinforce the thread -> conversation mapping for future replies.
        if thread_id:
            await _record_thread_route(db, thread_id, conversation.id)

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
