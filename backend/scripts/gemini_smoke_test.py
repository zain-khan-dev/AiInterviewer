from __future__ import annotations

import os
import sys

import httpx
from dotenv import load_dotenv


URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent"


def main() -> int:
    load_dotenv()
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        print("Missing GEMINI_API_KEY in environment/.env")
        return 1

    payload = {
        "contents": [
            {
                "parts": [
                    {
                        "text": "Explain how AI works in a few words",
                    }
                ]
            }
        ]
    }

    headers = {"Content-Type": "application/json", "X-goog-api-key": api_key}

    try:
        with httpx.Client(timeout=30) as client:
            response = client.post(URL, json=payload, headers=headers)
    except Exception as exc:
        print(f"Request failed: {exc}")
        return 1

    print(f"HTTP {response.status_code}")
    if response.status_code != 200:
        print(response.text)
        return 1

    data = response.json()
    try:
        text = data["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, TypeError):
        print("Unexpected response shape:")
        print(data)
        return 1

    print("Model output:")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
