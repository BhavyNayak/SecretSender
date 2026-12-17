export type MessageSource = "email" | "telegram";

export interface Message {
  id: string;
  source: MessageSource;
  body: string;
  status: string;
  created_at: string;
}

export interface Conversation {
  id: string;
  allowed_email: string;
  status: string;
  created_at: string;
}

export interface ConversationDetail extends Omit<Conversation, "created_at"> {
  created_at?: string;
  messages: Message[];
}

export interface SendEmailRequest {
  email_account_id: string;
  to: string;
  subject: string;
  body: string;
}

export interface SendEmailResponse {
  status: string;
  gmail_message_id: string;
}

export interface ConnectChatRequest {
  email_account_id: string;
  chat_id: number;
  telegram_user_id?: number;
  username?: string;
}

export interface ConnectChatResponse {
  status: string;
  telegram_account_id: string;
  chat_id: number;
  verified: boolean;
}

export interface CreateConversationRequest {
  email_account_id: string;
  telegram_account_id: string;
  allowed_email: string;
}

export interface CreateConversationResponse {
  id: string;
  allowed_email: string;
  status: string;
}
