import { useEffect, useState } from "react";
import { api, ApiError } from "./api";
import { ArtifactViewer } from "./components/ArtifactViewer";
import { ChatPane } from "./components/ChatPane";
import { Sidebar } from "./components/Sidebar";
import type { HealthResponse, MessageOut, SessionSummary } from "./types";

const ACTIVE_SESSION_KEY = "lenny_active_session_id";

function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState(false);

  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [sessionsLoading, setSessionsLoading] = useState(true);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<MessageOut[]>([]);

  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState<string | null>(null);

  const [activeArtifactId, setActiveArtifactId] = useState<string | null>(null);
  const [mobileView, setMobileView] = useState<"chat" | "artifact">("chat");
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);

  useEffect(() => {
    api
      .health()
      .then(setHealth)
      .catch(() => setHealthError(true));
  }, []);

  const loadSessions = () => {
    setSessionsLoading(true);
    api
      .listSessions()
      .then((res) => setSessions(res.sessions))
      .catch(() => {
        /* sidebar just stays empty — not fatal to the rest of the app */
      })
      .finally(() => setSessionsLoading(false));
  };

  useEffect(() => {
    loadSessions();
    const storedId = localStorage.getItem(ACTIVE_SESSION_KEY);
    if (storedId) {
      selectSession(storedId);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const selectSession = (sessionId: string) => {
    setActiveSessionId(sessionId);
    setSendError(null);
    setMobileSidebarOpen(false);
    setMobileView("chat");
    localStorage.setItem(ACTIVE_SESSION_KEY, sessionId);
    api
      .getSession(sessionId)
      .then((detail) => {
        setMessages(detail.messages);
        // Restore the most recent artifact this session produced (if any) — resuming a session
        // should bring back its Artifact Viewer state, not just the chat transcript.
        const lastWithArtifact = [...detail.messages].reverse().find((m) => m.artifact_id);
        setActiveArtifactId(lastWithArtifact?.artifact_id ?? null);
      })
      .catch(() => {
        setMessages([]);
        setActiveArtifactId(null);
      });
  };

  const handleNewChat = async () => {
    setSendError(null);
    try {
      const session = await api.createSession();
      setSessions((prev) => [session, ...prev]);
      setActiveSessionId(session.session_id);
      setMessages([]);
      setActiveArtifactId(null);
      setMobileSidebarOpen(false);
      setMobileView("chat");
      localStorage.setItem(ACTIVE_SESSION_KEY, session.session_id);
    } catch (err) {
      setSendError(err instanceof ApiError ? err.message : "Could not start a new chat.");
    }
  };

  const handleSend = async (content: string) => {
    setSendError(null);

    let sessionId = activeSessionId;
    if (!sessionId) {
      try {
        const session = await api.createSession();
        sessionId = session.session_id;
        setActiveSessionId(sessionId);
        setSessions((prev) => [session, ...prev]);
        localStorage.setItem(ACTIVE_SESSION_KEY, sessionId);
      } catch (err) {
        setSendError(err instanceof ApiError ? err.message : "Could not start a session.");
        return;
      }
    }

    const optimisticUser: MessageOut = {
      id: `temp-${Date.now()}`,
      role: "user",
      content,
      provider_used: null,
      model_name: null,
      created_at: new Date().toISOString(),
      artifact_id: null,
    };
    setMessages((prev) => [...prev, optimisticUser]);
    setSending(true);

    try {
      const response = await api.sendMessage(sessionId, content);
      setMessages((prev) => [
        ...prev,
        {
          id: response.message_id,
          role: "assistant",
          content: response.content,
          provider_used: response.provider_used,
          model_name: response.model_name,
          created_at: new Date().toISOString(),
          artifact_id: response.artifact_id,
        },
      ]);
      if (response.artifact_id) {
        setActiveArtifactId(response.artifact_id);
        setMobileView("artifact");
      }
      loadSessions();
    } catch (err) {
      setSendError(err instanceof ApiError ? err.message : "Something went wrong sending your message.");
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-neutral-50 text-neutral-900">
      <div
        className={`fixed inset-y-0 left-0 z-20 lg:static lg:z-auto ${mobileSidebarOpen ? "block" : "hidden"} lg:block`}
      >
        <Sidebar
          sessions={sessions}
          activeSessionId={activeSessionId}
          onSelectSession={selectSession}
          onNewChat={handleNewChat}
          loading={sessionsLoading}
        />
      </div>
      {mobileSidebarOpen && (
        <div
          className="fixed inset-0 z-10 bg-black/20 lg:hidden"
          onClick={() => setMobileSidebarOpen(false)}
          aria-hidden="true"
        />
      )}

      <div className="flex min-w-0 flex-1">
        <div className={`min-w-0 flex-1 flex-col ${activeArtifactId && mobileView === "artifact" ? "hidden lg:flex" : "flex"}`}>
          <ChatPane
            messages={messages}
            onSend={handleSend}
            sending={sending}
            sendError={sendError}
            health={health}
            healthError={healthError}
            hasSession={activeSessionId !== null}
            onOpenSidebar={() => setMobileSidebarOpen(true)}
          />
        </div>

        {activeArtifactId && (
          <>
            <button
              type="button"
              onClick={() => setMobileView((v) => (v === "chat" ? "artifact" : "chat"))}
              className="fixed bottom-4 right-4 z-10 rounded-full bg-neutral-900 px-4 py-2 text-xs font-medium text-white shadow-lg lg:hidden"
            >
              {mobileView === "chat" ? "View artifact" : "Back to chat"}
            </button>
            <div className={`w-full lg:w-[45%] ${mobileView === "chat" ? "hidden lg:block" : "block"}`}>
              <ArtifactViewer artifactId={activeArtifactId} />
            </div>
          </>
        )}
      </div>
    </div>
  );
}

export default App;
