import type { SessionSummary } from "../types";

interface Props {
  sessions: SessionSummary[];
  activeSessionId: string | null;
  onSelectSession: (sessionId: string) => void;
  onNewChat: () => void;
  loading: boolean;
}

export function Sidebar({ sessions, activeSessionId, onSelectSession, onNewChat, loading }: Props) {
  return (
    <aside className="flex h-full w-64 shrink-0 flex-col border-r border-neutral-200 bg-white">
      <div className="p-3">
        <button
          type="button"
          onClick={onNewChat}
          className="w-full rounded-md bg-neutral-900 px-3 py-2 text-sm font-medium text-white hover:bg-neutral-700 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900"
        >
          + New chat
        </button>
      </div>
      <nav aria-label="Session history" className="flex-1 overflow-y-auto px-2 pb-3">
        {loading && sessions.length === 0 ? (
          <p className="px-2 py-4 text-sm text-neutral-400">Loading sessions&hellip;</p>
        ) : sessions.length === 0 ? (
          <p className="px-2 py-4 text-sm text-neutral-400">No sessions yet.</p>
        ) : (
          <ul className="space-y-1">
            {sessions.map((s) => (
              <li key={s.session_id}>
                <button
                  type="button"
                  onClick={() => onSelectSession(s.session_id)}
                  aria-current={s.session_id === activeSessionId ? "true" : undefined}
                  className={`w-full truncate rounded-md px-2 py-2 text-left text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900 ${
                    s.session_id === activeSessionId
                      ? "bg-neutral-100 font-medium text-neutral-900"
                      : "text-neutral-600 hover:bg-neutral-50"
                  }`}
                >
                  {s.client_label || `Session ${s.session_id.slice(0, 8)}`}
                </button>
              </li>
            ))}
          </ul>
        )}
      </nav>
    </aside>
  );
}
