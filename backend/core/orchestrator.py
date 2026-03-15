from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass, field
from enum import Enum
import json
import logging
import os
from pathlib import Path
import time
from typing import Any, Awaitable, Callable, Protocol

from core.models import InterviewState


logger = logging.getLogger("orchestrator")


class GeminiClient(Protocol):
    async def complete(self, system_prompt: str, context: dict[str, Any]) -> str: ...


class TTSClient(Protocol):
    async def synthesize(self, text: str) -> bytes: ...


SendFn = Callable[[dict[str, Any]], Awaitable[None]]
NowFn = Callable[[], float]
EventSinkFn = Callable[[str, dict[str, Any]], Awaitable[None]]
ContextEnricherFn = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]
QuotaConsumeFn = Callable[[str], Awaitable[dict[str, Any]]]
QuotaReadFn = Callable[[], Awaitable[dict[str, Any] | None]]


class TurnControllerState(str, Enum):
    LISTENING = "LISTENING"
    WAITING_FOR_END = "WAITING_FOR_END"
    THINKING = "THINKING"
    SPEAKING = "SPEAKING"
    INTERRUPTED = "INTERRUPTED"


class TriggerMode(str, Enum):
    WAIT_FOR_ANSWER = "wait_for_answer"
    WAIT_FOR_PROGRESS = "wait_for_progress"
    MONITOR_ONLY = "monitor_only"
    FOLLOW_UP_SOON = "follow_up_soon"
    WAIT_FOR_SILENCE = "wait_for_silence"


@dataclass
class TranscriptEntry:
    role: str
    text: str
    timestamp: float


@dataclass
class OrchestratorConfig:
    silence_gate_seconds: float = 2.0
    canvas_gate_seconds: float = 5.0
    min_llm_interval_seconds: float = 3.0
    stability_gate_seconds: float = 0.4
    content_min_chars: int = int(os.getenv("LLM_MIN_CHARS", "40"))
    content_min_words: int = int(os.getenv("LLM_MIN_WORDS", "8"))
    interviewer_prompt_path: str = "prompts/interviewer_base.txt"
    max_llm_per_minute: int = int(os.getenv("LLM_MAX_PER_MIN", "6"))
    fallback_idle_seconds: float = float(os.getenv("LLM_FALLBACK_IDLE_SECONDS", "180"))
    transcript_window_entries: int = int(os.getenv("TRANSCRIPT_WINDOW_ENTRIES", "10"))
    clarification_window_entries: int = int(os.getenv("CLARIFICATION_WINDOW_ENTRIES", "4"))
    deep_dive_window_entries: int = int(os.getenv("DEEP_DIVE_WINDOW_ENTRIES", "6"))
    trigger_min_seconds_floor: int = int(os.getenv("TRIGGER_MIN_SECONDS_FLOOR", "5"))
    trigger_max_seconds_ceiling: int = int(os.getenv("TRIGGER_MAX_SECONDS_CEILING", "300"))
    trigger_min_gap_seconds: int = int(os.getenv("TRIGGER_MIN_GAP_SECONDS", "10"))


@dataclass
class TriggerSchedule:
    mode: TriggerMode
    min_seconds: int
    max_seconds: int | None
    fire_on_canvas_change: bool
    reason: str = ""


@dataclass
class InterviewOrchestrator:
    session_id: str
    problem: dict[str, Any]
    send_json: SendFn
    gemini: GeminiClient
    tts: TTSClient | None = None
    event_sink: EventSinkFn | None = None
    context_enricher: ContextEnricherFn | None = None
    quota_consumer: QuotaConsumeFn | None = None
    quota_reader: QuotaReadFn | None = None
    config: OrchestratorConfig = field(default_factory=OrchestratorConfig)
    now_fn: NowFn = time.monotonic

    controller_state: TurnControllerState = TurnControllerState.LISTENING
    interview_state: InterviewState = InterviewState.INTRO
    transcript_history: list[TranscriptEntry] = field(default_factory=list)
    rubric_scores: dict[str, float] = field(default_factory=dict)
    canvas_description: str = "Canvas is empty."
    canvas_diff: str = ""
    last_ai_utterance: str = ""

    _prompt_cache: str | None = None
    _new_user_text: str = ""
    _last_transcript_growth_ts: float = 0.0
    _last_speech_ts: float = 0.0
    _last_llm_call_ts: float = 0.0
    _last_canvas_change_ts: float = 0.0
    _stt_final_received: bool = False
    _ai_is_speaking: bool = False
    _silence_emitted_since_last_speech: bool = False
    _latest_partial_text: str = ""
    _llm_call_timestamps: list[float] = field(default_factory=list)
    _llm_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    _silence_retry_task: asyncio.Task | None = None
    _last_invoked_user_text: str = ""
    _trigger_schedule: TriggerSchedule = field(
        default_factory=lambda: TriggerSchedule(
            mode=TriggerMode.WAIT_FOR_SILENCE,
            min_seconds=0,
            max_seconds=None,
            fire_on_canvas_change=True,
            reason="default",
        )
    )
    _trigger_start_ts: float = 0.0

    async def on_user_audio_chunk(self) -> None:
        now = self.now_fn()
        await self._emit_event("audio_chunk", {"timestamp": now})
        self._cancel_silence_retry()
        self._last_speech_ts = now
        self._silence_emitted_since_last_speech = False

        if self.canvas_diff:
            self._log_gate(
                "canvas_only_cancelled",
                reason="speech_resumed",
                canvas_diff_present=True,
                at=now,
            )
            self.canvas_diff = ""

        if self.controller_state == TurnControllerState.SPEAKING and self._ai_is_speaking:
            await self._handle_barge_in()
        else:
            self.controller_state = TurnControllerState.WAITING_FOR_END

    async def on_transcript(self, text: str, is_final: bool) -> None:
        clean = text.strip()
        if not clean:
            self._log_gate("transcript_ignored", reason="empty_text")
            return

        now = self.now_fn()
        self._cancel_silence_retry()
        self._last_transcript_growth_ts = now
        self._last_speech_ts = now
        if is_final:
            self._new_user_text = f"{self._new_user_text} {clean}".strip()
            self._latest_partial_text = ""
        else:
            self._latest_partial_text = clean
        self._stt_final_received = self._stt_final_received or is_final
        self._silence_emitted_since_last_speech = False
        self.controller_state = TurnControllerState.WAITING_FOR_END

        await self.send_json(
            {
                "type": "transcript",
                "data": {"text": clean, "is_final": is_final},
            }
        )
        await self._emit_event(
            "user_transcript_final" if is_final else "user_transcript_partial",
            {"text": clean, "is_final": is_final, "timestamp": now},
        )

        if is_final:
            await self._maybe_invoke_llm(reason="stt_final", invocation_kind="auto")

    async def on_silence_detected(self, duration_ms: int = 1500) -> None:
        now = self.now_fn()
        silence_secs = max(0.0, duration_ms / 1000.0)

        if self._silence_emitted_since_last_speech:
            self._log_gate(
                "silence_ignored",
                reason="duplicate_silence",
                duration_ms=duration_ms,
                at=now,
            )
            return

        if now - self._last_speech_ts < silence_secs:
            self._log_gate(
                "silence_ignored",
                reason="speech_too_recent",
                duration_ms=duration_ms,
                since_last_speech=now - self._last_speech_ts,
            )
            return

        self._silence_emitted_since_last_speech = True
        await self._emit_event("silence_detected", {"duration_ms": duration_ms, "timestamp": now})
        if not self._stt_final_received and not self._new_user_text and self._latest_partial_text:
            self._new_user_text = self._latest_partial_text
            self._stt_final_received = True
        invoked = await self._maybe_invoke_llm(reason="silence", invocation_kind="auto")
        if not invoked and self._passes_content_gate(self._new_user_text):
            retry_delay = self._compute_retry_delay()
            self._schedule_silence_retry(retry_delay)
            self._log_gate(
                "silence_retry_scheduled",
                delay_seconds=retry_delay,
                has_meaningful_content=True,
            )

    async def force_invoke_llm(self) -> None:
        if not self._stt_final_received and not self._new_user_text and self._latest_partial_text:
            self._new_user_text = self._latest_partial_text
            self._stt_final_received = True
        await self._maybe_invoke_llm(reason="force", invocation_kind="auto")

    async def ask_next_question(self) -> None:
        await self._maybe_invoke_llm(
            reason="clarification_request",
            allow_empty=True,
            invocation_kind="clarification",
        )

    async def maybe_invoke_fallback(self) -> None:
        now = self.now_fn()
        if not self._trigger_schedule:
            return
        if self._trigger_schedule.max_seconds is None:
            return
        if now - self._trigger_start_ts < self._trigger_schedule.max_seconds:
            logger.debug(
                "fallback_skipped",
                extra={
                    "session_id": self.session_id,
                    "elapsed": now - self._trigger_start_ts,
                    "max_seconds": self._trigger_schedule.max_seconds,
                    "mode": self._trigger_schedule.mode.value,
                },
            )
            return
        if self.controller_state != TurnControllerState.LISTENING:
            logger.debug(
                "fallback_skipped",
                extra={
                    "session_id": self.session_id,
                    "blocked_by": "controller_state",
                    "state": self.controller_state.value,
                },
            )
            return
        if self.canvas_diff.strip():
            logger.debug(
                "fallback_skipped",
                extra={
                    "session_id": self.session_id,
                    "blocked_by": "canvas_diff",
                },
            )
            return
        if now - self._last_speech_ts < self.config.silence_gate_seconds:
            logger.debug(
                "fallback_skipped",
                extra={
                    "session_id": self.session_id,
                    "blocked_by": "silence_gate",
                    "since_last_speech": now - self._last_speech_ts,
                },
            )
            return
        await self._maybe_invoke_llm(reason="fallback", allow_empty=True, invocation_kind="auto")

    async def invoke_final_summary(self) -> None:
        await self._maybe_invoke_llm(reason="summary", allow_empty=True, invocation_kind="summary")

    async def on_canvas_context(self, canvas_description: str, canvas_diff: str) -> None:
        now = self.now_fn()
        self.canvas_description = canvas_description or self.canvas_description
        self.canvas_diff = canvas_diff
        self._last_canvas_change_ts = now
        await self._emit_event(
            "canvas_update",
            {
                "canvas_description": self.canvas_description,
                "canvas_diff": self.canvas_diff,
                "timestamp": now,
            },
        )

    async def maybe_invoke_for_canvas_only(self) -> None:
        now = self.now_fn()
        if not self.canvas_diff.strip():
            self._log_gate("canvas_only_skipped", blocked_by="empty_diff", at=now)
            return
        if now - self._last_speech_ts < self.config.canvas_gate_seconds:
            self._log_gate(
                "canvas_only_skipped",
                blocked_by="canvas_quiet_window",
                since_last_speech=now - self._last_speech_ts,
                required_seconds=self.config.canvas_gate_seconds,
            )
            return
        if not self._should_fire_for_trigger(now=now, signal="canvas"):
            self._log_gate("canvas_only_skipped", blocked_by="trigger_schedule", at=now)
            return
        await self._maybe_invoke_llm(reason="canvas_only", invocation_kind="auto")

    async def _maybe_invoke_llm(
        self,
        reason: str,
        *,
        allow_empty: bool = False,
        invocation_kind: str = "auto",
    ) -> bool:
        now = self.now_fn()
        await self._emit_event("llm_invocation_requested", {"reason": reason, "timestamp": now})

        if self.config.max_llm_per_minute > 0:
            cutoff = now - 60.0
            self._llm_call_timestamps = [
                ts for ts in self._llm_call_timestamps if ts >= cutoff
            ]
            if len(self._llm_call_timestamps) >= self.config.max_llm_per_minute:
                await self._notify_invoke_skipped(reason=reason, blocked_by="rate_limit")
                return False

        cooldown_pass = now - self._last_llm_call_ts >= self.config.min_llm_interval_seconds
        if not cooldown_pass:
            await self._notify_invoke_skipped(reason=reason, blocked_by="cooldown")
            return False

        stability_pass = now - self._last_transcript_growth_ts >= self.config.stability_gate_seconds
        if not stability_pass and reason != "stt_final":
            await self._notify_invoke_skipped(reason=reason, blocked_by="stability")
            return False

        has_meaningful_user_content = self._passes_content_gate(self._new_user_text)
        silence_ready = now - self._last_speech_ts >= self.config.silence_gate_seconds
        end_of_turn = self._stt_final_received or silence_ready

        if reason != "canvas_only" and not has_meaningful_user_content and not allow_empty:
            await self._notify_invoke_skipped(reason=reason, blocked_by="content_gate")
            return False
        if reason != "canvas_only" and not end_of_turn and not allow_empty:
            await self._notify_invoke_skipped(reason=reason, blocked_by="end_of_turn")
            return False
        if reason in {"silence", "silence_retry", "stt_final"} and not self._should_fire_for_trigger(
            now=now,
            signal="silence",
        ):
            await self._notify_invoke_skipped(reason=reason, blocked_by="trigger_schedule")
            return False

        pending_user_text = self._new_user_text.strip()
        if (
            invocation_kind == "auto"
            and pending_user_text
            and pending_user_text == self._last_invoked_user_text
            and not self.canvas_diff.strip()
        ):
            logger.debug(
                "invoke_skipped_duplicate_turn",
                extra={
                    "session_id": self.session_id,
                    "reason": reason,
                    "pending_user_text_chars": len(pending_user_text),
                },
            )
            await self._notify_invoke_skipped(reason=reason, blocked_by="duplicate_turn")
            return False

        async with self._llm_lock:
            if self.controller_state == TurnControllerState.THINKING:
                await self._notify_invoke_skipped(reason=reason, blocked_by="already_thinking")
                return False

            quota_ok = await self._consume_quota(invocation_kind=invocation_kind, reason=reason)
            if not quota_ok:
                return False

            self.controller_state = TurnControllerState.THINKING
            await self._invoke_llm(invocation_reason=reason, invocation_kind=invocation_kind)
            return True

    async def _consume_quota(self, invocation_kind: str, reason: str) -> bool:
        if not self.quota_consumer:
            return True
        try:
            decision = await self.quota_consumer(invocation_kind)
        except Exception:
            logger.exception("quota_consume_failed", extra={"session_id": self.session_id})
            return False

        status = decision.get("status")
        if isinstance(status, dict):
            await self.send_json({"type": "quota_status", "data": status})

        if decision.get("allowed", False):
            await self._emit_event(
                "llm_invoked",
                {
                    "reason": reason,
                    "invocation_kind": invocation_kind,
                    "mode": decision.get("mode", "paid"),
                    "timestamp": self.now_fn(),
                },
            )
            return True

        blocked_by = str(decision.get("blocked_by", "quota_exhausted"))
        await self._emit_event(
            "llm_blocked_quota",
            {
                "reason": reason,
                "invocation_kind": invocation_kind,
                "blocked_by": blocked_by,
                "timestamp": self.now_fn(),
            },
        )
        await self._notify_invoke_skipped(reason=reason, blocked_by=blocked_by)
        if blocked_by == "quota_exhausted":
            await self.send_json(
                {
                    "type": "quota_exhausted",
                    "data": {
                        "message": "Insight quota exhausted. Interview continues without AI assistance.",
                        "reason": reason,
                    },
                }
            )
        return False

    async def _invoke_llm(self, invocation_reason: str, invocation_kind: str) -> None:
        self._last_llm_call_ts = self.now_fn()
        self._llm_call_timestamps.append(self._last_llm_call_ts)
        system_prompt = self._load_prompt_template()
        pending_user_text = self._new_user_text.strip()
        base_context = self._build_context(pending_user_text=pending_user_text)
        context = await self._enrich_context(base_context)

        try:
            raw_text = (await self.gemini.complete(system_prompt=system_prompt, context=context)).strip()
            logger.info(
                "llm_raw_response",
                extra={
                    "session_id": self.session_id,
                    "reason": invocation_reason,
                    "invocation_kind": invocation_kind,
                    "chars": len(raw_text),
                    "preview": raw_text[:400],
                },
            )
            ai_text, schedule = self._parse_trigger_response(raw_text)
        except Exception:
            await self._emit_event(
                "error",
                {"message": "LLM invocation failed", "code": "LLM_FAILED"},
            )
            self.controller_state = TurnControllerState.LISTENING
            await self.send_json(
                {
                    "type": "error",
                    "data": {
                        "message": "LLM invocation failed. Please retry.",
                        "code": "LLM_FAILED",
                    },
                }
            )
            return

        now = self.now_fn()
        if pending_user_text:
            self.transcript_history.append(
                TranscriptEntry(role="user", text=pending_user_text, timestamp=now)
            )
        self.last_ai_utterance = ai_text
        self.transcript_history.append(TranscriptEntry(role="ai", text=ai_text, timestamp=now))
        self._new_user_text = ""
        self._stt_final_received = False
        self.canvas_diff = ""
        if pending_user_text:
            self._last_invoked_user_text = pending_user_text
        self._silence_emitted_since_last_speech = True
        if schedule:
            self._trigger_schedule = schedule
            # Anchor schedule timing to when the LLM call started, not when response arrived.
            self._trigger_start_ts = self._last_llm_call_ts or now
            logger.info(
                "trigger_schedule_applied",
                extra={
                    "session_id": self.session_id,
                    "mode": schedule.mode.value,
                    "min_seconds": schedule.min_seconds,
                    "max_seconds": schedule.max_seconds,
                    "fire_on_canvas_change": schedule.fire_on_canvas_change,
                    "reason": schedule.reason,
                    "anchor_ts": self._trigger_start_ts,
                },
            )
        else:
            logger.info(
                "trigger_schedule_missing",
                extra={
                    "session_id": self.session_id,
                    "reason": invocation_reason,
                    "invocation_kind": invocation_kind,
                },
            )
        await self._emit_event(
            "llm_response",
            {
                "text": ai_text,
                "timestamp": now,
                "invocation_reason": invocation_reason,
                "invocation_kind": invocation_kind,
            },
        )

        await self.send_json(
            {
                "type": "ai_text",
                "data": {
                    "text": ai_text,
                    "state": self.interview_state.value,
                    "invocation_kind": invocation_kind,
                    "invocation_reason": invocation_reason,
                },
            }
        )

        if self.tts:
            try:
                self.controller_state = TurnControllerState.SPEAKING
                self._ai_is_speaking = True
                audio_bytes = await self.tts.synthesize(ai_text)
                audio_b64 = base64.b64encode(audio_bytes).decode("ascii")
                await self.send_json({"type": "ai_audio", "data": audio_b64})
            except Exception:
                await self.send_json(
                    {
                        "type": "ai_text",
                        "data": {
                            "text": ai_text,
                            "state": self.interview_state.value,
                            "invocation_kind": invocation_kind,
                            "invocation_reason": invocation_reason,
                        },
                    }
                )
            finally:
                self._ai_is_speaking = False
                self.controller_state = TurnControllerState.LISTENING
            return

        self.controller_state = TurnControllerState.LISTENING

    async def _handle_barge_in(self) -> None:
        self._ai_is_speaking = False
        self.controller_state = TurnControllerState.INTERRUPTED
        await self._emit_event("state_change", {"to": TurnControllerState.INTERRUPTED.value})
        self.controller_state = TurnControllerState.WAITING_FOR_END

    def _passes_content_gate(self, text: str) -> bool:
        trimmed = text.strip()
        if not trimmed:
            return False
        if len(trimmed) >= self.config.content_min_chars:
            return True
        return len(trimmed.split()) >= self.config.content_min_words

    def clear_pending_user_text(self) -> None:
        self._new_user_text = ""
        self._stt_final_received = False

    def _build_context(self, pending_user_text: str = "") -> dict[str, Any]:
        transcript_history = [
            {"role": entry.role, "text": entry.text, "timestamp": entry.timestamp}
            for entry in self.transcript_history
        ]
        if pending_user_text:
            transcript_history.append(
                {
                    "role": "user",
                    "text": pending_user_text,
                    "timestamp": self.now_fn(),
                    "buffered": True,
                }
            )

        window_limit = self.config.transcript_window_entries
        if self.interview_state == InterviewState.CLARIFICATION:
            window_limit = self.config.clarification_window_entries
        elif self.interview_state == InterviewState.DEEP_DIVE:
            window_limit = self.config.deep_dive_window_entries

        transcript_window = transcript_history[-window_limit:] if window_limit > 0 else transcript_history
        older_turns = transcript_history[:-window_limit] if window_limit > 0 else []
        transcript_summary = self._build_transcript_summary(older_turns)

        problem_prompt = self._load_problem_prompt(self.problem.get("id", ""))

        return {
            "state": self.interview_state.value,
            "transcript_window": transcript_window,
            "transcript_summary": transcript_summary,
            "pending_user_turn": pending_user_text,
            "canvas_description": self.canvas_description,
            "canvas_diff": self.canvas_diff,
            "last_ai_utterance": self.last_ai_utterance,
            "rubric_scores_so_far": self.rubric_scores,
            "problem": {
                "id": self.problem.get("id", ""),
                "title": self.problem.get("title", ""),
            },
            "problem_prompt": problem_prompt,
        }

    def _parse_trigger_response(self, raw_text: str) -> tuple[str, TriggerSchedule | None]:
        if "<trigger>" not in raw_text or "</trigger>" not in raw_text:
            return raw_text.strip(), None
        before, _, rest = raw_text.partition("<trigger>")
        trigger_body, _, _ = rest.partition("</trigger>")
        try:
            payload = json.loads(trigger_body.strip())
        except json.JSONDecodeError:
            logger.warning(
                "trigger_parse_failed",
                extra={
                    "session_id": self.session_id,
                    "payload_preview": trigger_body[:400],
                },
            )
            return raw_text.strip(), None
        schedule = self._sanitize_trigger(payload)
        return before.strip(), schedule

    def _sanitize_trigger(self, payload: dict[str, Any]) -> TriggerSchedule:
        mode_raw = str(payload.get("mode", TriggerMode.WAIT_FOR_SILENCE.value))
        try:
            mode = TriggerMode(mode_raw)
        except ValueError:
            mode = TriggerMode.WAIT_FOR_SILENCE
        min_seconds = int(payload.get("min_seconds", 0))
        max_seconds_value = payload.get("max_seconds")
        max_seconds = int(max_seconds_value) if max_seconds_value is not None else None
        fire_on_canvas = bool(payload.get("fire_on_canvas_change", True))
        reason = str(payload.get("reason", ""))[:200]

        min_seconds = max(min_seconds, self.config.trigger_min_seconds_floor)
        if max_seconds is not None:
            max_seconds = min(max_seconds, self.config.trigger_max_seconds_ceiling)
            max_seconds = max(max_seconds, min_seconds + self.config.trigger_min_gap_seconds)

        schedule = TriggerSchedule(
            mode=mode,
            min_seconds=min_seconds,
            max_seconds=max_seconds,
            fire_on_canvas_change=fire_on_canvas,
            reason=reason,
        )
        logger.debug(
            "trigger_sanitized",
            extra={
                "session_id": self.session_id,
                "mode": schedule.mode.value,
                "min_seconds": schedule.min_seconds,
                "max_seconds": schedule.max_seconds,
                "fire_on_canvas_change": schedule.fire_on_canvas_change,
                "reason": schedule.reason,
            },
        )
        return schedule

    def _should_fire_for_trigger(self, *, now: float, signal: str) -> bool:
        schedule = self._trigger_schedule
        if not schedule:
            return True
        base_ts = self._last_llm_call_ts or self._trigger_start_ts
        elapsed = max(0.0, now - base_ts)
        if elapsed < schedule.min_seconds:
            logger.debug(
                "trigger_blocked_min_seconds",
                extra={
                    "session_id": self.session_id,
                    "signal": signal,
                    "elapsed": elapsed,
                    "min_seconds": schedule.min_seconds,
                },
            )
            return False
        if schedule.max_seconds is not None and elapsed >= schedule.max_seconds:
            logger.debug(
                "trigger_forced_max_seconds",
                extra={
                    "session_id": self.session_id,
                    "signal": signal,
                    "elapsed": elapsed,
                    "max_seconds": schedule.max_seconds,
                },
            )
            return True
        if signal == "canvas":
            logger.debug(
                "trigger_canvas_check",
                extra={
                    "session_id": self.session_id,
                    "signal": signal,
                    "fire_on_canvas_change": schedule.fire_on_canvas_change,
                },
            )
            return schedule.fire_on_canvas_change
        silence_gate = {
            TriggerMode.WAIT_FOR_ANSWER: 4.0,
            TriggerMode.FOLLOW_UP_SOON: 1.5,
            TriggerMode.WAIT_FOR_SILENCE: 1.5,
            TriggerMode.WAIT_FOR_PROGRESS: 6.0,
            TriggerMode.MONITOR_ONLY: 999.0,
        }.get(schedule.mode, 1.5)
        silence_elapsed = now - self._last_speech_ts
        should_fire = silence_elapsed >= silence_gate
        logger.debug(
            "trigger_silence_check",
            extra={
                "session_id": self.session_id,
                "signal": signal,
                "mode": schedule.mode.value,
                "silence_elapsed": silence_elapsed,
                "silence_gate": silence_gate,
                "should_fire": should_fire,
            },
        )
        return should_fire

    def _build_transcript_summary(self, older_turns: list[dict[str, Any]]) -> str:
        if not older_turns:
            return ""
        user_count = sum(1 for turn in older_turns if turn.get("role") == "user")
        ai_count = sum(1 for turn in older_turns if turn.get("role") == "ai")
        last_user = next((turn.get("text", "") for turn in reversed(older_turns) if turn.get("role") == "user"), "")
        last_ai = next((turn.get("text", "") for turn in reversed(older_turns) if turn.get("role") == "ai"), "")
        parts = [
            f"Earlier context: {user_count} user turns and {ai_count} AI turns.",
        ]
        if last_user:
            parts.append(f"Latest earlier user point: {last_user[:160]}")
        if last_ai:
            parts.append(f"Latest earlier AI point: {last_ai[:160]}")
        return " ".join(parts)

    def _load_prompt_template(self) -> str:
        if self._prompt_cache is not None:
            return self._prompt_cache

        path = Path(self.config.interviewer_prompt_path)
        if not path.is_absolute():
            backend_root = Path(__file__).resolve().parents[1]
            repo_root = backend_root.parent
            path = repo_root / self.config.interviewer_prompt_path

        try:
            self._prompt_cache = path.read_text(encoding="utf-8")
        except OSError:
            self._prompt_cache = (
                "You are a system design interviewer. Ask one concise question at a time."
            )
        return self._prompt_cache

    def _load_problem_prompt(self, problem_id: str) -> dict[str, Any]:
        if not problem_id:
            return {}
        repo_root = Path(__file__).resolve().parents[2]
        path = repo_root / "data" / "interview_prompts" / f"{problem_id}.json"
        if not path.exists():
            return {}
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    async def _notify_invoke_skipped(self, reason: str, blocked_by: str) -> None:
        await self._emit_event(
            "llm_invocation_skipped",
            {"reason": reason, "blocked_by": blocked_by, "timestamp": self.now_fn()},
        )
        await self.send_json(
            {
                "type": "invoke_skipped",
                "data": {"reason": reason, "blocked_by": blocked_by},
            }
        )

    def _log_gate(self, event: str, **kwargs: Any) -> None:
        payload = {
            "event": event,
            "session_id": self.session_id,
            "controller_state": self.controller_state.value,
            **kwargs,
        }
        logger.debug(
            "orchestrator_event",
            extra=payload,
        )

    async def _emit_event(self, event_type: str, payload: dict[str, Any]) -> None:
        if not self.event_sink:
            return
        try:
            await self.event_sink(event_type, payload)
        except Exception:
            logger.exception("failed_to_persist_event", extra={"event_type": event_type})

    async def _enrich_context(self, context: dict[str, Any]) -> dict[str, Any]:
        if not self.context_enricher:
            return context
        try:
            return await self.context_enricher(context)
        except Exception:
            logger.exception("failed_to_enrich_context", extra={"session_id": self.session_id})
            return context

    def _compute_retry_delay(self) -> float:
        now = self.now_fn()
        cooldown_remaining = max(
            0.0,
            self.config.min_llm_interval_seconds - (now - self._last_llm_call_ts),
        )
        stability_remaining = max(
            0.0,
            self.config.stability_gate_seconds - (now - self._last_transcript_growth_ts),
        )
        return max(cooldown_remaining, stability_remaining, 0.1)

    def _cancel_silence_retry(self) -> None:
        if self._silence_retry_task:
            self._silence_retry_task.cancel()
            self._silence_retry_task = None

    def _schedule_silence_retry(self, delay_seconds: float) -> None:
        self._cancel_silence_retry()
        self._silence_retry_task = asyncio.create_task(self._run_silence_retry(delay_seconds))

    async def _run_silence_retry(self, delay_seconds: float) -> None:
        try:
            await asyncio.sleep(delay_seconds)
            now = self.now_fn()
            if now - self._last_speech_ts < self.config.silence_gate_seconds:
                return
            if not self._passes_content_gate(self._new_user_text):
                return
            await self._maybe_invoke_llm(reason="silence_retry", invocation_kind="auto")
        except asyncio.CancelledError:
            return
        finally:
            self._silence_retry_task = None
