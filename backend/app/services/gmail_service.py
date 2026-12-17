"""Gmail send helper via the Gmail REST API.

Uses a stored OAuth refresh token (encrypted at rest) to mint a short-lived
access token, then sends a plain-text message. Incoming mail (Pub/Sub watch)
is handled separately and is not part of this MVP helper.
"""
import base64
from email.message import EmailMessage

import httpx

from app.core.config import get_settings

TOKEN_URL = "https://oauth2.googleapis.com/token"
GMAIL_SEND_URL = (
    "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
)


class GmailService:
    async def _access_token(self, refresh_token: str) -> str:
        settings = get_settings()
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(
                TOKEN_URL,
                data={
                    "client_id": settings.google_client_id,
                    "client_secret": settings.google_client_secret,
                    "refresh_token": refresh_token,
                    "grant_type": "refresh_token",
                },
            )
            resp.raise_for_status()
            return resp.json()["access_token"]

    async def send_email(
        self,
        refresh_token: str,
        sender: str,
        to: str,
        subject: str,
        body: str,
    ) -> dict:
        access_token = await self._access_token(refresh_token)

        msg = EmailMessage()
        msg["From"] = sender
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(body)

        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()

        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(
                GMAIL_SEND_URL,
                headers={"Authorization": f"Bearer {access_token}"},
                json={"raw": raw},
            )
            resp.raise_for_status()
            return resp.json()


gmail_service = GmailService()
