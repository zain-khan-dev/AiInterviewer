from __future__ import annotations

import logging

from fastapi import APIRouter, File, HTTPException, UploadFile

from services.gladia_prerecorded import GladiaError, transcribe_prerecorded

router = APIRouter(tags=["gladia"])
logger = logging.getLogger("gladia")


@router.post("/gladia/transcribe")
async def gladia_transcribe(file: UploadFile = File(...)) -> dict:
    try:
        content = await file.read()
        result = await transcribe_prerecorded(file.filename or "audio.webm", content, file.content_type or "audio/webm")
        return result
    except GladiaError as exc:
        logger.exception("GladiaError during transcription: %s", exc)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("Unhandled error during Gladia transcription")
        raise HTTPException(status_code=500, detail="Gladia transcription failed") from exc
