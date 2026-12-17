"""Thin wrapper over the Telegram Bot API."""
import httpx

from app.core.config import get_settings

API_BASE = "https://api.telegram.org"


class TelegramService:
    def __init__(self) -> None:
        self._token = get_settings().telegram_bot_token

    @property
    def _url(self) -> str:
        return f"{API_BASE}/bot{self._token}"

    async def send_message(self, chat_id: int, text: str) -> dict:
        """Send a plain-text message to a chat the bot already knows.

        A bot cannot message a user who has never pressed Start — the
        user must open the bot first, which is how we learn their chat_id.
        """
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(
                f"{self._url}/sendMessage",
                json={"chat_id": chat_id, "text": text},
            )
            resp.raise_for_status()
            return resp.json()

    async def set_webhook(self, url: str, secret_token: str) -> dict:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(
                f"{self._url}/setWebhook",
                json={"url": url, "secret_token": secret_token},
            )
            resp.raise_for_status()
            return resp.json()

    async def get_webhook_info(self) -> dict:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(f"{self._url}/getWebhookInfo")
            resp.raise_for_status()
            return resp.json()


telegram_service = TelegramService()
