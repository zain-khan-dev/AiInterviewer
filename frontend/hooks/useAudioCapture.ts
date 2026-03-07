"use client";

import { useCallback, useRef, useState } from "react";

export type AudioChunkHandler = (base64Chunk: string) => void;

export function useAudioCapture(onChunk: AudioChunkHandler) {
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const [isRecording, setIsRecording] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const startRecording = useCallback(async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream, { mimeType: "audio/webm" });
      recorderRef.current = recorder;

      recorder.ondataavailable = async (event) => {
        if (!event.data || event.data.size === 0) return;
        chunksRef.current.push(event.data);
        const buffer = await event.data.arrayBuffer();
        const bytes = new Uint8Array(buffer);
        let binary = "";
        for (let i = 0; i < bytes.length; i += 1) {
          binary += String.fromCharCode(bytes[i]);
        }
        const base64 = btoa(binary);
        onChunk(base64);
      };

      recorder.onstop = () => {
        stream.getTracks().forEach((track) => track.stop());
      };

      chunksRef.current = [];
      recorder.start(500);
      setIsRecording(true);
      setError(null);
    } catch (err) {
      setError("Microphone access failed");
    }
  }, [onChunk]);

  const stopRecording = useCallback((): Blob | null => {
    if (recorderRef.current && recorderRef.current.state !== "inactive") {
      recorderRef.current.stop();
    }
    setIsRecording(false);
    if (chunksRef.current.length === 0) return null;
    return new Blob(chunksRef.current, { type: "audio/webm" });
  }, []);

  return { isRecording, error, startRecording, stopRecording };
}
