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
└── Artifact Viewer pane (collapsible, appears once an artifact exists)
    ├── Tab bar (if multiple artifacts exist in session)
    ├── Rendered content (sandboxed iframe for HTML, sanitized renderer for Markdown)
    └── Raw/rendered toggle + copy action
```

Two-level hierarchy only: **session → messages/artifacts**. No deeper nesting (no folders, no tags) — consistent with PRD scope (single linear thread per session).

## 3. Key interaction states

- **Empty (new chat):** Centered prompt suggestions ("Ask about activation metrics," "Ask about pricing experiments") drawn from actual corpus topics, so the first-touch experience demonstrates grounding rather than showing a blank textbox.
- **Loading (session/message send):** Composer disables, a lightweight inline spinner replaces the send icon; no full-page loading state — the existing history stays visible and interactive (scrollable) while waiting.
- **Streaming (assistant response):** Tokens append incrementally to a message bubble with a blinking cursor indicator; citations are appended only once the full response completes (since source attribution is computed after retrieval, not token-by-token) to avoid citation numbers shifting mid-stream.
- **Error (provider unavailable / timeout / malformed request):** An inline banner within the assistant's message slot — not a toast, not a modal — stating what failed in plain language ("Ollama isn't reachable — start it with `ollama serve`") plus the structured error code in a collapsed detail toggle for anyone debugging.
- **No-results-found (retrieval empty):** Rendered as a normal assistant message, not an error state — "I don't have enough information in Lenny's Podcast transcripts to answer that" — because this is expected, correct behavior, not a failure.
- **Artifact rendering:** A distinct loading skeleton in the Artifact Viewer pane while content generates, then the sandboxed iframe/Markdown view mounts; a visible boundary (bordered card) makes clear where the sandbox begins, reinforcing principle #2 (no silent failure) — if the iframe fails to load, the pane shows a fallback message with a "view raw" option rather than a blank pane.

## 4. Responsive behavior (two-pane layout)

- **Desktop (≥1024px):** Chat and Artifact Viewer render side-by-side, resizable via a drag handle, defaulting to 55/45 split. Artifact pane is hidden until the first artifact exists, then persists.
- **Tablet (768–1023px):** Panes stack with the Artifact Viewer becoming a bottom sheet that can be expanded to full-height or collapsed to a tab strip — avoids squeezing both panes to unusable widths.
- **Mobile (<768px):** Single-pane view with a toggle (chat ⇄ artifact) in the header; opening an artifact temporarily replaces the chat view rather than splitting the already-narrow screen, with a clear back affordance to return to chat.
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
   *Reasoning:* Inline superscripts require the model to place citation markers at exact token positions, which is fragile with local models (Ollama/llama3.1:8b) that are weaker at precise formatting instructions. A footnote list computed server-side from the actual retrieved chunks used is robust regardless of which provider generated the prose, and keeps citation accuracy decoupled from generation quality.

2. **Artifact Viewer only appears once an artifact exists, rather than reserving empty screen space from the start.**
   *Reasoning:* Most conversations (plain Q&A) never produce an artifact; permanently reserving half the screen for an empty pane would waste space and imply artifact generation is required, when it's an on-request feature. This keeps the default chat experience focused and avoids "what's supposed to go here?" confusion for new users.

3. **The "no results found" case is styled as a normal assistant message, not a system error state.**
   *Reasoning:* This is arguably the single highest-trust moment in the product — the assistant admitting the limits of its knowledge instead of hallucinating. Styling it identically to error states (which imply something is broken) would undersell that this is correct, desired behavior. It gets the same visual treatment as any other assistant answer, just with different content.

4. **Provider badge is always visible near the composer, not in a settings panel.**
   *Reasoning:* Because local-model quality vs. cloud is an explicit, named trade-off in this project (PRD risks section) and the demo must show both, hiding the active provider behind a settings click would undermine the evaluator's ability to correlate answer quality/latency with which model produced it in real time.
