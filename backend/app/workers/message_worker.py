"""Delivery retry worker.

Finds messages that failed to relay (status='failed', or 'pending' with a
failed last delivery attempt) and retries delivery to the correct destination:

    source='telegram'  ->  deliver to email  (via gmail_service.send_email)
    source='email'     ->  deliver to Telegram (via telegram_service.send_message)

Each message is retried with exponential backoff (5s, 30s, 2m) and every
attempt is written to delivery_logs. Run it as a one-shot sweep:

    python -m app.workers.message_worker

It is safe to run with no reachable database: it logs the connection error
and exits cleanly (status 0) rather than crashing.
"""
import asyncio
import logging

from sqlalchemy import exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import decrypt
from app.database.session import SessionLocal, engine
from app.models.models import (
    Conversation,
    DeliveryLog,
    EmailAccount,
    Message,
    TelegramAccount,
)
from app.services.gmail_service import gmail_service
from app.services.telegram_service import telegram_service

logger = logging.getLogger("secretsender.message_worker")

# Delays applied *between* retry attempts; the count also caps attempts.
BACKOFF_SECONDS = (5, 30, 120)


async def _deliver_once(db: AsyncSession, message: Message) -> None:
    """Attempt a single delivery of `message` to its destination.

    Raises on failure so the caller can back off and retry.
    """
    conversation = await db.get(Conversation, message.conversation_id)
    if conversation is None:
        raise RuntimeError("conversation missing for message")

    if message.source == "telegram":
        # Inbound was Telegram -> relay to email.
        account = await db.get(EmailAccount, conversation.email_account_id)
        if account is None:
            raise RuntimeError("email account missing for conversation")
        refresh_token = decrypt(account.encrypted_refresh_token)
        await gmail_service.send_email(
            refresh_token=refresh_token,
            sender=account.email_address,
            to=conversation.allowed_email,
            subject="SecretSender relay",
            body=message.body,
        )
    elif message.source == "email":
        # Inbound was email -> relay to Telegram.
        tg = await db.get(TelegramAccount, conversation.telegram_account_id)
        if tg is None:
            raise RuntimeError("telegram account missing for conversation")
        await telegram_service.send_message(chat_id=tg.chat_id, text=message.body)
    else:
        raise RuntimeError(f"unknown message source: {message.source!r}")


def _destination_for(message: Message) -> str:
    return "email" if message.source == "telegram" else "telegram"


async def _retry_message(db: AsyncSession, message: Message) -> str:
    """Retry one message with exponential backoff; return its final status."""
    destination = _destination_for(message)
    attempts = len(BACKOFF_SECONDS) + 1

    for attempt in range(1, attempts + 1):
        try:
            await _deliver_once(db, message)
            message.status = "delivered"
            db.add(
                DeliveryLog(
                    message_id=message.id,
                    destination=destination,
                    status="delivered",
                )
            )
            await db.commit()
            logger.info("message %s delivered on attempt %d", message.id, attempt)
            return "delivered"
        except Exception as exc:  # noqa: BLE001 — every attempt is logged
            message.status = "failed"
            db.add(
                DeliveryLog(
                    message_id=message.id,
                    destination=destination,
                    status="failed",
                    error_message=f"retry {attempt}/{attempts}: {exc}"[:500],
                )
            )
            await db.commit()
            logger.warning(
                "message %s attempt %d/%d failed: %s",
                message.id,
                attempt,
                attempts,
                exc,
            )
            if attempt < attempts:
                await asyncio.sleep(BACKOFF_SECONDS[attempt - 1])

    return "failed"


async def _find_candidates(db: AsyncSession) -> list[Message]:
    """Messages that failed, or are pending with a failed delivery attempt."""
    failed_log = exists().where(
        (DeliveryLog.message_id == Message.id)
        & (DeliveryLog.status == "failed")
    )
    stmt = (
        select(Message)
        .where(
            or_(
                Message.status == "failed",
                (Message.status == "pending") & failed_log,
            )
        )
        .order_by(Message.created_at)
    )
    return list((await db.scalars(stmt)).all())


async def run_once() -> int:
    """Run a single sweep. Returns the number of messages that recovered."""
    settings = get_settings()
    if not settings.database_url:
        logger.error("DATABASE_URL is not set; nothing to do.")
        return 0

    try:
        async with SessionLocal() as db:
            candidates = await _find_candidates(db)
            logger.info("found %d message(s) to retry", len(candidates))
            recovered = 0
            for message in candidates:
                status = await _retry_message(db, message)
                if status == "delivered":
                    recovered += 1
    except Exception as exc:  # noqa: BLE001
        # Connecting/querying the DB failed (unreachable host, bad creds,
        # DNS failure, driver error). Per-message send errors are handled
        # inside _retry_message, so anything reaching here is infrastructure:
        # log it and exit cleanly rather than crash.
        logger.error("database unavailable, exiting cleanly: %s", exc)
        return 0
    finally:
        await engine.dispose()

    logger.info("retry sweep complete: %d recovered", recovered)
    return recovered


def main() -> None:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level.upper())
    asyncio.run(run_once())


if __name__ == "__main__":
    main()
