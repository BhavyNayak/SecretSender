"""Google OAuth connect endpoints — link a Gmail account to SecretSender."""
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import encrypt
from app.database.session import get_db
from app.models.models import EmailAccount, User
from app.services.gmail_service import gmail_service
from app.services.oauth_service import oauth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/google")
async def google_start() -> RedirectResponse:
    """Send the browser to Google's consent screen."""
    return RedirectResponse(oauth_service.build_authorization_url())


@router.get("/google/callback")
async def google_callback(
    db: AsyncSession = Depends(get_db),
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
) -> dict:
    if error:
        raise HTTPException(status_code=400, detail=f"google error: {error}")
    if not code or not state:
        raise HTTPException(status_code=400, detail="missing code or state")
    if not oauth_service.verify_state(state):
        raise HTTPException(status_code=400, detail="invalid or expired state")

    tokens = await oauth_service.exchange_code(code)
    refresh_token = tokens.get("refresh_token")
    if not refresh_token:
        # Google only returns a refresh token on first consent; revoke access
        # in the Google account and retry to force a fresh one.
        raise HTTPException(
            status_code=400,
            detail="no refresh_token returned; revoke prior access and retry",
        )

    email = await oauth_service.get_email(tokens["access_token"])

    # Upsert the user.
    user = await db.scalar(select(User).where(User.email == email))
    if not user:
        user = User(email=email)
        db.add(user)
        await db.flush()

    # Upsert the email account, refreshing the stored (encrypted) token.
    account = await db.scalar(
        select(EmailAccount).where(
            EmailAccount.user_id == user.id,
            EmailAccount.email_address == email,
        )
    )
    enc = encrypt(refresh_token)
    if account:
        account.encrypted_refresh_token = enc
        account.status = "active"
    else:
        account = EmailAccount(
            user_id=user.id,
            email_address=email,
            encrypted_refresh_token=enc,
            status="active",
        )
        db.add(account)

    await db.commit()
    await db.refresh(account)

    # Start a Gmail watch so inbound mail is pushed to our Pub/Sub topic, and
    # seed the history cursor. Only if a topic is configured; failures here must
    # not break the connect flow (outbound still works without inbound).
    settings = get_settings()
    watch_status = "skipped (no GMAIL_PUBSUB_TOPIC)"
    if settings.gmail_pubsub_topic:
        try:
            watch = await gmail_service.start_watch(
                refresh_token, settings.gmail_pubsub_topic
            )
            account.last_history_id = str(watch.get("historyId"))
            await db.commit()
            watch_status = "active"
        except Exception as exc:  # noqa: BLE001 — inbound is best-effort here
            watch_status = f"failed: {exc}"[:200]

    return {
        "status": "connected",
        "email": email,
        "email_account_id": str(account.id),
        "inbound_watch": watch_status,
    }
