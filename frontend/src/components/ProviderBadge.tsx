import type { HealthResponse } from "../types";

interface Props {
  health: HealthResponse | null;
  error: boolean;
}

// design.md decision #4: the active model provider is always visible near the composer, never
// tucked into a settings panel — local-vs-cloud is a named, user-relevant trade-off in this
// product (see PRD.md risks), not an implementation detail to hide.
export function ProviderBadge({ health, error }: Props) {
  if (error) {
    return (
      <span
        role="status"
        className="inline-flex items-center gap-1.5 rounded-full bg-red-50 px-3 py-1 text-xs font-medium text-red-700"
      >
        <span aria-hidden="true">&#9679;</span>
        Backend unreachable
      </span>
    );
  }

  if (!health) {
    return (
      <span
        role="status"
        className="inline-flex items-center gap-1.5 rounded-full bg-neutral-100 px-3 py-1 text-xs font-medium text-neutral-500"
      >
        Checking backend&hellip;
      </span>
    );
  }

  const isOllama = health.provider === "ollama";
  const ollamaDown = isOllama && !health.ollama_reachable;

  return (
    <span
      role="status"
      className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium ${
        ollamaDown ? "bg-amber-50 text-amber-700" : "bg-emerald-50 text-emerald-700"
      }`}
    >
      <span aria-hidden="true">&#9679;</span>
      {ollamaDown ? "Ollama unreachable" : `Provider: ${health.provider}`}
    </span>
  );
}
