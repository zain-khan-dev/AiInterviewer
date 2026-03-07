from __future__ import annotations

import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

router = APIRouter(tags=["ws"])


@router.websocket("/ws/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str) -> None:
    await websocket.accept()
    chunk_count = 0
    print(f"[ws] connected session_id={session_id}")

    try:
        while True:
            raw = await websocket.receive_text()
            print(f"[ws] raw message len={len(raw)} session_id={session_id}")
            try:
                message = json.loads(raw)
            except json.JSONDecodeError:
                print(f"[ws] non-json message: {raw}")
                await websocket.send_json(
                    {
                        "type": "echo",
                        "data": {
                            "session_id": session_id,
                            "message": raw,
                        },
                    }
                )
                continue

            msg_type = message.get("type")
            if msg_type == "audio_chunk":
                chunk_count += 1
                payload = message.get("data", "")
                size = len(payload) if isinstance(payload, str) else 0
                print(f"[ws] audio_chunk #{chunk_count} size={size}")
                await websocket.send_json(
                    {
                        "type": "transcript",
                        "data": {
                            "text": f"chunk {chunk_count}: received {size} bytes",
                            "is_final": False,
                        },
                    }
                )
                continue

            if msg_type == "audio_end":
                print(f"[ws] audio_end session_id={session_id}")
                await websocket.send_json(
                    {
                        "type": "transcript",
                        "data": {
                            "text": "final transcript placeholder",
                            "is_final": True,
                        },
                    }
                )
                continue

            await websocket.send_json(
                {
                    "type": "echo",
                    "data": {
                        "session_id": session_id,
                        "message": message,
                    },
                }
            )
    except WebSocketDisconnect:
        print(f"[ws] disconnected session_id={session_id}")
        return
