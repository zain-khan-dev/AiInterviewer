from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv


class GeminiService:
    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        timeout_seconds: float = 45.0,
        log_file: str | None = None,
    ) -> None:
        load_dotenv()
        self.api_key = api_key or os.getenv("GEMINI_API_KEY", "")
        self.model = model or os.getenv("GEMINI_MODEL", "gemini-2.5-flash-lite")
        self.timeout_seconds = timeout_seconds
        self.log_file = log_file or os.getenv("LLM_LOG_FILE", "data/llm_logs.jsonl")

    async def complete(self, system_prompt: str, context: dict[str, Any]) -> str:
        if not self.api_key:
            print("[gemini] missing GEMINI_API_KEY")
            raise RuntimeError("Missing GEMINI_API_KEY")

        rendered_prompt = _render_prompt(system_prompt, context)
        print(
            f"[gemini] request model={self.model} prompt_chars={len(rendered_prompt)} "
            f"context_keys={list(context.keys())}"
        )
        payload = {
            "contents": [
                {
                    "parts": [
                        {
                            "text": rendered_prompt,
                        }
                    ]
                }
            ]
        }

        model_path = self.model
        if not model_path.startswith("models/"):
            model_path = f"models/{model_path}"
        url = f"https://generativelanguage.googleapis.com/v1beta/{model_path}:generateContent"
        headers = {"Content-Type": "application/json", "X-goog-api-key": self.api_key}

        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            response = await client.post(url, headers=headers, json=payload)
        print(f"[gemini] response status={response.status_code}")

        self._log_interaction(
            {
                "model": self.model,
                "request": {"context": context, "rendered_prompt": rendered_prompt},
                "response_status": response.status_code,
            }
        )

        if response.status_code != 200:
            raise RuntimeError(f"Gemini request failed with status {response.status_code}")

        data = response.json()
        text = _extract_text(data)
        print(f"[gemini] response text={text}")
        self._log_interaction({"model": self.model, "response_text": text})
        return text

    async def generate_scorecard(
        self,
        full_transcript: list[dict[str, Any]],
        canvas_history: list[dict[str, Any]],
    ) -> dict[str, Any]:
        prompt = (
            "Return strict JSON scorecard for this interview.\n\n"
            f"Transcript:\n{json.dumps(full_transcript, ensure_ascii=True)}\n\n"
            f"Canvas:\n{json.dumps(canvas_history, ensure_ascii=True)}"
        )
        text = await self.complete(system_prompt=prompt, context={})
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise RuntimeError("Gemini scorecard response was not valid JSON") from exc

    def _log_interaction(self, payload: dict[str, Any]) -> None:
        path = Path(self.log_file)
        if not path.is_absolute():
            backend_root = Path(__file__).resolve().parents[1]
            path = backend_root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(payload, ensure_ascii=True) + "\n")


def _extract_text(data: dict[str, Any]) -> str:
    try:
        return data["candidates"][0]["content"]["parts"][0]["text"].strip()
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("Unexpected Gemini response shape") from exc


def _render_prompt(template: str, context: dict[str, Any]) -> str:
    mapping = {
        "problem_title": context.get("problem", {}).get("title", ""),
        "state": context.get("state", ""),
        "rubric_focus": json.dumps(context.get("rubric_scores_so_far", {}), ensure_ascii=True),
        "transcript_window": json.dumps(context.get("transcript_window", []), ensure_ascii=True),
        "transcript_summary": context.get("transcript_summary", ""),
        "canvas_description": context.get("canvas_description", ""),
        "canvas_diff": context.get("canvas_diff", ""),
        "problem_prompt": json.dumps(context.get("problem_prompt", {}), ensure_ascii=True),
        "pending_user_turn": context.get("pending_user_turn", ""),
        "last_ai_utterance": context.get("last_ai_utterance", ""),
    }
    try:
        return template.format(**mapping)
    except (KeyError, ValueError):
        return template + "\n\nContext:\n" + json.dumps(context, ensure_ascii=True)
