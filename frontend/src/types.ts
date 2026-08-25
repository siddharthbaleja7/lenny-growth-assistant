// Mirrors backend/app/schemas/session.py and artifact.py — keep in sync with those Pydantic
// models. Field names match the API's JSON exactly (snake_case), no client-side renaming.

export type ModelProvider = "anthropic" | "ollama" | "groq";

export interface SessionSummary {
  session_id: string;
  created_at: string;
  updated_at: string;
  client_label: string | null;
  model_provider: ModelProvider;
}

export interface MessageOut {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  provider_used: ModelProvider | null;
  model_name: string | null;
  created_at: string;
  artifact_id: string | null;
}

export interface SessionDetail {
  session_id: string;
  model_provider: ModelProvider;
  messages: MessageOut[];
}

export interface SourceOut {
  episode_title: string;
  guest_name: string | null;
  chunk_id: string;
  relevance_score: number;
}

export type Intent = "answer_question" | "write_essay" | "generate_artifact";

export interface SendMessageResponse {
  message_id: string;
  content: string;
  provider_used: ModelProvider | null;
  model_name: string | null;
  latency_ms: number;
  intent: Intent;
  sources: SourceOut[];
  artifact_id: string | null;
}

export interface ArtifactOut {
  artifact_id: string;
  type: "markdown" | "html";
  title: string | null;
  content: string;
  created_at: string;
}

export interface HealthResponse {
  status: string;
  db: string;
  provider: ModelProvider;
  ollama_reachable: boolean;
}

export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    detail: string | null;
  };
}
