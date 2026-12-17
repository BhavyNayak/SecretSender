# Deploying SecretSender to Vercel

SecretSender is a monorepo (a FastAPI backend and a Vite frontend). On Vercel
the simplest approach is **two projects from the same GitHub repo**, each with a
different **Root Directory**. Vercel auto-detects FastAPI and Vite, so no
`vercel.json` is required.

## Prerequisites

- The repo is pushed to GitHub (it is: `BhavyNayak/SecretSender`).
- A Supabase database with `database/schema.sql` already applied.
- Your Telegram, Google OAuth, and (for inbound) Pub/Sub values ready.

## 1. Backend project

1. Vercel → **Add New → Project** → import `BhavyNayak/SecretSender`.
2. **Root Directory: `backend`**. Vercel detects the FastAPI app in
   `app/main.py` automatically.
3. Add Environment Variables (Production), the same keys as `backend/.env.example`:
   - `DATABASE_URL` — use the Supabase **Transaction pooler** URL (port `6543`)
     for serverless, with the `postgresql+asyncpg://` prefix. The engine already
     sets `statement_cache_size=0`, which the pooler requires.
   - `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`
   - `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`
   - `GOOGLE_REDIRECT_URI` — `https://<backend-domain>/api/v1/auth/google/callback`
   - `GMAIL_PUBSUB_TOPIC`, `PUBSUB_VERIFICATION_TOKEN`
   - `ENCRYPTION_KEY`
   - `APP_ENV=production` (switches the DB engine to NullPool for serverless)
   - `CORS_ORIGINS` — your frontend domain, e.g. `https://<frontend-domain>`
4. Deploy. Note the backend domain, e.g. `https://secretsender-api.vercel.app`.

> The retry worker (`app/workers/message_worker.py`) is a long-running process
> and does **not** run on Vercel's serverless functions. Delivery still works
> inline via the webhook/Pub/Sub handlers; run the worker elsewhere (a small
> VM, a cron host, or Render) if you want automatic retries.

## 2. Frontend project

1. Vercel → **Add New → Project** → import the **same** repo again.
2. **Root Directory: `frontend`**. Vercel detects Vite.
3. Environment Variable (Production):
   - `VITE_API_BASE` = the backend domain from step 1 (no trailing slash).
4. Deploy. Note the frontend domain.

## 3. Post-deploy wiring

Now that you have stable HTTPS URLs:

1. **Google Console** → OAuth client → add the authorized redirect URI:
   `https://<backend-domain>/api/v1/auth/google/callback`
   (and make sure `GOOGLE_REDIRECT_URI` matches it exactly).
2. **CORS** → confirm `CORS_ORIGINS` on the backend includes the frontend
   domain, then redeploy the backend if you changed it.
3. **Telegram webhook**:
   ```bash
   curl "https://api.telegram.org/bot<TOKEN>/setWebhook?url=https://<backend-domain>/api/v1/telegram/webhook&secret_token=<TELEGRAM_WEBHOOK_SECRET>"
   ```
4. **Gmail Pub/Sub push subscription** → set the endpoint to:
   `https://<backend-domain>/api/v1/email/pubsub?token=<PUBSUB_VERIFICATION_TOKEN>`

## 4. Connect and map (from the dashboard — no SQL)

1. Open the frontend → **Connect Gmail** → approve. The callback returns an
   `email_account_id`.
2. Message your bot once (so it has your chat id).
3. Dashboard → **Setup**:
   - Step 1: paste the `email_account_id` and your Telegram chat id → **Connect
     chat** (fills in the telegram_account_id).
   - Step 2: enter the allowed email → **Create conversation**.
4. Test both directions (Telegram ↔ email).
