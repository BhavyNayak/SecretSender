import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../services/api";
import type { ConversationDetail as Detail } from "../types";
import SourceBadge from "../components/SourceBadge";
import StatusBadge from "../components/StatusBadge";

export default function ConversationDetail() {
  const { id } = useParams<{ id: string }>();
  const [data, setData] = useState<Detail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!id) return;
    setData(null);
    setError(null);
    api.getConversation(id).then(setData).catch((e: Error) => setError(e.message));
  }, [id]);

  return (
    <>
      <p><Link to="/conversations">&larr; Conversations</Link></p>
      {error && <p className="error">Failed to load: {error}</p>}
      {!data && !error && <p className="muted">Loading...</p>}
      {data && (
        <>
          <h1>{data.allowed_email} <StatusBadge value={data.status} /></h1>
          {data.messages.length === 0 && <p className="muted">No messages yet.</p>}
          <ul className="thread">
            {data.messages.map((m) => (
              <li key={m.id} className={`msg ${m.source}`}>
                <div className="meta">
                  <SourceBadge source={m.source} />
                  <StatusBadge value={m.status} />
                  <time>{new Date(m.created_at).toLocaleString()}</time>
                </div>
                <div className="body">{m.body}</div>
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  );
}
