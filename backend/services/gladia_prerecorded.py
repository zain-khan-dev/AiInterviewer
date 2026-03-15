from __future__ import annotations

import asyncio
import os
from typing import Any

import httpx
from dotenv import load_dotenv
from pathlib import Path


BACKEND_ENV_PATH = Path(__file__).resolve().parents[1] / ".env"
load_dotenv(BACKEND_ENV_PATH)

UPLOAD_URL = "https://api.gladia.io/v2/upload"
PRERECORDED_URL = "https://api.gladia.io/v2/pre-recorded"


class GladiaError(RuntimeError):
    pass


def _get_api_key() -> str:
    api_key = os.getenv("GLADIA_API_KEY", "").strip()
    if not api_key:
        raise GladiaError("GLADIA_API_KEY is not set")
    return api_key


def _extract_transcript(payload: dict[str, Any]) -> str:
    candidates = [
        ("result", "transcription", "full_transcript"),
        ("result", "transcription", "text"),
        ("result", "text"),
        ("transcription", "text"),
        ("text",),
    ]

    for path in candidates:
        node: Any = payload
        ok = True
        for key in path:
            if isinstance(node, dict) and key in node:
                node = node[key]
            else:
                ok = False
                break
        if ok and isinstance(node, str):
            return node
    return ""


async def upload_audio_bytes(filename: str, content: bytes, content_type: str) -> dict[str, Any]:
    api_key = _get_api_key()
    print(f"[gladia] upload url: {UPLOAD_URL}")
    print(f"[gladia] api key present: {'yes' if api_key else 'no'}")
    print(f"[gladia] upload start filename={filename} bytes={len(content)} content_type={content_type}")
    headers = {"x-gladia-key": api_key}

    async with httpx.AsyncClient(timeout=120) as client:
        response = await client.post(
            UPLOAD_URL,
            headers=headers,
            files={"audio": (filename, content, content_type)},
        )
    print(f"[gladia] upload response status={response.status_code}")
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError:
        www_auth = response.headers.get("WWW-Authenticate")
        print(f"[gladia] upload status={response.status_code} www-authenticate={www_auth}")
        print(f"[gladia] response body={response.text}")
        raise
    payload = response.json()
    print(f"[gladia] upload response keys={list(payload.keys())}")
    print(f"[gladia] upload audio_url present={'yes' if payload.get('audio_url') else 'no'}")
    return payload


async def initiate_prerecorded(
    audio_url: str,
    *,
    max_retries: int = 3,
    base_backoff_seconds: float = 2.0,
) -> dict[str, Any]:
    api_key = _get_api_key()
    print(f"[gladia] pre-recorded init url={PRERECORDED_URL}")
    print(f"[gladia] pre-recorded audio_url={audio_url}")
    headers = {
        "x-gladia-key": api_key,
        "Content-Type": "application/json",
    }
    payload = {
        "audio_url": audio_url,
        "language_config": {
            "languages": ["en"],
            "code_switching": False,
        },
    }

    async with httpx.AsyncClient(timeout=120) as client:
        attempt = 0
        while True:
            response = await client.post(PRERECORDED_URL, headers=headers, json=payload)
            print(f"[gladia] pre-recorded init response status={response.status_code}")
            if response.status_code == 429:
                retry_after = response.headers.get("Retry-After")
                wait_seconds = base_backoff_seconds * (2**attempt)
                if retry_after:
                    try:
                        wait_seconds = float(retry_after)
                    except ValueError:
                        pass
                print(
                    f"[gladia] pre-recorded init rate limited retry_after={retry_after} wait_seconds={wait_seconds:.1f}"
                )
                attempt += 1
                if attempt > max_retries:
                    print(f"[gladia] pre-recorded init response body={response.text}")
                    response.raise_for_status()
                await asyncio.sleep(wait_seconds)
                continue
            if response.status_code >= 400:
                print(f"[gladia] pre-recorded init response body={response.text}")
            response.raise_for_status()
            init_payload = response.json()
            print(f"[gladia] pre-recorded init response keys={list(init_payload.keys())}")
            print(f"[gladia] pre-recorded result_url present={'yes' if init_payload.get('result_url') else 'no'}")
            return init_payload


async def poll_result(result_url: str, *, max_wait_seconds: int = 60) -> dict[str, Any]:
    api_key = _get_api_key()
    headers = {"x-gladia-key": api_key}
    print(f"[gladia] poll result url={result_url}")

    async with httpx.AsyncClient(timeout=120) as client:
        deadline = asyncio.get_event_loop().time() + max_wait_seconds
        while True:
            response = await client.get(result_url, headers=headers)
            response.raise_for_status()
            payload = response.json()
            status = payload.get("status")
            print(f"[gladia] poll status={status}")
            if status in {"done", "error"}:
                return payload
            if asyncio.get_event_loop().time() >= deadline:
                raise GladiaError("Timed out waiting for transcription result")
            await asyncio.sleep(2)


async def transcribe_prerecorded(filename: str, content: bytes, content_type: str) -> dict[str, Any]:
    upload = await upload_audio_bytes(filename, content, content_type)
    audio_url = upload.get("audio_url")
    if not audio_url:
        raise GladiaError("Upload did not return audio_url")

    init_payload = await initiate_prerecorded(audio_url)
    result_url = init_payload.get("result_url")
    if not result_url:
        raise GladiaError("Pre-recorded init did not return result_url")

    result_payload = await poll_result(result_url)
    transcript = _extract_transcript(result_payload)
    return {
        "text": transcript,
        "upload": upload,
        "init": init_payload,
        "result": result_payload,
    }
