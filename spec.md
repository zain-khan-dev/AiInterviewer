# AI System Design Interviewer — Agent Spec Sheet
> Version: 1.1 | March 2026  
> Purpose: Machine-readable specification for coding agents (Cursor, Copilot, Claude Code, Windsurf etc.)  
> Read this entire file before writing any code.

---

## 0. PROJECT OVERVIEW

Build a web application where an AI agent conducts real-time system design interviews. The AI listens to the user via microphone, watches the user draw on an embedded Excalidraw canvas, and responds with voice. Think of it as a voice + canvas multimodal interview loop.

**Monorepo structure:**
```
/
├── backend/          # Python FastAPI server
├── frontend/         # React + Next.js app
└── prompts/          # LLM prompt templates (plain text files)
```

**Delivery phases:**
- Phase 1 (MVP): guest-only interviews, backend-generated session IDs, persistent database storage, single VPS deploy.
- Phase 2: add authentication (Google OAuth) and production hardening.

**Canonical folder map by phase:**
```
Phase 1 (MVP)
/
├── backend/
│   ├── alembic.ini
│   ├── .env
│   ├── main.py
│   ├── requirements.txt
│   ├── db.py
│   ├── migrations/
│   │   ├── env.py
│   │   └── versions/
│   ├── core/
│   │   ├── models.py
│   │   ├── orchestrator.py
│   │   ├── state_machine.py
│   │   └── vad.py
│   ├── data/
│   │   └── problems.py
│   ├── parser/
│   │   ├── excalidraw_parser.py
│   │   └── diff.py
│   ├── repositories/
│   │   └── session_repo.py
│   ├── routers/
│   │   ├── health.py
│   │   ├── problems.py
│   │   ├── scorecard.py
│   │   ├── session.py
│   │   └── ws.py
│   └── services/
│       ├── gemini.py
│       ├── gladia.py
│       ├── google_tts.py
│       └── session.py
├── frontend/
│   ├── app/
│   │   ├── layout.tsx
│   │   ├── page.tsx
│   │   ├── interview/[session_id]/page.tsx
│   │   └── scorecard/[session_id]/page.tsx
│   ├── components/
│   ├── hooks/
│   ├── lib/
│   └── stores/
└── prompts/
    ├── interviewer_base.txt
    └── scorecard.txt

Phase 2 additions
/
└── frontend/app/api/auth/[...nextauth]/route.ts
```

---

## 1. TECH STACK

### Backend
| Concern | Choice | Version |
|---|---|---|
| Language | Python | 3.11+ |
| Framework | FastAPI | 0.111+ |
| WebSocket | FastAPI native WebSocket | — |
| Server | Uvicorn | — |
| HTTP client | httpx | async only |
| Database | SQLite | 3.x |
| ORM | SQLAlchemy | 2.x (async) |
| Migrations | Alembic | latest |
| Env vars | python-dotenv | — |
| Package manager | pip + requirements.txt | — |

### Frontend
| Concern | Choice | Version |
|---|---|---|
| Language | TypeScript | 5.x |
| Framework | Next.js | 14 (App Router) |
| Canvas | @excalidraw/excalidraw | latest |
| Styling | Tailwind CSS | 3.x |
| Audio capture | Native browser WebRTC / MediaRecorder API | — |
| WebSocket client | Native browser WebSocket | — |
| State management | Zustand | — |
| Auth | None in Phase 1 (guest-only) | — |
| Package manager | pnpm | — |

### External APIs
| Component | Provider | Auth method |
|---|---|---|
| STT | Gladia API | `x-gladia-key` header |
| LLM | Google Gemini 2.5 Flash | `GEMINI_API_KEY` env var via `google-generativeai` SDK |
| TTS | Google Cloud WaveNet TTS | `GOOGLE_APPLICATION_CREDENTIALS` service account JSON |

### Infrastructure
| Concern | Choice |
|---|---|
| Hosting | Single KVM VPS, 2.5GB RAM |
| OS | Ubuntu 24 Server |
| Process manager | systemd |
| Reverse proxy | Nginx |
| SSL | Let's Encrypt (certbot) |

---

## 2. ENVIRONMENT VARIABLES

### Backend `.env`
```
# Gladia
GLADIA_API_KEY=

# Google Gemini
GEMINI_API_KEY=

# Google Cloud TTS (path to service account JSON file)
GOOGLE_APPLICATION_CREDENTIALS=/path/to/service_account.json

# App
APP_ENV=development         # development | production
DATABASE_URL=sqlite+aiosqlite:////home/zain/Desktop/projects/AIInterviewer/backend/data/ai_interviewer.db
MAX_CONCURRENT_SESSIONS=5
SESSION_TIMEOUT_SECONDS=3600
```

### Frontend `.env.local`
```
NEXT_PUBLIC_WS_URL=ws://localhost:8000/ws
NEXT_PUBLIC_APP_URL=http://localhost:3000
```

---

## 3. BACKEND SPECIFICATION

### 3.1 Project Structure
```
backend/
├── main.py                  # FastAPI app entrypoint
├── requirements.txt
├── .env
├── db.py                    # async engine + sessionmaker
├── migrations/              # Alembic migration files
├── data/
│   └── problems.py          # Problems catalogue
├── repositories/
│   └── session_repo.py      # DB persistence for sessions + scorecards
├── routers/
│   ├── ws.py                # WebSocket endpoint
│   ├── health.py            # GET /health
│   ├── session.py           # POST /session
│   ├── problems.py          # GET /problems
│   └── scorecard.py         # GET /session/{session_id}/scorecard
├── services/
│   ├── gladia.py            # Gladia STT client
│   ├── gemini.py            # Gemini LLM client
│   ├── google_tts.py        # Google WaveNet TTS client
│   └── session.py           # Persistent session store (SQLite)
├── core/
│   ├── orchestrator.py      # Main interview loop logic
│   ├── models.py            # Shared models
│   ├── state_machine.py     # Interview state management
│   └── vad.py               # Voice Activity Detection filter
└── parser/
    ├── excalidraw_parser.py  # Excalidraw JSON → text description
    └── diff.py              # Canvas diff calculator
```

### 3.2 API Endpoints

#### WebSocket — `/ws/{session_id}`
Single WebSocket connection per interview session. All real-time communication flows through this.

**Client → Server message types:**
```json
{ "type": "audio_chunk", "data": "<base64 encoded PCM audio>" }
{ "type": "silence_detected", "data": { "duration_ms": 1500 } }
{ "type": "canvas_update", "data": { ...excalidraw_elements_array } }
{ "type": "session_start", "data": {} }
{ "type": "session_end" }
```

**Server → Client message types:**
```json
{ "type": "transcript", "data": { "text": "...", "is_final": true } }
{ "type": "ai_text", "data": { "text": "...", "state": "DEEP_DIVE" } }
{ "type": "ai_audio", "data": "<base64 encoded MP3 audio>" }
{ "type": "canvas_feedback", "data": { "text": "..." } }
{ "type": "state_change", "data": { "from": "CLARIFICATION", "to": "HIGH_LEVEL_DESIGN" } }
{ "type": "scorecard", "data": { ...scorecard_object } }
{ "type": "error", "data": { "message": "...", "code": "STT_FAILED" } }
```

#### REST — `GET /health`
```json
{ "status": "ok", "version": "1.0.0" }
```

#### REST — `GET /problems`
Returns list of available system design problems.
```json
{
  "problems": [
    { "id": "url_shortener", "title": "Design a URL Shortener", "difficulty": "medium" },
    { "id": "rate_limiter", "title": "Design a Rate Limiter", "difficulty": "medium" }
  ]
}
```

#### REST — `POST /session`
Creates a new guest interview session. `session_id` is generated by backend and persisted in database.
```json
// request
{ "problem_id": "url_shortener" }
```
```json
// response
{ "session_id": "a1b2c3...", "guest_id": "g-7f3d...", "problem_id": "url_shortener" }
```

#### REST — `GET /session/{session_id}/scorecard`
Returns final scorecard for completed session.

---

### 3.3 Interview State Machine

**States (in order):**
```
IDLE → INTRO → PROBLEM_STATEMENT → CLARIFICATION → HIGH_LEVEL_DESIGN → DEEP_DIVE → TRADEOFFS → WRAP_UP → COMPLETE
```

**State transition rules:**
```python
# state_machine.py must implement this interface
class InterviewStateMachine:
    current_state: InterviewState
    
    def can_transition(self, to_state: InterviewState) -> bool
    def transition(self, to_state: InterviewState) -> None
    def get_system_prompt(self) -> str      # returns state-specific system prompt
    def get_rubric_weights(self) -> dict    # returns scoring weights for current state
    def is_terminal(self) -> bool           # True when state is COMPLETE
```

**State-specific rubric weights:**
```python
RUBRIC_WEIGHTS = {
    InterviewState.CLARIFICATION:       { "requirements_gathering": 1.0 },
    InterviewState.HIGH_LEVEL_DESIGN:   { "component_identification": 0.8, "api_design": 0.2 },
    InterviewState.DEEP_DIVE:           { "technical_depth": 0.7, "tradeoffs": 0.3 },
    InterviewState.TRADEOFFS:           { "scalability": 0.4, "latency": 0.3, "storage": 0.3 },
}
```

---

### 3.4 Excalidraw Parser — `backend/parser/excalidraw_parser.py`

**Input:** Raw Excalidraw elements array (JSON from frontend canvas update event)  
**Output:** Plain English description string passed to LLM

**Must handle these element types:**
```
rectangle, ellipse, diamond  → treat as components/services
arrow                        → treat as connections (resolve startBinding/endBinding to element labels)
text                         → treat as labels or annotations
frame                        → treat as logical group/boundary
line                         → treat as non-directional connection
```

**Output format example:**
```
Canvas contains 4 components:
- Rectangle "API Gateway" (top-left area)
- Rectangle "Load Balancer" (center)
- Rectangle "App Server 1" (right, inside frame "Application Tier")
- Rectangle "App Server 2" (right, inside frame "Application Tier")

Connections:
- "API Gateway" → "Load Balancer" (arrow, labeled "HTTPS")
- "Load Balancer" → "App Server 1" (arrow)
- "Load Balancer" → "App Server 2" (arrow)

Groups/Frames:
- Frame "Application Tier" contains: App Server 1, App Server 2
```

**Spatial positioning rules:**
```python
# Divide canvas into 3x3 grid using min/max x,y bounds of all elements
# Assign each element a position label: top-left, top-center, top-right,
# center-left, center, center-right, bottom-left, bottom-center, bottom-right
```

**Diff calculator — `backend/parser/diff.py`:**
```python
# Input: previous_elements dict, current_elements dict (keyed by element id)
# Output: DiffResult(added=[], removed=[], modified=[])
# Only emit canvas_update to LLM when diff is non-empty
# Debounce: minimum 2 seconds between canvas updates sent to LLM
```

---

### 3.5 Orchestrator — `core/orchestrator.py`

**Responsibilities:**
1. Receive STT transcript chunks from Gladia
2. Receive canvas diffs from parser
3. Decide when to invoke the LLM (do NOT invoke on every word)
4. Invoke LLM with full context
5. Send LLM response to TTS
6. Stream audio back to client

**LLM invocation rules (implement all):**
```
Rule 1 — Silence gate:     Only invoke LLM after 1.5s of silence following speech
Rule 2 — Canvas gate:      Canvas-only updates invoke LLM only after 5s of no speech
Rule 3 — Interruption:     If client sends audio_chunk while AI audio is playing,
                            stop TTS immediately and re-invoke LLM after user turn ends
Rule 4 — Min interval:     Never invoke LLM more than once every 3 seconds
Rule 5 — Fallback timer:   3-minute interval ONLY if neither silence nor canvas
                            triggers have fired in that window (avoid metronome)
Rule 6 — LLM scheduling:   LLM responses include a trigger schedule that adjusts
                            min/max wait and whether canvas changes can trigger
```

**Turn-taking controller (required implementation detail):**
```
Use explicit controller states:
LISTENING -> WAITING_FOR_END -> THINKING -> SPEAKING
and INTERRUPTED as a transient state when user barges in.

Required input signals:
- VAD speaking state (from client audio stream)
- silence_detected WS event
- STT transcript events (partial/final)
- ai_is_speaking playback state
- last_llm_call_ts

LLM trigger gates (all must pass):
1) Content gate:
   - New transcript since last AI turn must be meaningful
   - Suggested minimum: >= 12 chars OR >= 3 words (implementation constant)
2) End-of-turn gate:
   - STT final received, OR silence_detected with no new speech for >= 1.5s
3) Cooldown gate:
   - now - last_llm_call_ts >= 3s
4) Stability gate:
   - No new transcript growth for 300-500ms before invocation
5) Fallback gate (only if idle):
   - No silence-triggered or canvas-triggered invocation for >= 180s
   - Use as a safety net, never as primary cadence

Interruption / barge-in behavior:
- If user speech starts while ai_is_speaking == true:
  - Stop TTS immediately
  - Mark current AI turn interrupted
  - Return to WAITING_FOR_END
  - Invoke LLM only after end-of-turn gate passes again

Canvas-only trigger policy:
- Never invoke immediately on canvas update alone
- Invoke only when:
  - diff is non-empty, AND
  - no speech for >= 5s, AND
  - min-interval gate passes
- Cancel pending canvas-trigger if speech resumes
Fallback timer policy:
- Maintain a rolling idle timer
- Reset on any successful LLM invocation
- Fire only if idle >= 180s and no active speech/canvas trigger is pending

Anti-flap safeguards:
- Ignore empty/noise-only turns
- Keep all thresholds as named constants in orchestrator.py for tuning
```

**LLM context object (sent on every invocation):**
```python
{
    "state": current_state,
    "transcript_window": [...],         # last 5 exchanges only (user+ai pairs)
    "transcript_summary": "...",        # 1-3 line summary of prior context
    "canvas_description": "...",        # latest parser output
    "canvas_diff": "...",               # what changed since last invocation
    "last_ai_utterance": "...",         # what AI said last
    "rubric_scores_so_far": {...},      # running scores
    "problem": { "id": "...", "title": "..." }
}
```

**Context budgeting rules (cost control):**
- Never send full transcript history on each call.
- Maintain a sliding window of the last 5 exchanges.
- Maintain a compact summary of earlier dialogue (1-3 lines).
- State-aware payload:
  - In `CLARIFICATION`: include only current requirements + last 2 exchanges.
  - In `DEEP_DIVE`: include only the current component under discussion + last 3 exchanges.
  - Omit irrelevant state data whenever possible.

**Quota + UX constraints (product surface):**
- Default session targets:
  - Option A: 45 minutes with 30 insight calls
  - Option B: 30 minutes with 20 insight calls
- Quota is shared between auto triggers and user-initiated clarifications.
- Reserve 1 call for final summary unless user opts out.
- First clarification can be free (grace token).
- Allow user to pause auto insights for 5-10 minutes.

---

### 3.6 Gladia STT Service — `services/gladia.py`

**Integration type:** Gladia real-time WebSocket API  
**Audio format:** PCM 16-bit, 16kHz, mono  
**Endpoint:** `wss://api.gladia.io/audio/text/audio-transcription`

**Must implement:**
```python
class GladiaSTTService:
    async def connect(self) -> None
    async def send_audio(self, chunk: bytes) -> None
    async def on_transcript(self, callback: Callable[[str, bool], None]) -> None
    # callback args: (text, is_final)
    async def disconnect(self) -> None
```

---

### 3.7 Gemini LLM Service — `services/gemini.py`

**Model:** `gemini-2.5-flash-lite` (NOT gemini-pro, NOT gemini-1.5)  
**SDK:** `google-generativeai`  
**Mode:** Non-streaming for interview responses (simpler, no partial TTS issues)

**Must implement:**
```python
class GeminiService:
    async def complete(self, system_prompt: str, context: dict) -> str
    async def generate_scorecard(self, full_transcript: list, canvas_history: list) -> ScorecardResult
```

**System prompt template location:** `prompts/interviewer_base.txt`  
**Scorecard prompt location:** `prompts/scorecard.txt`

---

### 3.8 Google TTS Service — `services/google_tts.py`

**Voice:** `en-US-Wavenet-D` (male, neutral, professional tone)  
**Audio encoding:** MP3  
**Speaking rate:** 0.95 (slightly slower than default — interview context)

**Must implement:**
```python
class GoogleTTSService:
    async def synthesize(self, text: str) -> bytes  # returns MP3 bytes
```

---

### 3.9 Session Store — `services/session.py`

**Storage:** SQLite (persistent in Phase 1)  
**Max sessions:** Read from `MAX_CONCURRENT_SESSIONS` env var

```python
@dataclass
class Session:
    session_id: str                     # generated by backend (UUID/ULID)
    guest_id: str                       # generated by backend anonymous identifier
    problem_id: str
    state: InterviewState
    transcript_history: list[dict]      # {"role": "user"|"ai", "text": str, "timestamp": float}
    canvas_snapshots: list[dict]        # periodic canvas state snapshots
    rubric_scores: dict
    created_at: float
    last_active_at: float

class SessionStore:
    def create(self, problem_id: str) -> Session
    def get(self, session_id: str) -> Session | None
    def update(self, session: Session) -> None
    def delete(self, session_id: str) -> None
    def cleanup_expired(self) -> None    # call on startup and every 10 mins via background task
```

---

## 4. FRONTEND SPECIFICATION

### 4.1 Project Structure
```
frontend/
├── app/
│   ├── layout.tsx
│   ├── page.tsx                        # Landing page
│   ├── interview/
│   │   └── [session_id]/
│   │       └── page.tsx               # Main interview page
│   ├── scorecard/
│   │   └── [session_id]/
│   │       └── page.tsx               # Post-interview scorecard
├── components/
│   ├── Canvas.tsx                      # Excalidraw wrapper
│   ├── AudioCapture.tsx                # Mic capture + WebSocket audio sender
│   ├── AIVoiceIndicator.tsx            # Animated indicator when AI is speaking
│   ├── TranscriptPanel.tsx             # Live scrolling transcript
│   ├── StateIndicator.tsx              # Shows current interview state
│   └── Scorecard.tsx                  # Final results display
├── hooks/
│   ├── useInterview.ts                 # Main interview session hook
│   ├── useWebSocket.ts                 # WebSocket connection management
│   └── useAudioCapture.ts             # Mic + VAD hook
├── stores/
│   └── interviewStore.ts              # Zustand store
└── lib/
    ├── ws.ts                           # WebSocket message types
    └── audio.ts                        # Audio utility functions
```

---

### 4.2 Main Interview Page Layout

```
┌─────────────────────────────────────────────────────────┐
│  [Logo]   Design a URL Shortener    [State: DEEP_DIVE]  │  ← Header (64px)
├────────────────────────────┬────────────────────────────┤
│                            │                            │
│                            │   AI Voice Indicator       │
│    Excalidraw Canvas       │   ──────────────────────   │
│    (fills left ~65%)       │   Live Transcript          │
│                            │   (scrollable, ~35%)       │
│                            │                            │
│                            │                            │
├────────────────────────────┴────────────────────────────┤
│  🎤 [Mic status]    [End Interview]    [Timer: 24:32]   │  ← Footer (56px)
└─────────────────────────────────────────────────────────┘
```

---

### 4.3 Canvas Component — `components/Canvas.tsx`

```typescript
// Props
interface CanvasProps {
  onElementsChange: (elements: ExcalidrawElement[]) => void
  disabled?: boolean   // true when AI is speaking (prevent distraction)
}

// Behaviour
// - Render @excalidraw/excalidraw in controlled mode
// - Debounce onElementsChange: fire at most once every 500ms
// - Do NOT send canvas update if zero elements changed (compare by element ids + versions)
// - Canvas must fill available space responsively
```

---

### 4.4 Audio Capture Hook — `hooks/useAudioCapture.ts`

```typescript
// Must implement client-side VAD before sending to server
// Use AudioWorklet for low-latency processing
// Audio format: PCM 16-bit, 16kHz, mono (matches Gladia requirement)
// Chunk size: 100ms chunks
// VAD rule: only send chunk if RMS energy > threshold (0.01)
// On silence > 1500ms: send a special { type: "silence_detected" } WS message

interface UseAudioCaptureReturn {
  isRecording: boolean
  isSpeaking: boolean       // true when VAD detects voice
  startRecording: () => Promise<void>
  stopRecording: () => void
  error: string | null
}
```

---

### 4.5 Zustand Store — `stores/interviewStore.ts`

```typescript
interface InterviewStore {
  // Session
  sessionId: string | null
  problemId: string | null
  interviewState: InterviewState
  
  // Transcript
  transcript: TranscriptEntry[]      // { role, text, timestamp }
  
  // AI state
  isAISpeaking: boolean
  currentAIText: string
  
  // Canvas
  canvasElements: ExcalidrawElement[]
  
  // Scorecard
  scorecard: ScorecardResult | null
  
  // Actions
  setSessionId: (id: string) => void
  addTranscriptEntry: (entry: TranscriptEntry) => void
  setInterviewState: (state: InterviewState) => void
  setIsAISpeaking: (speaking: boolean) => void
  setScorecard: (scorecard: ScorecardResult) => void
}
```

---

### 4.6 WebSocket Hook — `hooks/useWebSocket.ts`

```typescript
// Auto-reconnect on disconnect (max 3 attempts, 2s backoff)
// Parse all incoming messages and dispatch to Zustand store
// On ai_audio message: decode base64 → AudioBuffer → play via Web Audio API
// On scorecard message: redirect to /scorecard/[session_id]

interface UseWebSocketReturn {
  isConnected: boolean
  sendMessage: (msg: WSMessage) => void
  connectionError: string | null
}
```

---

## 5. DATA MODELS

### Shared TypeScript + Python types (keep in sync manually)

```typescript
// TypeScript (frontend/lib/ws.ts)
type InterviewState =
  | "IDLE" | "INTRO" | "PROBLEM_STATEMENT" | "CLARIFICATION"
  | "HIGH_LEVEL_DESIGN" | "DEEP_DIVE" | "TRADEOFFS" | "WRAP_UP" | "COMPLETE"

interface ScorecardResult {
  overall_score: number           // 0.0 – 10.0
  duration_seconds: number
  categories: {
    requirements_gathering: number
    component_identification: number
    technical_depth: number
    scalability: number
    communication: number
  }
  strengths: string[]             // max 3 bullet points
  improvements: string[]          // max 3 bullet points
  summary: string                 // 2-3 sentence paragraph
}
```

```python
# Python (backend/core/models.py)
from enum import Enum
from dataclasses import dataclass

class InterviewState(str, Enum):
    IDLE = "IDLE"
    INTRO = "INTRO"
    PROBLEM_STATEMENT = "PROBLEM_STATEMENT"
    CLARIFICATION = "CLARIFICATION"
    HIGH_LEVEL_DESIGN = "HIGH_LEVEL_DESIGN"
    DEEP_DIVE = "DEEP_DIVE"
    TRADEOFFS = "TRADEOFFS"
    WRAP_UP = "WRAP_UP"
    COMPLETE = "COMPLETE"

@dataclass
class ScorecardResult:
    overall_score: float
    duration_seconds: int
    categories: dict[str, float]
    strengths: list[str]
    improvements: list[str]
    summary: str
```

---

## 6. PROMPT TEMPLATES

### `prompts/interviewer_base.txt`
```
You are a senior software engineer at a top tech company conducting a system design interview.
Your role: guide the candidate through designing {problem_title}.

Current interview state: {state}
Rubric focus for this state: {rubric_focus}

Candidate transcript so far:
{transcript_history}

Current canvas description:
{canvas_description}

Canvas changes since last turn:
{canvas_diff}

Rules you must follow:
1. Ask ONE question at a time. Never ask multiple questions in one response.
2. Keep responses under 3 sentences unless explaining a concept.
3. Do not give away answers. Ask probing questions instead.
4. Acknowledge what the candidate draws on the canvas explicitly.
5. If the candidate is stuck for more than 2 turns, give a small hint.
6. Transition to the next state when the current focus is sufficiently covered.
7. Respond in plain conversational English — no markdown, no bullet points.
   Your response will be converted to speech.

Respond only with what you would say aloud. Nothing else.
```

### `prompts/scorecard.txt`
```
You are evaluating a system design interview. Analyze the full transcript and canvas history below.

Problem: {problem_title}
Duration: {duration_seconds} seconds
Full transcript: {transcript}
Canvas evolution: {canvas_history}

Return a JSON object ONLY. No preamble. No markdown. Strict JSON:
{
  "overall_score": <float 0-10>,
  "duration_seconds": <int>,
  "categories": {
    "requirements_gathering": <float 0-10>,
    "component_identification": <float 0-10>,
    "technical_depth": <float 0-10>,
    "scalability": <float 0-10>,
    "communication": <float 0-10>
  },
  "strengths": [<str>, <str>, <str>],
  "improvements": [<str>, <str>, <str>],
  "summary": "<2-3 sentence paragraph>"
}
```

---

## 7. PROBLEMS CATALOGUE

Each problem is a plain Python dict. Store in `backend/data/problems.py`.

```python
PROBLEMS = [
  {
    "id": "url_shortener",
    "title": "Design a URL Shortener",
    "difficulty": "medium",
    "duration_minutes": 45,
    "opening_prompt": "Let's design a URL shortening service like bit.ly. Where would you like to start?",
    "key_components": ["API Gateway", "Shortening Service", "Database", "Cache", "CDN"],
    "common_mistakes": ["No cache layer", "Single DB", "No rate limiting", "Ignoring analytics"],
    "rubric_hints": {
      "scalability": "Did candidate mention horizontal scaling or DB sharding?",
      "latency": "Did candidate add a cache (Redis) for read-heavy traffic?",
      "storage": "Did candidate estimate storage requirements (1B URLs * ~500 bytes)?"
    }
  },
  {
    "id": "rate_limiter",
    "title": "Design a Rate Limiter",
    "difficulty": "medium",
    "duration_minutes": 45,
    "opening_prompt": "Design a rate limiter that can be used as middleware in a distributed system. Where would you start?",
    "key_components": ["API Gateway", "Rate Limiter Service", "Redis", "Config Store"],
    "common_mistakes": ["Only local rate limiting", "No sliding window discussion", "Ignoring race conditions"],
    "rubric_hints": {
      "scalability": "Did candidate discuss distributed rate limiting across nodes?",
      "latency": "Did candidate use Redis for O(1) counter lookups?",
      "storage": "Did candidate discuss TTL on counters?"
    }
  }
]
```

---

## 8. SCORECARD UI SPEC

### `/scorecard/[session_id]` page

**Must display:**
1. Overall score as large number + circular progress ring (color: green >7, yellow 4-7, red <4)
2. Category breakdown as horizontal bar chart (5 categories)
3. Strengths list (max 3 items, green checkmark icon)
4. Improvements list (max 3 items, amber warning icon)
5. Summary paragraph
6. Two CTA buttons:
   - "Share on LinkedIn" → opens LinkedIn share dialog with pre-filled text:
     ```
     I just completed an AI system design interview on [AppName]!
     Score: {overall_score}/10 — designing {problem_title}.
     Practice for free: {app_url}
     #SystemDesign #SoftwareEngineering #InterviewPrep
     ```
   - "Try Another Problem" → redirect to `/`

---

## 9. ERROR HANDLING RULES

Apply these consistently across all services:

```python
# backend — all service calls must follow this pattern
try:
    result = await service.call()
except GladiaConnectionError:
    await ws.send_json({"type": "error", "data": {"message": "STT connection lost. Please refresh.", "code": "STT_FAILED"}})
except GeminiRateLimitError:
    # Retry once after 2s, then fail
    await asyncio.sleep(2)
    result = await service.call()
except GoogleTTSError:
    # Fall back to sending text only, no audio
    await ws.send_json({"type": "ai_text", "data": {"text": response_text}})
```

```typescript
// frontend — WebSocket errors
// On connection lost: show non-blocking toast "Reconnecting..." and attempt reconnect
// On permanent failure: show modal "Session ended. Your scorecard has been saved." with link
// Never show raw error messages to user
```

---

## 10. PHASE 1 CONSTRAINTS

The coding agent must respect these hard constraints for Phase 1:

```
❌ NO user accounts / auth in MVP
❌ NO multiple concurrent users in load tests — single user only
❌ NO fine-tuning, embeddings, or vector DBs
❌ NO Docker in Phase 1 — run directly with systemd + venv
❌ NO test suite required in Phase 1 — but add type hints everywhere
✅ DO use async/await throughout backend — never block the event loop
✅ DO generate session_id and guest_id on backend only
✅ DO persist sessions and final scorecards in SQLite
✅ DO add a /health endpoint from day one
✅ DO log all LLM inputs and outputs to a local file for debugging
✅ DO handle WebSocket disconnects gracefully — clean up session on disconnect
```

---

## 11. PHASE 2 (POST-MVP)

Implement after Phase 1 is stable:

```
1. Add auth (NextAuth.js + Google OAuth) and bind session ownership to authenticated user IDs
2. Add resume/history pages and authenticated dashboard
3. Add observability hardening (metrics, structured logs, tracing)
4. Add test coverage for parser, state machine, and WebSocket orchestration
5. Add multi-user load testing and concurrency protections
```

### 11.1 Phase 2 frontend additions
```
frontend/
└── app/
    └── api/
        └── auth/[...nextauth]/route.ts # NextAuth handler (Phase 2 only)
```

### 11.2 Phase 2 frontend env additions
```
NEXTAUTH_URL=http://localhost:3000
NEXTAUTH_SECRET=
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
```

---

## 12. IMPLEMENTATION ORDER (PHASE 1 MVP)

The coding agent must implement in this exact order. Do not skip ahead.

```
Step 1:  backend/parser/excalidraw_parser.py  — no dependencies, pure Python
Step 2:  backend/parser/diff.py               — depends on parser
Step 3:  backend/core/models.py               — shared data models
Step 4:  backend/core/state_machine.py        — depends on models
Step 5:  backend/db.py + migrations           — DB engine/session setup
Step 6:  backend/services/session.py          — persistent session store
Step 7:  backend/repositories/session_repo.py — session + scorecard CRUD
Step 8:  backend/services/gladia.py           — external API client
Step 9:  backend/services/gemini.py           — external API client
Step 10: backend/services/google_tts.py       — external API client
Step 11: backend/core/orchestrator.py         — depends on all services
Step 12: backend/routers/session.py           — create session endpoint (backend IDs)
Step 13: backend/routers/ws.py                — depends on orchestrator
Step 14: backend/main.py                      — wires everything together
Step 15: frontend/hooks/useWebSocket.ts       — connect to backend
Step 16: frontend/hooks/useAudioCapture.ts    — mic capture + VAD
Step 17: frontend/components/Canvas.tsx       — Excalidraw wrapper
Step 18: frontend/components/AudioCapture.tsx — ties audio hook to UI
Step 19: frontend/stores/interviewStore.ts    — Zustand store
Step 20: frontend/app/interview/[session_id]  — main interview page
Step 21: frontend/components/Scorecard.tsx    — scorecard display
Step 22: frontend/app/scorecard/[session_id]  — scorecard page
Step 23: frontend/app/page.tsx                — landing page (last)
```

---

*End of spec. If any requirement is ambiguous, implement the simpler interpretation and add a TODO comment.*
- LLM must append a `<trigger>` JSON block to each response to instruct scheduling.
- Orchestrator must clamp trigger values:
  - min_seconds >= 5
  - max_seconds <= 300
  - max_seconds >= min_seconds + 10
