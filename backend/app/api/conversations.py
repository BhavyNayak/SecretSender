"""Create and read conversations and their messages."""
import secrets
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.models.models import (
    Conversation,
    EmailAccount,
    Message,
    TelegramAccount,
)

router = APIRouter(prefix="/conversations", tags=["conversations"])


class CreateConversationRequest(BaseModel):
    email_account_id: uuid.UUID
    telegram_account_id: uuid.UUID
    allowed_email: EmailStr


@router.post("", status_code=201)
async def create_conversation(
    payload: CreateConversationRequest, db: AsyncSession = Depends(get_db)
) -> dict:
    """Link an email account and a verified Telegram chat into a conversation.

    `allowed_email` is the one address this conversation may email and accept
    inbound mail from.
    """
    email_account = await db.get(EmailAccount, payload.email_account_id)
    if not email_account:
        raise HTTPException(status_code=404, detail="email account not found")

    tg = await db.get(TelegramAccount, payload.telegram_account_id)
    if not tg:
        raise HTTPException(status_code=404, detail="telegram account not found")
    if tg.user_id != email_account.user_id:
        raise HTTPException(
            status_code=400, detail="accounts belong to different users"
        )
    if not tg.verified:
        raise HTTPException(status_code=400, detail="telegram chat not verified")

    conversation = Conversation(
        user_id=email_account.user_id,
        email_account_id=email_account.id,
        telegram_account_id=tg.id,
        allowed_email=str(payload.allowed_email),
        status="active",
        reply_tag=secrets.token_hex(4),
    )
    db.add(conversation)
    await db.commit()
    await db.refresh(conversation)
    return {
        "id": str(conversation.id),
        "allowed_email": conversation.allowed_email,
        "status": conversation.status,
    }


@router.get("")
async def list_conversations(db: AsyncSession = Depends(get_db)) -> list[dict]:
    rows = await db.scalars(
        select(Conversation).order_by(Conversation.created_at.desc())
    )
    return [
        {
            "id": str(c.id),
            "allowed_email": c.allowed_email,
            "status": c.status,
            "created_at": c.created_at.isoformat() if c.created_at else None,
        }
        for c in rows
    ]


@router.get("/{conversation_id}")
async def get_conversation(
    conversation_id: uuid.UUID, db: AsyncSession = Depends(get_db)
) -> dict:
    conversation = await db.get(Conversation, conversation_id)
    if not conversation:
        raise HTTPException(status_code=404, detail="conversation not found")

    messages = await db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.asc())
    )
    return {
        "id": str(conversation.id),
        "allowed_email": conversation.allowed_email,
        "status": conversation.status,
        "messages": [
            {
                "id": str(m.id),
                "source": m.source,
                "body": m.body,
                "status": m.status,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in messages
        ],
    }
