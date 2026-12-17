import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../services/api";
import type { Conversation } from "../types";
import StatusBadge from "../components/StatusBadge";

export default function Conversations() {
  const [items, setItems] = useState<Conversation[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.listConversations().then(setItems).catch((e: Error) => setError(e.message));
  }, []);

  return (
    <>
      <h1>Conversations</h1>
      {error && <p className="error">Failed to load: {error}</p>}
      {!items && !error && <p className="muted">Loading...</p>}
      {items && items.length === 0 && <p className="muted">No conversations yet.</p>}
      {items && items.length > 0 && (
        <table className="table">
          <thead>
            <tr><th>Email</th><th>Status</th><th>Created</th></tr>
          </thead>
          <tbody>
            {items.map((c) => (
              <tr key={c.id}>
                <td><Link to={`/conversations/${c.id}`}>{c.allowed_email}</Link></td>
                <td><StatusBadge value={c.status} /></td>
                <td>{new Date(c.created_at).toLocaleString()}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}
