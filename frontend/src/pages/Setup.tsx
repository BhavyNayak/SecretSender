import { useState } from "react";
import { api } from "../services/api";

export default function Setup() {
  // Step 1 — register the Telegram chat.
  const [emailAccountId, setEmailAccountId] = useState("");
  const [chatId, setChatId] = useState("");
  const [username, setUsername] = useState("");
  const [telegramAccountId, setTelegramAccountId] = useState("");
  const [connectMsg, setConnectMsg] = useState<string | null>(null);
  const [connectErr, setConnectErr] = useState<string | null>(null);

  // Step 2 — create the conversation mapping.
  const [allowedEmail, setAllowedEmail] = useState("");
  const [convMsg, setConvMsg] = useState<string | null>(null);
  const [convErr, setConvErr] = useState<string | null>(null);

  async function onConnect(e: React.FormEvent) {
    e.preventDefault();
    setConnectMsg(null);
    setConnectErr(null);
    try {
      const res = await api.connectChat({
        email_account_id: emailAccountId.trim(),
        chat_id: Number(chatId.trim()),
        username: username.trim() || undefined,
      });
      setTelegramAccountId(res.telegram_account_id);
      setConnectMsg(
        `Chat ${res.chat_id} connected (verified). telegram_account_id filled in below.`,
      );
    } catch (err) {
      setConnectErr(err instanceof Error ? err.message : String(err));
    }
  }

  async function onCreate(e: React.FormEvent) {
    e.preventDefault();
    setConvMsg(null);
    setConvErr(null);
    try {
      const res = await api.createConversation({
        email_account_id: emailAccountId.trim(),
        telegram_account_id: telegramAccountId.trim(),
        allowed_email: allowedEmail.trim(),
      });
      setConvMsg(`Conversation created (${res.status}) for ${res.allowed_email}.`);
    } catch (err) {
      setConvErr(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <>
      <h1>Setup</h1>
      <p className="muted">
        Link a verified Telegram chat to your connected Gmail account, then
        create the conversation that routes messages between them.
      </p>

      <section className="card">
        <h2>1. Connect a Telegram chat</h2>
        <p className="muted">
          Send your bot a message first, then paste the chat id here. The
          email_account_id comes from the Connect Gmail step.
        </p>
        <form onSubmit={onConnect}>
          <label>
            Email account id
            <input
              value={emailAccountId}
              onChange={(e) => setEmailAccountId(e.target.value)}
              placeholder="uuid from /auth/google"
              required
            />
          </label>
          <label>
            Telegram chat id
            <input
              value={chatId}
              onChange={(e) => setChatId(e.target.value)}
              placeholder="e.g. 8234860031"
              inputMode="numeric"
              required
            />
          </label>
          <label>
            Username (optional)
            <input
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="display label"
            />
          </label>
          <button className="button" type="submit">
            Connect chat
          </button>
        </form>
        {connectMsg && <p className="ok">{connectMsg}</p>}
        {connectErr && <p className="error">{connectErr}</p>}
      </section>

      <section className="card">
        <h2>2. Create the conversation</h2>
        <form onSubmit={onCreate}>
          <label>
            Telegram account id
            <input
              value={telegramAccountId}
              onChange={(e) => setTelegramAccountId(e.target.value)}
              placeholder="auto-filled after step 1"
              required
            />
          </label>
          <label>
            Allowed email
            <input
              type="email"
              value={allowedEmail}
              onChange={(e) => setAllowedEmail(e.target.value)}
              placeholder="person@example.com"
              required
            />
          </label>
          <button className="button" type="submit">
            Create conversation
          </button>
        </form>
        {convMsg && <p className="ok">{convMsg}</p>}
        {convErr && <p className="error">{convErr}</p>}
      </section>
    </>
  );
}
