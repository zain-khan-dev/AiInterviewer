from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv


load_dotenv()


GLADIA_UPLOAD_URL = "https://api.gladia.io/v2/upload"


def _get_api_key() -> str:
    api_key = os.getenv("GLADIA_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GLADIA_API_KEY is not set")
    return api_key


def upload_audio(file_path: str) -> dict[str, Any]:
    api_key = _get_api_key()
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"Audio file not found: {file_path}")

    headers = {"x-gladia-key": api_key}
    with path.open("rb") as audio_file:
        files = {"audio": (path.name, audio_file, "audio/wav")}
        response = httpx.post(GLADIA_UPLOAD_URL, headers=headers, files=files, timeout=60)

    response.raise_for_status()
    return response.json()


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Upload audio to Gladia (v2 upload)")
    parser.add_argument("audio_path", help="Path to audio file (wav preferred)")
    args = parser.parse_args()

    result = upload_audio(args.audio_path)
    print(result)


if __name__ == "__main__":
    main()
