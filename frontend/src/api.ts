import type {
  ApiErrorBody,
  ArtifactOut,
  HealthResponse,
  SendMessageResponse,
  SessionDetail,
  SessionSummary,
} from "./types";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  code: string;
  status: number;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...init?.headers },
    });
  } catch {
    throw new ApiError(0, "NETWORK_ERROR", "Could not reach the backend. Is it running?");
  }

  if (!response.ok) {
    let body: ApiErrorBody | null = null;
    try {
      body = await response.json();
    } catch {
      // response wasn't JSON — fall through to a generic message below
    }
    throw new ApiError(
      response.status,
      body?.error?.code ?? "UNKNOWN_ERROR",
      body?.error?.message ?? `Request failed with status ${response.status}`,
    );
  }

  return response.json() as Promise<T>;
}

export const api = {
  health: () => request<HealthResponse>("/health"),

  createSession: (clientLabel?: string) =>
    request<SessionSummary>("/sessions", {
      method: "POST",
      body: JSON.stringify({ client_label: clientLabel ?? null }),
    }),

  listSessions: () => request<{ sessions: SessionSummary[] }>("/sessions"),

  getSession: (sessionId: string) => request<SessionDetail>(`/sessions/${sessionId}`),

  sendMessage: (sessionId: string, content: string) =>
    request<SendMessageResponse>(`/sessions/${sessionId}/messages`, {
      method: "POST",
      body: JSON.stringify({ content }),
    }),

  getArtifact: (artifactId: string) => request<ArtifactOut>(`/artifacts/${artifactId}`),
};
