# SecretSender

A personal **Email ↔ Telegram relay** for your own accounts and devices.
Send an email and have it arrive as a Telegram message; reply in Telegram and
have it go back out as an email. Built with FastAPI + Postgres + the Telegram
Bot API + the Gmail API.

> This is a personal integration for accounts and devices **you own and are
> authorized to use**. It is not end-to-end encrypted — your server, Google,
> and Telegram all handle the message in plaintext — so don't treat it as a
> confidential or monitoring-proof channel.

## Status

MVP backend scaffold. Working today:

- FastAPI app with `/`, health checks, interactive docs, and CORS for the
  dashboard.
- Google OAuth connect flow (`/auth/google` + callback) — links a Gmail
  account, stores its refresh token encrypted at rest, and starts a Gmail
  `watch` to seed the inbound history cursor.
- **Two-way bridge:**
  - Telegram → email: webhook (secret-token verified) → dedup → Gmail send.
  - Email → Telegram: Gmail `users.watch` → Pub/Sub push (`/email/pubsub`) →
    history diff → sender allowlist check → dedup → Telegram send.
- Background retry worker (`python -m app.workers.message_worker`) with
  exponential backoff for failed deliveries.
- Per-message deduplication and delivery logging throughout.
- Setup endpoints (no SQL needed): `POST /telegram/connect` registers +
  verifies a chat, `POST /conversations` creates a mapping. An unconnected
  chat that messages the bot is told its own chat id, for onboarding.
- **Multi-contact reply routing:** each contact is its own conversation. A
  relayed message carries the Gmail thread id (recorded in `thread_routes`)
  and a `[#tag]` in the subject, so your email reply is routed back to the
  correct contact even when several contacts share one inbox.
- React + TypeScript dashboard (`frontend/`): connect Gmail, a **Setup** page
  that drives the two endpoints above, conversations list, message threads,
  and a backend health indicator.
- Full Postgres schema, a Dockerfile, and a Vercel deploy guide
  ([docs/DEPLOY.md](docs/DEPLOY.md)).

Not yet built: OIDC-JWT verification of Pub/Sub pushes (currently a shared
secret), scheduled weekly `watch` renewal, and a send-from-dashboard UI.

## Layout

```
backend/
  app/
    main.py            FastAPI entrypoint
    core/              config + encryption
    database/          async SQLAlchemy session
    models/            ORM models (mirror database/schema.sql)
    services/          telegram / gmail / oauth / routing
    api/               health · auth · telegram · email · conversations
    workers/           message_worker (retry with backoff)
  requirements.txt
  Dockerfile
  .env.example
frontend/              React + TypeScript (Vite) dashboard
database/
  schema.sql
docs/
  architecture.md
```

## Run locally

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # then fill in the values
uvicorn app.main:app --reload
```

Generate an encryption key for `.env`:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Apply the schema to your Postgres/Supabase database:

```bash
psql "$DATABASE_URL" -f database/schema.sql
```

Open http://localhost:8000/docs for the interactive API.

## Security notes

- `.env`, tokens, and keys are gitignored — never commit secrets.
- OAuth refresh tokens are encrypted at rest (`core/security.py`).
- Every conversation can email only its one `allowed_email` address.
- `UNIQUE(source, external_message_id)` prevents relaying a message twice.
