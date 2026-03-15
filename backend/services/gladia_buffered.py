from __future__ import annotations

import os
import struct
from typing import Any

from services.gladia_prerecorded import GladiaError, transcribe_prerecorded


DEFAULT_SAMPLE_RATE = 16000


def pcm16_to_wav(pcm_bytes: bytes, sample_rate: int, channels: int = 1) -> bytes:
    if channels < 1:
        channels = 1
    bytes_per_sample = 2  # PCM 16-bit
    byte_rate = sample_rate * channels * bytes_per_sample
    block_align = channels * bytes_per_sample
    data_size = len(pcm_bytes)
    riff_size = 36 + data_size

    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        riff_size,
        b"WAVE",
        b"fmt ",
        16,
        1,
        channels,
        sample_rate,
        byte_rate,
        block_align,
        16,
        b"data",
        data_size,
    )
    return header + pcm_bytes


async def transcribe_buffered_pcm(pcm_bytes: bytes) -> dict[str, Any]:
    sample_rate = int(os.getenv("GLADIA_SAMPLE_RATE", str(DEFAULT_SAMPLE_RATE)))
    if not pcm_bytes:
        return {"text": ""}

    wav_bytes = pcm16_to_wav(pcm_bytes, sample_rate=sample_rate, channels=1)
    try:
        return await transcribe_prerecorded("utterance.wav", wav_bytes, "audio/wav")
    except GladiaError:
        raise
