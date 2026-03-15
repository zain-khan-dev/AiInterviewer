from __future__ import annotations

import asyncio
import os
import tempfile
from typing import Any


_MODEL_LOCK = asyncio.Lock()
_MODEL = None


async def transcribe_parakeet_local(wav_bytes: bytes) -> dict[str, Any]:
    if not wav_bytes:
        return {"text": ""}

    global _MODEL
    async with _MODEL_LOCK:
        if _MODEL is None:
            try:
                import nemo.collections.asr as nemo_asr  # type: ignore
                import torch  # type: ignore
            except Exception as exc:  # noqa: BLE001
                raise RuntimeError(
                    "NeMo ASR is not installed. Install with: pip install -U nemo_toolkit['asr']"
                ) from exc

            model_name = os.getenv("PARAKEET_MODEL", "nvidia/parakeet-tdt-0.6b-v2")
            _MODEL = nemo_asr.models.ASRModel.from_pretrained(model_name=model_name)

            device = os.getenv("PARAKEET_DEVICE", "auto")
            if device == "cuda" or (device == "auto" and torch.cuda.is_available()):
                _MODEL = _MODEL.to("cuda")
            else:
                _MODEL = _MODEL.to("cpu")

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=True) as tmp:
        tmp.write(wav_bytes)
        tmp.flush()
        output = _MODEL.transcribe([tmp.name])
    try:
        return {"text": output[0].text}
    except Exception:
        return {"text": ""}
