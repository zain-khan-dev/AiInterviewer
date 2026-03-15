"use client";

import { useEffect } from "react";

import { BrowserAudioCapture, type AudioState, type TranscriptHandler } from "./BrowserAudioCapture";
export type AudioChunkHandler = (base64Chunk: string) => void;
export type SilenceHandler = (durationMs: number) => void;

type AudioCaptureControllerProps = {
  mode: "browser" | "buffered";
  isActive: boolean;
  minSpeechMs?: number;
  onChunk?: AudioChunkHandler;
  onSilence?: SilenceHandler;
  onTranscript?: TranscriptHandler;
  onStateChange: (state: AudioState) => void;
};

export function AudioCaptureController({
  mode,
  isActive,
  minSpeechMs,
  onChunk,
  onSilence,
  onTranscript,
  onStateChange,
}: AudioCaptureControllerProps) {
  useEffect(() => {
    if (mode === "browser") return;
    onStateChange({
      isRecording: false,
      isSpeaking: false,
      error: "Buffered STT is disabled in this build. Use browser STT.",
    });
  }, [mode, onStateChange]);

  if (mode === "browser") {
    return (
      <BrowserAudioCapture isActive={isActive} onTranscript={onTranscript} onStateChange={onStateChange} />
    );
  }
  return null;
}
