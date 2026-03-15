from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timezone
import json
import os
import struct
import time

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from core.orchestrator import InterviewOrchestrator
from data.problems import PROBLEMS
from db import AsyncSessionLocal
from parser.diff import CanvasUpdateFormatter
from repositories.session_repo import SessionRepository
from services.context_builder import SessionContextBuilder
from services.gemini import GeminiService
from services.gladia import GladiaConnectionError, GladiaSTTService
from services.gladia_buffered import pcm16_to_wav, transcribe_buffered_pcm
from services.parakeet_local import transcribe_parakeet_local

router = APIRouter(tags=["ws"])
gemini_service = GeminiService()
session_repo = SessionRepository()
DEBUG_WS = os.getenv("DEBUG_WS_LOGS", "0") == "1"
STT_MODE = os.getenv("STT_MODE", "buffered")  # real_time | buffered | parakeet_local | browser
MIN_CONTENT_CHARS = 12
MIN_CONTENT_WORDS = 3
FALLBACK_LOOP_SECONDS = float(os.getenv("LLM_FALLBACK_LOOP_SECONDS", "2"))
BUFFER_MIN_MS = int(os.getenv("GLADIA_BUFFER_MIN_MS", "400"))
BUFFER_RMS_THRESHOLD = float(os.getenv("GLADIA_BUFFER_RMS_THRESHOLD", "0.02"))


def _is_meaningful_text(text: str) -> bool:
    trimmed = text.strip()
    if not trimmed:
        return False
    if len(trimmed) >= MIN_CONTENT_CHARS:
        return True
    return len(trimmed.split()) >= MIN_CONTENT_WORDS


def _pcm16_rms(pcm_bytes: bytes) -> float:
    if not pcm_bytes:
        return 0.0
    count = len(pcm_bytes) // 2
    if count == 0:
        return 0.0
    total = 0.0
    for i in range(0, count * 2, 2):
        sample = struct.unpack_from("<h", pcm_bytes, i)[0]
        norm = sample / 32768.0
        total += norm * norm
    return (total / count) ** 0.5


def _normalize_budget(snapshot: dict) -> dict:
    return {
        "session_id": snapshot.get("session_id"),
        "duration_minutes": snapshot.get("duration_minutes", 45),
        "insight_quota_total": snapshot.get("insight_quota_total", 30),
        "insight_quota_remaining": snapshot.get("insight_quota_remaining", 30),
        "reserved_summary_calls": snapshot.get("reserved_summary_calls", 1),
        "grace_clarifications_remaining": snapshot.get("grace_clarifications_remaining", 1),
        "auto_insights_paused_until": snapshot.get("auto_insights_paused_until"),
    }


@router.websocket("/ws/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str) -> None:
    await websocket.accept()
    if DEBUG_WS:
        print(f"[ws] connected session_id={session_id}")

    problem = PROBLEMS[0] if PROBLEMS else {"id": "unknown", "title": "Unknown Problem"}
    context_builder = SessionContextBuilder(repo=session_repo)

    async def persist_event(event_type: str, payload: dict) -> None:
        try:
            async with AsyncSessionLocal() as db:
                await session_repo.append_event(
                    db=db,
                    session_id=session_id,
                    event_type=event_type,
                    payload=payload,
                )
        except Exception:
            print(f"[ws] event persistence failed type={event_type} session_id={session_id}")

    async def enrich_context(base_context: dict) -> dict:
        async with AsyncSessionLocal() as db:
            return await context_builder.build_context(
                db=db,
                session_id=session_id,
                base_context=base_context,
            )

    async def read_quota_status() -> dict[str, object] | None:
        async with AsyncSessionLocal() as db:
            snapshot = await session_repo.get_budget_snapshot(db=db, session_id=session_id)
        if snapshot is None:
            return None
        return _normalize_budget(snapshot.to_dict())

    async def consume_quota(invocation_kind: str) -> dict[str, object]:
        reason = "auto"
        if invocation_kind == "clarification":
            reason = "clarification"
        elif invocation_kind == "summary":
            reason = "summary"

        async with AsyncSessionLocal() as db:
            ok, mode_or_blocked, snapshot = await session_repo.consume_call(
                db=db,
                session_id=session_id,
                reason=reason,
            )
        if snapshot is None:
            return {"allowed": False, "blocked_by": "session_not_found", "status": None}

        status = _normalize_budget(snapshot.to_dict())
        if ok and status.get("insight_quota_remaining") == 5:
            await persist_event(
                "quota_warning",
                {"remaining": 5, "session_id": session_id},
            )

        if ok:
            await persist_event(
                "llm_invoked",
                {
                    "invocation_kind": invocation_kind,
                    "billing_mode": mode_or_blocked,
                    "remaining": status.get("insight_quota_remaining"),
                },
            )
            return {
                "allowed": True,
                "mode": mode_or_blocked,
                "status": status,
            }

        await persist_event(
            "llm_blocked_quota",
            {
                "invocation_kind": invocation_kind,
                "blocked_by": mode_or_blocked,
                "remaining": status.get("insight_quota_remaining"),
            },
        )
        return {
            "allowed": False,
            "blocked_by": mode_or_blocked,
            "status": status,
        }

    orchestrator = InterviewOrchestrator(
        session_id=session_id,
        problem=problem,
        send_json=websocket.send_json,
        gemini=gemini_service,
        tts=None,
        event_sink=persist_event,
        context_enricher=enrich_context,
        quota_consumer=consume_quota,
        quota_reader=read_quota_status,
    )
    canvas_formatter = CanvasUpdateFormatter(
        mode=os.getenv("CANVAS_CONTEXT_MODE", "hybrid")  # incremental|full|hybrid
    )
    previous_elements: dict[str, dict] = {}
    stt_service = GladiaSTTService()
    buffered_audio: bytearray = bytearray()
    last_buffered_ts: float = 0.0

    async def handle_gladia_transcript(text: str, is_final: bool) -> None:
        if DEBUG_WS:
            print(
                f"[ws] stt transcript session_id={session_id} final={is_final} chars={len(text)}"
            )
        print(f"[gladia] transcript final={is_final} chars={len(text)} text='{text}'")
        await orchestrator.on_transcript(text=text, is_final=is_final)

    if STT_MODE == "real_time":
        try:
            await stt_service.on_transcript(handle_gladia_transcript)
            await stt_service.connect()
        except GladiaConnectionError:
            await websocket.send_json(
                {
                    "type": "error",
                    "data": {
                        "message": "STT connection failed. Please refresh and retry.",
                        "code": "STT_FAILED",
                    },
                }
            )
            await persist_event(
                "error",
                {"message": "STT connection failed", "code": "STT_FAILED"},
            )
            await websocket.close()
            return

    stop_periodic = asyncio.Event()
    periodic_task: asyncio.Task | None = None

    async def fallback_loop() -> None:
        while not stop_periodic.is_set():
            await asyncio.sleep(FALLBACK_LOOP_SECONDS)
            if stop_periodic.is_set():
                break
            await orchestrator.maybe_invoke_fallback()

    if FALLBACK_LOOP_SECONDS > 0:
        periodic_task = asyncio.create_task(fallback_loop())

    try:
        while True:
            raw = await websocket.receive_text()
            if DEBUG_WS:
                print(f"[ws] raw message len={len(raw)} session_id={session_id}")
            try:
                message = json.loads(raw)
            except json.JSONDecodeError:
                await websocket.send_json(
                    {
                        "type": "error",
                        "data": {
                            "message": "Invalid JSON message",
                            "code": "BAD_JSON",
                        },
                    }
                )
                await persist_event(
                    "error",
                    {
                        "message": "Invalid JSON message",
                        "code": "BAD_JSON",
                    },
                )
                continue

            msg_type = message.get("type")
            payload = message.get("data")

            if msg_type == "session_start":
                if DEBUG_WS:
                    print(f"[ws] session_start session_id={session_id} payload={payload}")
                requested_problem_id = payload.get("problem_id") if isinstance(payload, dict) else None
                if requested_problem_id:
                    problem = next(
                        (p for p in PROBLEMS if p.get("id") == requested_problem_id),
                        problem,
                    )
                    orchestrator.problem = problem
                await websocket.send_json(
                    {
                        "type": "state_change",
                        "data": {"from": "IDLE", "to": orchestrator.interview_state.value},
                    }
                )
                quota_status = await read_quota_status()
                if quota_status:
                    await websocket.send_json({"type": "quota_status", "data": quota_status})
                await persist_event(
                    "state_change",
                    {"from": "IDLE", "to": orchestrator.interview_state.value},
                )
                continue

            if msg_type == "audio_chunk":
                if DEBUG_WS and isinstance(payload, str):
                    print(f"[ws] audio_chunk session_id={session_id} b64_chars={len(payload)}")
                if not isinstance(payload, str):
                    await websocket.send_json(
                        {
                            "type": "error",
                            "data": {
                                "message": "Invalid audio chunk payload",
                                "code": "BAD_AUDIO_CHUNK",
                            },
                        }
                    )
                    continue

                try:
                    audio_bytes = base64.b64decode(payload)
                except Exception:
                    await websocket.send_json(
                        {
                            "type": "error",
                            "data": {
                                "message": "Invalid audio chunk encoding",
                                "code": "BAD_AUDIO_CHUNK",
                            },
                        }
                    )
                    continue

                if STT_MODE == "real_time":
                    try:
                        await stt_service.send_audio(audio_bytes)
                    except GladiaConnectionError:
                        await websocket.send_json(
                            {
                                "type": "error",
                                "data": {
                                    "message": "STT stream interrupted. Please refresh.",
                                    "code": "STT_FAILED",
                                },
                            }
                        )
                        continue
                else:
                    buffered_audio.extend(audio_bytes)
                    last_buffered_ts = time.monotonic()

                await orchestrator.on_user_audio_chunk()
                continue

            if msg_type == "browser_transcript":
                if not isinstance(payload, dict):
                    await websocket.send_json(
                        {
                            "type": "error",
                            "data": {
                                "message": "Invalid transcript payload",
                                "code": "BAD_TRANSCRIPT",
                            },
                        }
                    )
                    continue
                text = payload.get("text")
                is_final = payload.get("is_final", False)
                if not isinstance(text, str):
                    await websocket.send_json(
                        {
                            "type": "error",
                            "data": {
                                "message": "Invalid transcript text",
                                "code": "BAD_TRANSCRIPT",
                            },
                        }
                    )
                    continue
                await orchestrator.on_transcript(text=text, is_final=bool(is_final))
                continue

            if msg_type == "silence_detected":
                duration_ms = 1500
                if isinstance(payload, dict) and isinstance(payload.get("duration_ms"), int):
                    duration_ms = payload["duration_ms"]
                if STT_MODE == "buffered" and buffered_audio:
                    min_samples = int((BUFFER_MIN_MS / 1000.0) * 16000)
                    min_bytes = min_samples * 2
                    if len(buffered_audio) < min_bytes:
                        if DEBUG_WS:
                            print(
                                f"[stt-buffered] skip short buffer bytes={len(buffered_audio)} min_bytes={min_bytes}"
                            )
                        buffered_audio.clear()
                    else:
                        rms = _pcm16_rms(bytes(buffered_audio))
                        if rms < BUFFER_RMS_THRESHOLD:
                            if DEBUG_WS:
                                print(
                                    f"[stt-buffered] skip low rms={rms:.4f} threshold={BUFFER_RMS_THRESHOLD}"
                                )
                            buffered_audio.clear()
                        else:
                            try:
                                result = await transcribe_buffered_pcm(bytes(buffered_audio))
                                if DEBUG_WS:
                                    print(f"[gladia] buffered response={result}")
                                text = result.get("text", "") if isinstance(result, dict) else ""
                            except Exception:
                                text = ""
                            buffered_audio.clear()
                            if text and _is_meaningful_text(text):
                                await orchestrator.on_transcript(text=text, is_final=True)
                                continue
                            orchestrator.clear_pending_user_text()
                if STT_MODE == "parakeet_local" and buffered_audio:
                    try:
                        sample_rate = int(os.getenv("GLADIA_SAMPLE_RATE", "16000"))
                        wav_bytes = pcm16_to_wav(bytes(buffered_audio), sample_rate=sample_rate, channels=1)
                        wav_result = await transcribe_parakeet_local(wav_bytes)
                        text = wav_result.get("text", "") if isinstance(wav_result, dict) else ""
                    except Exception:
                        text = ""
                    buffered_audio.clear()
                    if text and _is_meaningful_text(text):
                        await orchestrator.on_transcript(text=text, is_final=True)
                        continue
                    orchestrator.clear_pending_user_text()
                await orchestrator.on_silence_detected(duration_ms=duration_ms)
                continue

            if msg_type in {"ask_question", "clarification_request"}:
                await orchestrator.ask_next_question()
                continue

            if msg_type == "pause_auto_insights":
                minutes = 5
                if isinstance(payload, dict) and isinstance(payload.get("minutes"), int):
                    minutes = payload["minutes"]
                if minutes not in {5, 10}:
                    minutes = 5
                async with AsyncSessionLocal() as db:
                    snapshot = await session_repo.pause_auto_insights(
                        db=db,
                        session_id=session_id,
                        minutes=minutes,
                    )
                if snapshot:
                    await websocket.send_json(
                        {
                            "type": "quota_status",
                            "data": _normalize_budget(snapshot.to_dict()),
                        }
                    )
                    await persist_event(
                        "auto_insights_paused",
                        {
                            "minutes": minutes,
                            "paused_until": snapshot.auto_insights_paused_until,
                        },
                    )
                continue

            if msg_type == "canvas_update":
                if not isinstance(payload, list):
                    await websocket.send_json(
                        {
                            "type": "error",
                            "data": {
                                "message": "Invalid canvas payload",
                                "code": "BAD_PAYLOAD",
                            },
                        }
                    )
                    continue

                current_elements = {
                    str(element.get("id")): element
                    for element in payload
                    if isinstance(element, dict) and element.get("id") is not None
                }
                context = canvas_formatter.build_context(
                    previous_elements=previous_elements,
                    current_elements=current_elements,
                )
                previous_elements = current_elements.copy()
                if context:
                    await orchestrator.on_canvas_context(
                        canvas_description=context.canvas_description,
                        canvas_diff=context.canvas_diff,
                    )
                    await orchestrator.maybe_invoke_for_canvas_only()
                continue

            if msg_type == "session_end":
                await orchestrator.on_silence_detected(duration_ms=1500)
                should_request_summary = True
                if isinstance(payload, dict) and isinstance(payload.get("request_summary"), bool):
                    should_request_summary = payload["request_summary"]
                if should_request_summary:
                    await orchestrator.invoke_final_summary()
                await websocket.send_json(
                    {
                        "type": "session_end_ack",
                        "data": {
                            "session_id": session_id,
                            "ended_at": datetime.now(timezone.utc).isoformat(),
                        },
                    }
                )
                break

            await websocket.send_json(
                {
                    "type": "error",
                    "data": {"message": f"Unknown message type: {msg_type}", "code": "UNKNOWN_TYPE"},
                }
            )
    except WebSocketDisconnect:
        if DEBUG_WS:
            print(f"[ws] disconnected session_id={session_id}")
    finally:
        stop_periodic.set()
        if periodic_task:
            periodic_task.cancel()
        if STT_MODE == "real_time":
            await stt_service.disconnect()
        return
