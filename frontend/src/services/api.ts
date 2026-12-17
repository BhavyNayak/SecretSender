import type {
  ConnectChatRequest,
  ConnectChatResponse,
  Conversation,
  ConversationDetail,
  CreateConversationRequest,
  CreateConversationResponse,
  SendEmailRequest,
  SendEmailResponse,
} from "../types";

export const API_BASE: string = (
  import.meta.env.VITE_API_BASE ?? "http://localhost:8000"
).replace(/\/$/, "");

const PREFIX = `${API_BASE}/api/v1`;

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${PREFIX}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    throw new Error(`${res.status} ${res.statusText}`);
  }
  return (await res.json()) as T;
}

export const googleConnectUrl = `${PREFIX}/auth/google`;

export const api = {
  health: () => request<{ status: string }>("/health"),
  listConversations: () => request<Conversation[]>("/conversations"),
  getConversation: (id: string) =>
    request<ConversationDetail>(`/conversations/${encodeURIComponent(id)}`),
  sendEmail: (body: SendEmailRequest) =>
    request<SendEmailResponse>("/email/send", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  connectChat: (body: ConnectChatRequest) =>
    request<ConnectChatResponse>("/telegram/connect", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  createConversation: (body: CreateConversationRequest) =>
    request<CreateConversationResponse>("/conversations", {
      method: "POST",
      body: JSON.stringify(body),
    }),
};
