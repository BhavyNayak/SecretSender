"""Read-only views over conversations and their messages."""
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.models.models import Conversation, Message

router = APIRouter(prefix="/conversations", tags=["conversations"])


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
