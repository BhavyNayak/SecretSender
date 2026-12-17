-- SecretSender database schema (PostgreSQL / Supabase).
-- Apply with: psql "$DATABASE_URL" -f database/schema.sql

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS users (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email       TEXT UNIQUE NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS email_accounts (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                 UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    email_address           TEXT NOT NULL,
    encrypted_refresh_token TEXT NOT NULL,   -- encrypted at rest; never the raw token
    status                  TEXT NOT NULL DEFAULT 'active',
    last_history_id         TEXT,            -- Gmail history cursor for inbound Pub/Sub
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Idempotent migration for existing databases created before last_history_id.
ALTER TABLE email_accounts ADD COLUMN IF NOT EXISTS last_history_id TEXT;

CREATE TABLE IF NOT EXISTS telegram_accounts (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id          UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    telegram_user_id BIGINT NOT NULL,
    chat_id          BIGINT NOT NULL,
    username         TEXT,
    verified         BOOLEAN NOT NULL DEFAULT FALSE,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, chat_id)
);

CREATE TABLE IF NOT EXISTS conversations (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    email_account_id    UUID NOT NULL REFERENCES email_accounts(id) ON DELETE CASCADE,
    telegram_account_id UUID NOT NULL REFERENCES telegram_accounts(id) ON DELETE CASCADE,
    allowed_email       TEXT NOT NULL,   -- the only address this conversation may email
    status              TEXT NOT NULL DEFAULT 'active',
    reply_tag           TEXT,            -- [#tag] in subjects; routes replies back here
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Idempotent migration for databases created before reply_tag.
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS reply_tag TEXT;

CREATE TABLE IF NOT EXISTS messages (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id     UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    source              TEXT NOT NULL,   -- 'email' | 'telegram'
    external_message_id TEXT NOT NULL,   -- Gmail message id / Telegram update id
    body                TEXT NOT NULL,
    status              TEXT NOT NULL DEFAULT 'pending',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (source, external_message_id)   -- dedup: a message is relayed once
);

CREATE TABLE IF NOT EXISTS delivery_logs (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    message_id    UUID NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    destination   TEXT NOT NULL,   -- 'email' | 'telegram'
    status        TEXT NOT NULL,   -- 'delivered' | 'failed'
    error_message TEXT,
    attempted_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Maps a Gmail thread id to the conversation it belongs to, so an email reply
-- is routed back to the correct contact when several conversations share one
-- inbox. Recorded on every outbound Telegram->email relay.
CREATE TABLE IF NOT EXISTS thread_routes (
    gmail_thread_id TEXT PRIMARY KEY,
    conversation_id UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id);
CREATE INDEX IF NOT EXISTS idx_delivery_logs_message ON delivery_logs(message_id);
CREATE INDEX IF NOT EXISTS idx_telegram_chat ON telegram_accounts(chat_id);
CREATE INDEX IF NOT EXISTS idx_thread_routes_conversation ON thread_routes(conversation_id);
