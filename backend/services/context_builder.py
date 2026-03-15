from __future__ import annotations

import json
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from db import settings
from repositories.session_repo import SessionRepository


class SessionContextBuilder:
    def __init__(
        self,
        repo: SessionRepository,
        token_threshold: int | None = None,
        recent_events_limit: int | None = None,
    ) -> None:
        self.repo = repo
        self.token_threshold = (
            token_threshold or settings.context_compaction_token_threshold
        )
        self.recent_events_limit = (
            recent_events_limit or settings.context_recent_events_limit
        )

    async def build_context(
        self,
        db: AsyncSession,
        session_id: str,
        base_context: dict[str, Any],
    ) -> dict[str, Any]:
        latest_compaction = await self.repo.get_latest_compaction(db=db, session_id=session_id)
        boundary_seq = latest_compaction.up_to_seq if latest_compaction else 0

        events = await self.repo.get_events_after(
            db=db,
            session_id=session_id,
            after_seq=boundary_seq,
            limit=self.recent_events_limit,
        )
        events_payload = [
            {
                "seq": event.seq,
                "type": event.event_type,
                "payload": event.payload_json,
            }
            for event in events
        ]

        event_turns = _extract_turns(events_payload)
        current_window = base_context.get("transcript_window", [])
        state = str(base_context.get("state", ""))
        window_cap = len(current_window) if isinstance(current_window, list) else 0
        if state == "CLARIFICATION":
            window_cap = min(window_cap or 4, 4)
        elif state == "DEEP_DIVE":
            window_cap = min(window_cap or 6, 6)

        compacted_summary = ""
        if latest_compaction and latest_compaction.summary_text:
            compacted_summary = latest_compaction.summary_text

        summary_from_events = _build_event_summary(event_turns, window_cap)
        transcript_summary = " ".join(part for part in [compacted_summary, summary_from_events] if part).strip()

        enriched = {
            **base_context,
            "transcript_summary": transcript_summary or base_context.get("transcript_summary", ""),
        }

        token_estimate = _estimate_tokens(enriched)
        if token_estimate > self.token_threshold and events_payload:
            up_to_seq = events_payload[-1]["seq"]
            summary_json = _build_compaction_summary(events_payload, base_context)
            summary_text = summary_json["summary_text"]
            latest_compaction = await self.repo.save_compaction(
                db=db,
                session_id=session_id,
                up_to_seq=up_to_seq,
                summary_text=summary_text,
                summary_json=summary_json,
                token_estimate=token_estimate,
            )
            merged_summary = " ".join(
                part
                for part in [
                    latest_compaction.summary_text,
                    enriched.get("transcript_summary", ""),
                ]
                if part
            )
            enriched["transcript_summary"] = merged_summary.strip()
            enriched["compacted"] = True
            enriched["compaction_token_estimate"] = token_estimate
        else:
            enriched["compacted"] = False
            enriched["compaction_token_estimate"] = token_estimate

        return enriched


def _estimate_tokens(payload: dict[str, Any]) -> int:
    serialized = json.dumps(payload, ensure_ascii=True)
    return max(1, len(serialized) // 4)


def _extract_turns(events: list[dict[str, Any]]) -> list[dict[str, str]]:
    turns: list[dict[str, str]] = []
    for event in events:
        payload = event.get("payload", {})
        if not isinstance(payload, dict):
            continue
        event_type = str(event.get("type", ""))
        if event_type == "user_transcript_final":
            text = str(payload.get("text", "")).strip()
            if text:
                turns.append({"role": "user", "text": text})
        elif event_type == "llm_response":
            text = str(payload.get("text", "")).strip()
            if text:
                turns.append({"role": "ai", "text": text})
    return turns


def _build_event_summary(turns: list[dict[str, str]], window_cap: int) -> str:
    if not turns:
        return ""
    if window_cap <= 0 or len(turns) <= window_cap:
        return ""
    older = turns[:-window_cap]
    user_turns = [turn for turn in older if turn.get("role") == "user"]
    ai_turns = [turn for turn in older if turn.get("role") == "ai"]
    last_user = user_turns[-1]["text"] if user_turns else ""
    last_ai = ai_turns[-1]["text"] if ai_turns else ""
    summary = f"Earlier context: {len(user_turns)} user turns and {len(ai_turns)} AI turns."
    if last_user:
        summary += f" Last earlier user point: {last_user[:140]}."
    if last_ai:
        summary += f" Last earlier AI point: {last_ai[:140]}."
    return summary


def _build_compaction_summary(events: list[dict[str, Any]], base_context: dict[str, Any]) -> dict[str, Any]:
    user_turns = [
        event["payload"].get("text", "")
        for event in events
        if event.get("type") in {"user_transcript_partial", "user_transcript_final"}
    ]
    ai_turns = [
        event["payload"].get("text", "")
        for event in events
        if event.get("type") == "llm_response"
    ]
    canvas_updates = [
        event
        for event in events
        if event.get("type") == "canvas_update"
    ]

    summary_text = (
        f"Compacted {len(events)} events. "
        f"User updates: {len(user_turns)}. "
        f"AI responses: {len(ai_turns)}. "
        f"Canvas updates: {len(canvas_updates)}."
    )

    return {
        "summary_text": summary_text,
        "state": base_context.get("state", ""),
        "problem": base_context.get("problem", {}),
        "user_turn_preview": [text for text in user_turns[-5:] if text],
        "ai_turn_preview": [text for text in ai_turns[-3:] if text],
        "canvas_update_count": len(canvas_updates),
    }
