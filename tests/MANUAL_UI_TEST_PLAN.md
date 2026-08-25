# Manual UI Test Plan

Covers what the automated suite (`tests/*.py`, backend-only) doesn't: actual visual rendering,
responsive behavior, and accessibility — things that need a human or a real browser to judge.
Run this against `http://localhost:5173` with the full stack up (`docker compose up -d`).

Some flows are fast on any provider; essay/artifact generation is slow on `ollama` (llama3.2:3b,
30–90s+ depending on machine — see README's "Local model setup"). Switch `MODEL_PROVIDER` in
`.env` + `docker compose up -d backend` if you want faster iteration while testing UI, then
switch back to `ollama` before a final pass (it's the mandatory-for-demo provider).

## 1. First load / empty state

- [ ] Fresh browser (no `localStorage`), load the app — sidebar, chat pane, and provider badge
      all render without a console error.
- [ ] Provider badge shows the actual configured provider (`anthropic` / `ollama` / `groq`).
- [ ] Empty chat pane shows the 3 suggestion buttons with real, on-topic questions — not
      placeholder text.
- [ ] Clicking a suggestion button sends it immediately (no need to also click send).

## 2. New chat / session list

- [ ] "+ New chat" creates a session and it appears at the top of the sidebar.
- [ ] Sending a message in a brand-new chat (no session yet) auto-creates a session first — no
      error, no extra click needed.
- [ ] The sidebar list re-sorts by most-recently-active session after sending a message.
- [ ] Clicking a different session in the sidebar loads that session's message history.
- [ ] Reload the page (hard refresh) — the previously active session resumes automatically with
      its message history intact (not a blank new chat).

## 3. Grounded Q&A

- [ ] Ask an on-topic question (e.g. "How should I think about building a growth model for a
      marketplace business?"). Response includes a visible **Sources:** section with real
      episode title + guest name — not a placeholder.
- [ ] Ask a question clearly outside the transcript corpus (e.g. about an unrelated technical
      topic). Response says it doesn't have enough information — styled as a normal assistant
      message, not as an error/warning.
- [ ] Ask a follow-up that references "this" / "that" from the previous answer without restating
      the topic (e.g. "can you say more about that?"). It should still retrieve relevant content
      — not fall back to "not enough information" just because the follow-up is short.
- [ ] Provider/model tag appears under each assistant message (e.g. "ollama · llama3.2:3b").

## 4. Essay generation

- [ ] Ask a question, then say "turn this into an essay." Chat shows the full essay text; intent
      routing works from natural phrasing, not just an exact keyword match.
- [ ] Artifact Viewer pane appears automatically on desktop once the essay is ready.
- [ ] Essay reads as narrative prose (short paragraphs, a real hook line) — not a numbered
      listicle or a page full of Markdown tables.
- [ ] Essay ends with one concrete, actionable takeaway paragraph — not a vague platitude.

## 5. Artifact generation (Markdown + HTML)

- [ ] Request a Markdown doc (e.g. "make a one-pager summarizing this"). Chat shows a short
      pointer message ("...see it in the Artifact Viewer"), NOT the full document dumped into
      the chat bubble.
- [ ] Artifact Viewer shows the Markdown rendered with real formatting (headings, bold, lists) —
      not raw `#`/`**` characters.
- [ ] Request an HTML artifact (e.g. "make an HTML one-pager"). Artifact Viewer renders it
      visually (styled page), not as raw HTML source text.
- [ ] **Security check**: open the browser's dev tools on the HTML artifact's iframe and confirm
      the `sandbox` attribute is exactly `allow-scripts` (no `allow-same-origin`). Confirm the
      artifact cannot navigate the top-level page or access `window.parent`.
- [ ] Toggle "Raw" in the Artifact Viewer header — shows the actual source text (Markdown or
      HTML) instead of the rendered view. Toggle back to "Rendered" and it renders again.
- [ ] Artifact type badge (`markdown` / `html`) in the viewer header matches what was requested.

## 6. Model switching

- [ ] With `MODEL_PROVIDER=ollama` and Ollama running, confirm the badge shows `ollama` and
      responses succeed.
- [ ] Stop Ollama (`pkill ollama` or however it was started), send a message — a visible error
      banner appears in the chat (not a silent hang, not a crash), and the composer re-enables
      afterward so the user can try again or switch providers.
- [ ] Restart Ollama, confirm the next message succeeds again without reloading the page.
- [ ] Switch `MODEL_PROVIDER` in `.env`, restart the backend, reload the app — badge updates to
      reflect the new provider.

## 7. Error and loading states

- [ ] While a response is generating, the composer is disabled and shows a spinner instead of
      the send icon; the chat area shows a "thinking" indicator.
- [ ] Stop the backend container mid-session, send a message — a clear "backend unreachable"
      state appears (provider badge and/or error banner), not a silently-stuck spinner forever.
- [ ] Trigger a validation error (if reachable via UI — e.g. an extremely long paste) and confirm
      it's surfaced clearly, not as a raw JSON error dump.

## 8. Responsive behavior

- [ ] Resize to desktop width (≥1024px): sidebar, chat, and artifact viewer (once one exists)
      all visible side by side.
- [ ] Resize to mobile width (~375px): sidebar is hidden behind a hamburger menu in the header;
      opening it shows a dimmed backdrop over the chat and closes when tapping outside it.
- [ ] At mobile width with an artifact present: a floating "View artifact" / "Back to chat"
      button toggles between the two full-width panes — never both squeezed side by side.
- [ ] No horizontal scrolling of the page body at any width, including with a wide Markdown
      table or code block in a message.

## 9. Accessibility

- [ ] Tab through the whole page using only the keyboard: composer → send → sidebar sessions →
      artifact viewer controls, in a sensible order, with a visible focus ring at every stop.
- [ ] Turn on a screen reader (VoiceOver on macOS: Cmd+F5) and send a message — the new assistant
      response is announced without needing to manually navigate to it (the chat log region is
      `aria-live="polite"`).
- [ ] Error banners are distinguishable without relying on color alone (icon + text present).
- [ ] Zoom the browser to 200% — layout doesn't break or clip content.

## 10. Cross-session integrity

- [ ] Open two different sessions (in two tabs or via the sidebar) and confirm messages sent in
      one never appear in the other.
- [ ] Confirm a session's citations (`Sources:`) always match that session's own conversation —
      never another session's transcript topic.
