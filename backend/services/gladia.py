from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Awaitable, Callable

from dotenv import load_dotenv
import httpx
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed


BACKEND_ENV_PATH = Path(__file__).resolve().parents[1] / ".env"
load_dotenv(BACKEND_ENV_PATH)

GLADIA_LIVE_INIT_URL = "https://api.gladia.io/v2/live"
DEFAULT_SAMPLE_RATE = 16000
DEBUG_GLADIA = os.getenv("DEBUG_GLADIA_LOGS", "0") == "1"

TranscriptCallback = Callable[[str, bool], Awaitable[None]]


class GladiaConnectionError(RuntimeError):
    pass


class GladiaSTTService:
    def __init__(self, api_key: str | None = None, init_url: str = GLADIA_LIVE_INIT_URL) -> None:
        self.api_key = (api_key or os.getenv("GLADIA_API_KEY", "")).strip()
        self.init_url = init_url
        self._ws = None
        self._ws_url: str | None = None
        self._listener_task: asyncio.Task | None = None
        self._callbacks: list[TranscriptCallback] = []

    async def connect(self) -> None:
        if not self.api_key:
            raise GladiaConnectionError("GLADIA_API_KEY is not set")

        sample_rate = int(os.getenv("GLADIA_SAMPLE_RATE", str(DEFAULT_SAMPLE_RATE)))
        if DEBUG_GLADIA:
            print(f"[gladia] invoking live init url={self.init_url} sample_rate={sample_rate}")

        try:
            headers = {"x-gladia-key": self.api_key, "Content-Type": "application/json"}
            payload = {
                "encoding": "wav/pcm",
                "bit_depth": 16,
                "sample_rate": sample_rate,
                "channels": 1,
                "language_config": {"languages": ["en"], "code_switching": False},
                "endpointing": 1.5,
                "maximum_duration_without_endpointing": 5,
                "messages_config": {
                    "receive_partial_transcripts": True,
                    "receive_final_transcripts": True,
                    "receive_speech_events": True,
                    "receive_acknowledgments": True,
                    "receive_errors": True,
                    "receive_lifecycle_events": True,
                },
            }
            async with httpx.AsyncClient(timeout=20) as client:
                response = await client.post(self.init_url, headers=headers, json=payload)
                response.raise_for_status()
                data = response.json()
            if DEBUG_GLADIA:
                print(f"[gladia] live init response keys={list(data.keys())}")
            ws_url = data.get("url")
            if not ws_url:
                raise GladiaConnectionError("Gladia init did not return websocket url")
            self._ws_url = ws_url
            if DEBUG_GLADIA:
                print(f"[gladia] connecting websocket url={ws_url}")
            self._ws = await connect(ws_url, open_timeout=20, close_timeout=5)
            if DEBUG_GLADIA:
                print("[gladia] websocket connected")
        except Exception as exc:  # noqa: BLE001
            raise GladiaConnectionError("Failed to connect to Gladia realtime websocket") from exc

        self._listener_task = asyncio.create_task(self._listen())

    async def send_audio(self, chunk: bytes) -> None:
        if not self._ws:
            raise GladiaConnectionError("Gladia websocket is not connected")
        try:
            await self._ws.send(chunk)
        except ConnectionClosed as exc:
            raise GladiaConnectionError("Gladia websocket closed while sending audio") from exc

    async def on_transcript(self, callback: TranscriptCallback) -> None:
        self._callbacks.append(callback)

    async def disconnect(self) -> None:
        if self._listener_task:
            self._listener_task.cancel()
            try:
                await self._listener_task
            except asyncio.CancelledError:
                pass
            self._listener_task = None

        if self._ws:
            try:
                await self._safe_send_json({"type": "stop_recording"})
                await self._ws.close()
            finally:
                self._ws = None

    async def _listen(self) -> None:
        if not self._ws:
            return
        try:
            async for raw in self._ws:
                if isinstance(raw, (bytes, bytearray)):
                    continue
                try:
                    payload = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                text, is_final = _extract_transcript(payload)
                if not text:
                    if _should_log_payload(payload):
                        print(f"[gladia] payload: {payload}")
                    continue
                snippet = text if len(text) <= 200 else f"{text[:200]}..."
                print(f"[gladia] transcript final={is_final} chars={len(text)} text='{snippet}'")
                for callback in self._callbacks:
                    await callback(text, is_final)
        except asyncio.CancelledError:
            raise
        except ConnectionClosed:
            return

    async def _safe_send_json(self, payload: dict) -> None:
        if not self._ws:
            return
        await self._ws.send(json.dumps(payload))


def _extract_transcript(payload: dict) -> tuple[str, bool]:
    candidates = [
        payload.get("data", {}).get("utterance", {}).get("text")
        if isinstance(payload.get("data"), dict)
        else None,
        payload.get("transcription"),
        payload.get("text"),
        payload.get("data", {}).get("transcription") if isinstance(payload.get("data"), dict) else None,
        payload.get("data", {}).get("text") if isinstance(payload.get("data"), dict) else None,
        payload.get("result", {}).get("transcription", {}).get("text")
        if isinstance(payload.get("result"), dict)
        else None,
    ]

    text = ""
    for candidate in candidates:
        if isinstance(candidate, str) and candidate.strip():
            text = candidate.strip()
            break

    if not text:
        return "", False

    is_final = False
    if isinstance(payload.get("is_final"), bool):
        is_final = payload["is_final"]
    elif isinstance(payload.get("final"), bool):
        is_final = payload["final"]
    elif isinstance(payload.get("data"), dict) and isinstance(payload["data"].get("is_final"), bool):
        is_final = payload["data"]["is_final"]
    elif (
        isinstance(payload.get("data"), dict)
        and isinstance(payload["data"].get("utterance"), dict)
        and isinstance(payload["data"]["utterance"].get("is_final"), bool)
    ):
        is_final = payload["data"]["utterance"]["is_final"]
    elif isinstance(payload.get("type"), str):
        is_final = payload["type"].lower() in {"final", "final_transcript", "transcript_final"}

    return text, is_final


def _should_log_payload(payload: dict) -> bool:
    if not isinstance(payload, dict):
        return False
    if payload.get("error") or payload.get("message"):
        return True
    if isinstance(payload.get("type"), str) and payload.get("type").lower() in {"error", "warning"}:
        return True
    if isinstance(payload.get("event"), str) and payload.get("event").lower() in {"error", "warning"}:
        return True
    return False
