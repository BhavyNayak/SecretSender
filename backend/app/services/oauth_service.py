"""Google OAuth 2.0 helper for connecting a Gmail account.

We request offline access so Google returns a refresh token, which we store
(encrypted) and later exchange for short-lived access tokens when sending mail.

State/CSRF: the `state` parameter is a Fernet token with a short TTL, so the
callback can verify it came from us without needing a server-side session store.
"""
from urllib.parse import urlencode

import httpx
from cryptography.fernet import InvalidToken

from app.core.config import get_settings
from app.core.security import decrypt, encrypt

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"

# openid+email so we can learn which address was connected;
# gmail.send so the relay can send outbound mail;
# gmail.readonly so we can start a watch and read inbound mail
# (users.watch / history.list / messages.get all require a read scope —
# gmail.send alone returns 403 on watch).
SCOPES = [
    "openid",
    "email",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.readonly",
]

STATE_TTL_SECONDS = 600


class OAuthService:
    def build_authorization_url(self) -> str:
        settings = get_settings()
        state = encrypt("google-oauth")
        params = {
            "client_id": settings.google_client_id,
            "redirect_uri": settings.google_redirect_uri,
            "response_type": "code",
            "scope": " ".join(SCOPES),
            "access_type": "offline",
            "prompt": "consent",
            "include_granted_scopes": "true",
            "state": state,
        }
        return f"{AUTH_URL}?{urlencode(params)}"

    def verify_state(self, state: str) -> bool:
        # decrypt enforces the token is one we issued; TTL guards replay.
        from app.core.security import _fernet  # local import: lazy key load

        try:
            _fernet().decrypt(state.encode(), ttl=STATE_TTL_SECONDS)
            return True
        except InvalidToken:
            return False

    async def exchange_code(self, code: str) -> dict:
        settings = get_settings()
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(
                TOKEN_URL,
                data={
                    "code": code,
                    "client_id": settings.google_client_id,
                    "client_secret": settings.google_client_secret,
                    "redirect_uri": settings.google_redirect_uri,
                    "grant_type": "authorization_code",
                },
            )
            resp.raise_for_status()
            return resp.json()

    async def get_email(self, access_token: str) -> str:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(
                USERINFO_URL,
                headers={"Authorization": f"Bearer {access_token}"},
            )
            resp.raise_for_status()
            return resp.json()["email"]


oauth_service = OAuthService()

__all__ = ["oauth_service", "encrypt", "decrypt"]
