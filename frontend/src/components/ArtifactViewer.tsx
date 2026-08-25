import { useEffect, useState } from "react";
import ReactMarkdown from "react-markdown";
import rehypeSanitize from "rehype-sanitize";
import remarkGfm from "remark-gfm";
import { api, ApiError } from "../api";
import type { ArtifactOut } from "../types";

interface Props {
  artifactId: string | null;
}

// Security boundary for untrusted, model-generated content — see PROJECT_BRIEF.md's artifact
// security requirement and architecture.md section 7.
//
// HTML artifacts render via <iframe sandbox="allow-scripts" srcDoc={...}> — deliberately:
//   - sandbox="allow-scripts" ONLY: no "allow-same-origin", so the iframe's origin is opaque.
//     Any script inside cannot read/write this page's DOM, cookies, or localStorage, and (per
//     browser same-origin rules) fetch/XHR calls from an opaque origin are blocked by CORS on
//     virtually every real target — this is what gives us "no network egress" without a proxy.
//   - srcDoc (not a blob: URL or a same-origin route serving the HTML): srcDoc content is never
//     given a real origin to begin with, so there's no URL an attacker-controlled script could
//     navigate the top frame to that would look like part of this app.
//   - The artifact's own <head> also carries a strict CSP (injected server-side in
//     artifact_gen.py, not trusted from model output) as a second, independent layer.
//
// Markdown artifacts render via react-markdown + rehype-sanitize (default schema) — never
// dangerouslySetInnerHTML — identical to MessageBubble's approach.
export function ArtifactViewer({ artifactId }: Props) {
  const [artifact, setArtifact] = useState<ArtifactOut | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showRaw, setShowRaw] = useState(false);
  const [iframeFailed, setIframeFailed] = useState(false);

  useEffect(() => {
    // No setState here when artifactId is falsy: the component returns null before reaching any
    // artifact-dependent JSX in that case (see the early return below), so there's nothing stale
    // to clear — avoids an unnecessary extra render pass.
    if (!artifactId) {
      return;
    }
    setLoading(true);
    setError(null);
    setShowRaw(false);
    setIframeFailed(false);
    api
      .getArtifact(artifactId)
      .then(setArtifact)
      .catch((err) => {
        const message = err instanceof ApiError ? err.message : "Could not load this artifact.";
        setError(message);
      })
      .finally(() => setLoading(false));
  }, [artifactId]);

  if (!artifactId) {
    return null;
  }

  return (
    <section
      aria-label="Artifact viewer"
      className="flex h-full w-full flex-col border-l border-neutral-200 bg-white"
    >
      <header className="flex items-center justify-between border-b border-neutral-200 px-4 py-2.5">
        <h2 className="truncate text-sm font-medium text-neutral-700">
          {artifact?.title || "Artifact"}
        </h2>
        {artifact && (
          <div className="flex items-center gap-2 text-xs">
            <span className="rounded-full bg-neutral-100 px-2 py-0.5 text-neutral-500">{artifact.type}</span>
            <button
              type="button"
              onClick={() => setShowRaw((v) => !v)}
              className="rounded px-2 py-0.5 text-neutral-500 hover:bg-neutral-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-neutral-900"
            >
              {showRaw ? "Rendered" : "Raw"}
            </button>
          </div>
        )}
      </header>

      <div className="flex-1 overflow-auto p-4">
        {loading && <ArtifactSkeleton />}

        {!loading && error && (
          <div className="flex items-center gap-2 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
            <span aria-hidden="true">&#9888;</span>
            <span>{error}</span>
          </div>
        )}

        {!loading && !error && artifact && showRaw && (
          <pre className="whitespace-pre-wrap break-words rounded-md bg-neutral-50 p-3 text-xs text-neutral-700">
            {artifact.content}
          </pre>
        )}

        {!loading && !error && artifact && !showRaw && artifact.type === "markdown" && (
          <div className="prose prose-sm prose-neutral max-w-none">
            <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeSanitize]}>
              {artifact.content}
            </ReactMarkdown>
          </div>
        )}

        {!loading && !error && artifact && !showRaw && artifact.type === "html" && (
          <div className="h-full min-h-[400px] overflow-hidden rounded-md border border-neutral-200">
            {iframeFailed ? (
              <div className="flex h-full flex-col items-center justify-center gap-2 p-6 text-center text-sm text-neutral-500">
                <span aria-hidden="true">&#9888;</span>
                <p>This artifact couldn&apos;t be rendered.</p>
                <button
                  type="button"
                  onClick={() => setShowRaw(true)}
                  className="rounded-md border border-neutral-300 px-3 py-1.5 text-xs hover:bg-neutral-50"
                >
                  View raw source instead
                </button>
              </div>
            ) : (
              <iframe
                title={artifact.title || "Generated HTML artifact"}
                sandbox="allow-scripts"
                srcDoc={artifact.content}
                onError={() => setIframeFailed(true)}
                className="h-full min-h-[400px] w-full"
              />
            )}
          </div>
        )}
      </div>
    </section>
  );
}

function ArtifactSkeleton() {
  return (
    <div className="animate-pulse space-y-3" aria-hidden="true">
      <div className="h-4 w-2/3 rounded bg-neutral-200" />
      <div className="h-4 w-full rounded bg-neutral-200" />
      <div className="h-4 w-5/6 rounded bg-neutral-200" />
      <div className="h-4 w-3/4 rounded bg-neutral-200" />
    </div>
  );
}
