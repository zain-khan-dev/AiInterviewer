# Phase 1 — Minimal Viable Product (MVP)

Last updated: 2026-03-16

This document defines the minimal, ship-able Phase 1 MVP for the AI Interviewer project.
Keep this file short and prescriptive so we can move fast and avoid scope creep.

## Goal

Ship a working, demoable web app that exercises the core product value: an AI-led system-design interview that accepts candidate input and canvas updates, invokes an LLM to provide guidance, and produces a final scorecard. For Phase 1 we prioritise stability and developer velocity over full multimodal realtime fidelity.

## Out of scope for Phase 1

- Server-side real-time STT (Gladia) integrations — optional, later
- Server-side TTS audio streaming — optional, later
- Authentication / user accounts — Phase 2
- Redis or external token-bucket infrastructure — Phase 2
- Advanced LLM trigger scheduling and complex canvas gating — incremental

## Minimum feature set (MUST have)

Backend

- `POST /session` — create guest session (already present)
- WebSocket endpoint `/ws/{session_id}` — accept messages and send AI responses
  - Accepted client messages (MVP): `user_text`, `canvas_update`, `session_start`, `session_end`
  - Server messages (MVP): `ai_text`, `transcript` (echo/backfill), `canvas_feedback`, `state_change`, `scorecard`
- Session persistence in SQLite (sessions table, scorecards, events)
- Orchestrator: simple turn-taking — trigger LLM on final `user_text` only
- Quota enforcement per session (insight quota, reserved summary call, grace clarifications)
- Basic rate-limiting for session creation (IP-based in-process guard)

Frontend (MVP behavior)

- Landing page to create a guest session (existing)
- Interview page that:
  - Connects to `/ws/{session_id}`
  - Lets the candidate type messages (text input) and send them as `user_text`
  - Allows drawing on Excalidraw and sending `canvas_update` events (debounced)
  - Displays AI text responses and uses browser SpeechSynthesis (optional) to speak them locally
  - Displays the final scorecard page after session end

LLM and external services

- Gemini LLM client: optional real API, but **provide a deterministic mock** when API key is not present. The mock should return concise interviewer prompts using `prompts/interviewer_base.txt` as template.
- TTS: Disabled server-side for MVP. Send `ai_text` only; frontend may use browser TTS.

## Minimal developer-mode flow (no external keys)

1. Start backend in dev mode (uses SQLite in `backend/data/`).
2. Start frontend dev server.
3. On landing page create a session and open the interview page.
4. Type a message in the interview UI → frontend sends `user_text` over WS → backend orchestrator invokes mock Gemini → backend sends `ai_text` → frontend displays and optionally uses SpeechSynthesis.
5. On session end, backend uses the scorecard prompt and mock Gemini to generate and persist a scorecard.

## Acceptance checklist (developer)

- [ ] `POST /session` returns a `session_id` and `guest_id` and persists a `sessions` row
- [ ] WS connection accepts `user_text` and triggers LLM response only on final messages
- [ ] Orchestrator uses `session_store.make_quota_consumer` to gate LLM calls
- [ ] All inputs (user_text, canvas_update) are recorded as session events in the DB (append_event) for audit
- [ ] Scorecard is generated and stored on `session_end`
- [ ] Frontend shows AI responses and can render a saved scorecard
- [ ] Dev mode works without external keys (mock Gemini available)

## Quick decisions (agreed simplifications)

- No server-side STT/TTS in Phase 1 — use typed text + browser TTS
- Keep orchestrator trigger simple: call LLM only on final `user_text` and respect session quota
- Use in-process, ephemeral IP throttling to prevent abusive session creation during dev/demo

## Next steps after MVP

1. Add server-side STT integration (Gladia) and audio chunk handling
2. Add server-side TTS audio generation + streaming
3. Replace in-process rate-limits with Redis token-bucket
4. Add authentication and user dashboards

---
Document owner: backend team
