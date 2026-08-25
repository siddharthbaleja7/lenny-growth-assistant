import { useEffect, useRef } from "react";
import { Composer } from "./Composer";
import { MessageBubble } from "./MessageBubble";
import { ProviderBadge } from "./ProviderBadge";
import type { HealthResponse, MessageOut } from "../types";

const SUGGESTIONS = [
  "How should I think about building a growth model for a marketplace business?",
  "What's the ICE framework for prioritizing growth experiments?",
  "Turn this into an essay: what makes a great product manager?",
];

interface Props {
  messages: MessageOut[];
  onSend: (content: string) => void;
  sending: boolean;
  sendError: string | null;
  health: HealthResponse | null;
  healthError: boolean;
  hasSession: boolean;
  onOpenSidebar: () => void;
}

export function ChatPane({
  messages,
  onSend,
  sending,
  sendError,
  health,
  healthError,
  hasSession,
  onOpenSidebar,
}: Props) {
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, sending]);

  return (
    <main className="flex h-full min-w-0 flex-1 flex-col">
      <header className="flex items-center justify-between border-b border-neutral-200 px-4 py-2.5">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onOpenSidebar}
            aria-label="Open session list"
            className="rounded p-1 text-neutral-500 hover:bg-neutral-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-neutral-900 lg:hidden"
          >
            &#9776;
          </button>
          <h1 className="text-sm font-medium text-neutral-700">Lenny Growth Assistant</h1>
        </div>
        <ProviderBadge health={health} error={healthError} />
      </header>

      <div
        ref={scrollRef}
        role="log"
        aria-live="polite"
        aria-label="Conversation"
        className="flex-1 space-y-4 overflow-y-auto p-4"
      >
        {!hasSession && (
          <div className="flex h-full flex-col items-center justify-center gap-4 text-center">
            <p className="text-sm text-neutral-400">Ask a product or growth question, grounded in Lenny's Podcast.</p>
            <div className="flex flex-col gap-2">
              {SUGGESTIONS.map((s) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => onSend(s)}
                  className="rounded-full border border-neutral-200 px-4 py-2 text-sm text-neutral-600 hover:border-neutral-400 hover:text-neutral-900 focus-visible:outline focus-visible:outline-2 focus-visible:outline-neutral-900"
                >
                  {s}
                </button>
              ))}
            </div>
          </div>
        )}

        {hasSession && messages.length === 0 && !sending && (
          <p className="pt-8 text-center text-sm text-neutral-400">
            New session started — ask your first question.
          </p>
        )}

        {messages.map((m) => (
          <MessageBubble key={m.id} message={m} />
        ))}

        {sending && (
          <div className="flex justify-start">
            <div className="flex items-center gap-2 rounded-lg border border-neutral-200 bg-white px-4 py-3 text-sm text-neutral-400">
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-neutral-400" aria-hidden="true" />
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-neutral-400 [animation-delay:150ms]" aria-hidden="true" />
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-neutral-400 [animation-delay:300ms]" aria-hidden="true" />
              <span className="sr-only">Assistant is thinking…</span>
            </div>
          </div>
        )}

        {sendError && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"
          >
            <span aria-hidden="true">&#9888;</span>
            <span>{sendError}</span>
          </div>
        )}
      </div>

      <Composer onSend={onSend} disabled={sending} />
    </main>
  );
}
