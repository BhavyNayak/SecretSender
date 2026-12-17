# SecretSender — Architecture

## Components

- **FastAPI backend** — webhook endpoints, message routing, validation.
- **Postgres (Supabase)** — users, accounts, conversations, messages, delivery logs.
- **Telegram Bot API** — inbound updates (webhook) and outbound `sendMessage`.
- **Gmail API** — outbound send now; inbound via Pub/Sub `users.watch` (planned).

## Message flow

### Telegram → Email (built)

1. Telegram POSTs an update to `/api/v1/telegram/webhook`.
2. We verify the `X-Telegram-Bot-Api-Secret-Token` header.
3. `routing_service` finds the verified `telegram_account` by `chat_id`, then
   its active `conversation`.
4. The message is stored (deduped by `UNIQUE(source, external_message_id)`).
5. Gmail sends the text to the conversation's `allowed_email`.
6. A `delivery_log` row records success or failure.

### Email → Telegram (planned)

1. Gmail `users.watch` posts a change notification to Google Cloud Pub/Sub.
2. Pub/Sub calls `/api/v1/email/pubsub`; we fetch new messages via history id.
3. Validate sender against the conversation allowlist.
4. `sendMessage` delivers the body to the linked `chat_id`.

## Key constraints

- A bot cannot start a chat with a user who has never pressed **Start** — the
  user opens the bot first, which is how we learn their `chat_id`.
- Telegram retains undelivered bot updates up to 24h; Gmail watches expire and
  must be renewed (at least weekly).
- Not end-to-end encrypted: the relay server sees plaintext.

## Planned next

- OAuth connect endpoints (`/api/v1/auth/google`).
- Gmail inbound (Pub/Sub) → Telegram.
- Background worker with retry/backoff and a dead-letter path.
- React + TypeScript dashboard for connections and delivery history.
