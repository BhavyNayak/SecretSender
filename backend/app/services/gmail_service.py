"""Gmail helper via the Gmail REST API.

Uses a stored OAuth refresh token (encrypted at rest) to mint a short-lived
access token, then sends plain-text mail (outbound) and reads change history
and messages (inbound, driven by a Pub/Sub `users.watch` subscription).
"""
import base64
from email.message import EmailMessage

import httpx

from app.core.config import get_settings

TOKEN_URL = "https://oauth2.googleapis.com/token"
GMAIL_API_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"
GMAIL_SEND_URL = f"{GMAIL_API_BASE}/messages/send"
GMAIL_WATCH_URL = f"{GMAIL_API_BASE}/watch"
GMAIL_HISTORY_URL = f"{GMAIL_API_BASE}/history"
GMAIL_MESSAGES_URL = f"{GMAIL_API_BASE}/messages"


def _decode_b64url(data: str) -> bytes:
    """Decode a Gmail base64url string, tolerating missing padding."""
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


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
        thread_id: str | None = None,
        in_reply_to: str | None = None,
        message_id: str | None = None,
    ) -> dict:
        """Send plain-text mail. Optionally thread it.

        thread_id appends the message to an existing Gmail thread; in_reply_to
        (an RFC Message-ID) sets the In-Reply-To/References headers so replies
        stay in one thread; message_id sets this message's own Message-ID so a
        later reply can reference it.
        Returns the Gmail API response, which includes `id` and `threadId`.
        """
        access_token = await self._access_token(refresh_token)

        msg = EmailMessage()
        msg["From"] = sender
        msg["To"] = to
        msg["Subject"] = subject
        if message_id:
            msg["Message-ID"] = message_id
        if in_reply_to:
            msg["In-Reply-To"] = in_reply_to
            msg["References"] = in_reply_to
        msg.set_content(body)

        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
        payload: dict = {"raw": raw}
        if thread_id:
            payload["threadId"] = thread_id

        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(
                GMAIL_SEND_URL,
                headers={"Authorization": f"Bearer {access_token}"},
                json=payload,
            )
            resp.raise_for_status()
            return resp.json()

    # --- Inbound (Pub/Sub watch) ---------------------------------------

    async def start_watch(
        self,
        refresh_token: str,
        topic_name: str,
        label_ids: list[str] | None = None,
    ) -> dict:
        """Ask Gmail to publish change notifications to a Pub/Sub topic.

        Returns {"historyId": "...", "expiration": "..."}; the watch must be
        renewed before it expires (Gmail caps it at ~7 days). Store the
        returned historyId as the initial cursor for the account.
        """
        access_token = await self._access_token(refresh_token)
        body: dict = {"topicName": topic_name}
        if label_ids is not None:
            body["labelIds"] = label_ids

        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(
                GMAIL_WATCH_URL,
                headers={"Authorization": f"Bearer {access_token}"},
                json=body,
            )
            resp.raise_for_status()
            return resp.json()

    async def get_history(
        self,
        refresh_token: str,
        start_history_id: str,
        history_types: str = "messageAdded",
    ) -> list[dict]:
        """List history records since start_history_id, following pagination.

        Returns the concatenated `history` records (each may carry
        `messagesAdded`). Gmail returns a 404 if start_history_id is too old;
        callers should then re-sync from a fresh watch historyId.
        """
        access_token = await self._access_token(refresh_token)
        headers = {"Authorization": f"Bearer {access_token}"}
        params: dict = {
            "startHistoryId": start_history_id,
            "historyType": history_types,
        }
        records: list[dict] = []
        async with httpx.AsyncClient(timeout=15) as client:
            while True:
                resp = await client.get(
                    GMAIL_HISTORY_URL, headers=headers, params=params
                )
                resp.raise_for_status()
                data = resp.json()
                records.extend(data.get("history", []))
                page_token = data.get("nextPageToken")
                if not page_token:
                    return records
                params = {**params, "pageToken": page_token}

    async def get_message(self, refresh_token: str, message_id: str) -> dict:
        """Fetch a single message (format=full) by its Gmail id."""
        access_token = await self._access_token(refresh_token)
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(
                f"{GMAIL_MESSAGES_URL}/{message_id}",
                headers={"Authorization": f"Bearer {access_token}"},
                params={"format": "full"},
            )
            resp.raise_for_status()
            return resp.json()

    @staticmethod
    def extract_sender_and_body(message: dict) -> tuple[str, str]:
        """Pull the From address and a plaintext body out of a Gmail message.

        Walks the MIME part tree for the first text/plain part and base64url
        decodes it; falls back to the message `snippet` when no text/plain
        part is present (e.g. HTML-only mail).
        """
        payload = message.get("payload", {})

        sender = ""
        for header in payload.get("headers", []):
            if header.get("name", "").lower() == "from":
                sender = header.get("value", "")
                break

        body = _extract_plaintext(payload)
        if not body:
            body = message.get("snippet", "")
        return sender, body

    @staticmethod
    def get_header(message: dict, name: str) -> str:
        """Return a header value (case-insensitive) from a Gmail message, or ''."""
        want = name.lower()
        for header in message.get("payload", {}).get("headers", []):
            if header.get("name", "").lower() == want:
                return header.get("value", "")
        return ""


def _extract_plaintext(part: dict) -> str:
    """Depth-first search a MIME part tree for text/plain content."""
    mime_type = part.get("mimeType", "")
    data = part.get("body", {}).get("data")
    if mime_type == "text/plain" and data:
        return _decode_b64url(data).decode("utf-8", errors="replace")
    for sub in part.get("parts", []):
        found = _extract_plaintext(sub)
        if found:
            return found
    return ""


gmail_service = GmailService()
