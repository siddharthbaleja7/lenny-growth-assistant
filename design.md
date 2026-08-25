# design.md — The Lenny Growth Assistant

## 1. UI/UX principles

1. **Trust over polish.** Every grounded claim shows its source. Citations are never hidden behind a hover or a secondary click — they're visible inline or as a persistent footnote list, because the product's core value proposition is trustworthiness, not fluency.
2. **No silent failure.** Every state where the system can't do what was asked (no retrieval hits, model unreachable, artifact fails to render) says so explicitly in the UI rather than showing an empty box or a generic error.
3. **Chat and artifact are peers, not chat-then-export.** The Artifact Viewer sits beside the chat at all times once an artifact exists, mirroring Claude.ai's own pattern — reinforcing that the artifact is a live, referenceable object, not a one-off export.
4. **The model provider is never invisible.** Because switching between cloud and local model is a core requirement (and a real quality/latency trade-off the user should be aware of), the active provider is always visible, not buried in settings.

## 2. Information architecture

```
App
├── Sidebar (collapsible)
│   └── Session list (new chat, resume by session id — minimal, no folders/search for v1)
├── Chat pane
│   ├── Message history (user / assistant turns)
│   ├── Source citations (attached to assistant messages)
│   ├── Composer (text input + submit)
│   └── Provider badge (active model, pinned near composer)
└── Artifact Viewer pane (appears once an artifact exists)
    ├── Header (title, type badge, Raw/Rendered toggle)
    └── Rendered content (sandboxed iframe for HTML, sanitized renderer for Markdown)
```

**Built vs. originally planned:** the viewer shows only the single most recent artifact in a
session, not a tab bar across multiple artifacts, and has no copy-to-clipboard action — both were
in the original plan but cut as unnecessary for the core "generate → view" loop this phase
focused on proving. A session's earlier artifacts still exist in the `artifacts` table (queryable
via `GET /artifacts/{id}`) — only the *viewer's* multi-artifact navigation was cut, not the data.

Two-level hierarchy only: **session → messages/artifacts**. No deeper nesting (no folders, no tags) — consistent with PRD scope (single linear thread per session).

## 3. Key interaction states

- **Empty (new chat):** Centered prompt suggestions ("Ask about activation metrics," "Ask about pricing experiments") drawn from actual corpus topics, so the first-touch experience demonstrates grounding rather than showing a blank textbox.
- **Loading (session/message send):** Composer disables, the send button shows a spinner; a three-dot "thinking" indicator appears in the message list. **Built vs. originally planned:** token-by-token streaming was scoped out early (see PRD.md Flow B) in favor of shipping grounding/citation correctness first — the response arrives as a single synchronous payload once generation completes, and this loading state is the actual mitigation for perceived latency rather than an incremental one. Citations don't have a "shifting mid-stream" concern to avoid, since there's no stream — they arrive already attached to the final response.
- **Error (provider unavailable / timeout / malformed request):** An inline banner within the assistant's message slot — not a toast, not a modal — stating what failed in plain language ("Ollama isn't reachable — start it with `ollama serve`") plus the structured error code in a collapsed detail toggle for anyone debugging.
- **No-results-found (retrieval empty):** Rendered as a normal assistant message, not an error state — "I don't have enough information in Lenny's Podcast transcripts to answer that" — because this is expected, correct behavior, not a failure.
- **Artifact rendering:** A distinct loading skeleton in the Artifact Viewer pane while content generates, then the sandboxed iframe/Markdown view mounts; a visible boundary (bordered card) makes clear where the sandbox begins, reinforcing principle #2 (no silent failure) — if the iframe fails to load, the pane shows a fallback message with a "view raw" option rather than a blank pane.

## 4. Responsive behavior (two-pane layout)

**Built vs. originally planned:** the plan called for three distinct breakpoints (desktop /
tablet-bottom-sheet / mobile) with a draggable resize handle on desktop. The actual
implementation collapsed this to two behaviors and dropped the resize handle as unnecessary
complexity for this phase — verified working (not just coded) via Playwright at both 1440px and
375px viewports, including the sidebar drawer and the artifact-view toggle button.

- **Desktop (≥1024px, Tailwind `lg`):** Sidebar, chat, and Artifact Viewer (once an artifact
  exists) render side-by-side — chat flexes to fill remaining space, Artifact Viewer fixed at
  45% width. No drag-to-resize; the split is fixed.
- **Below 1024px (tablet and mobile share one behavior):** Sidebar is hidden behind a hamburger
  button in the chat header; opening it shows a dimmed backdrop over the chat that closes on
  outside tap. When an artifact exists, a floating "View artifact" / "Back to chat" button
  toggles between two full-width single-pane views — there is no intermediate tablet-specific
  bottom-sheet behavior; the same toggle pattern applies from 1023px down to phone widths.
- In all breakpoints, the provider badge and "new chat" action remain reachable within one tap/click — never buried in a nested menu.

## 5. Accessibility considerations

- Semantic HTML throughout (`<main>`, `<article>` per message, `<button>` for all actions) — no clickable `<div>`s.
- Streaming responses use an `aria-live="polite"` region so screen readers announce new content without interrupting mid-sentence reads.
- Sandboxed HTML artifacts are treated as opaque to assistive tech by default (the iframe boundary already limits this); the Markdown/raw-source toggle gives a screen-reader-friendly text alternative to any visually-rendered HTML artifact.
- Color is never the only signal for state (error banners carry an icon + text label, not just a red border) — supports color-blind users and matches WCAG SC 1.4.1.
- All interactive elements reachable via keyboard (tab order: composer → send → session list → artifact pane), with visible focus rings (not suppressed via `outline: none`).
- Minimum contrast ratio of 4.5:1 for body text, verified against the chosen Tailwind palette before finalizing colors.

## 6. Concrete design decisions and reasoning

1. **Citations shown as a footnote list under the message, not inline superscripts mid-sentence.**
   *Reasoning:* Inline superscripts require the model to place citation markers at exact token positions, which is fragile with local models (Ollama/`llama3.2:3b`) that are weaker at precise formatting instructions. A footnote list computed server-side from the actual retrieved chunks used is robust regardless of which provider generated the prose, and keeps citation accuracy decoupled from generation quality. **This held up under real testing**: `llama3.2:3b` produced zero inline citations on its own despite an explicit prompt instruction — the server-built footnote list still appeared correctly every time, exactly because it never depended on the model's compliance in the first place.

2. **Artifact Viewer only appears once an artifact exists, rather than reserving empty screen space from the start.**
   *Reasoning:* Most conversations (plain Q&A) never produce an artifact; permanently reserving half the screen for an empty pane would waste space and imply artifact generation is required, when it's an on-request feature. This keeps the default chat experience focused and avoids "what's supposed to go here?" confusion for new users.

3. **The "no results found" case is styled as a normal assistant message, not a system error state.**
   *Reasoning:* This is arguably the single highest-trust moment in the product — the assistant admitting the limits of its knowledge instead of hallucinating. Styling it identically to error states (which imply something is broken) would undersell that this is correct, desired behavior. It gets the same visual treatment as any other assistant answer, just with different content.

4. **Provider badge is always visible near the composer, not in a settings panel.**
   *Reasoning:* Because local-model quality vs. cloud is an explicit, named trade-off in this project (PRD risks section) and the demo must show both, hiding the active provider behind a settings click would undermine the evaluator's ability to correlate answer quality/latency with which model produced it in real time.

5. **Resuming a session restores its Artifact Viewer state, not just its chat transcript.**
   *Reasoning:* Principle #3 ("chat and artifact are peers") is meaningless if switching sessions silently drops the artifact half of that pair. This wasn't true until Phase 6 — `GET /sessions/{id}` originally returned no per-message artifact linkage, so the frontend had no way to know a past message had produced an artifact, and reopening an old session with a generated essay would show the chat bubble but an empty Artifact Viewer. Fixed by adding `artifact_id` to each message in the session-detail response and restoring the most recent one client-side; verified across three real cases (switch away and back, hard reload) rather than assumed from the code change alone.
