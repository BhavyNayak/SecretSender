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

- FastAPI app with `/`, health checks, and interactive docs.
- Google OAuth connect flow (`/auth/google` + callback) — links a Gmail
  account and stores its refresh token encrypted at rest.
- Telegram webhook with secret-token verification.
- Telegram → email routing with per-message deduplication and delivery logging.
- Outbound email send endpoint; read-only conversation + message views.
- Gmail send helper and Telegram Bot API client.
- Full Postgres schema and a Dockerfile for deployment.

Not yet built: Gmail inbound (Pub/Sub watch) → Telegram, a background retry
worker, and the React dashboard.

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
  requirements.txt
  Dockerfile
  .env.example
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
