"use client";

import { useEffect, useRef } from "react";

export type TranscriptHandler = (text: string, isFinal: boolean) => void;
export type AudioState = {
  isRecording: boolean;
  isSpeaking: boolean;
  error: string | null;
};

type SpeechRecognitionCtor = new () => any;

type BrowserAudioCaptureProps = {
  isActive: boolean;
  onTranscript?: TranscriptHandler;
  onStateChange: (state: AudioState) => void;
};

export function BrowserAudioCapture({ isActive, onTranscript, onStateChange }: BrowserAudioCaptureProps) {
  const recognitionRef = useRef<any | null>(null);
  const restartRef = useRef(false);

  useEffect(() => {
    if (typeof window === "undefined") return;

    const SpeechRecognitionCtor = (window.SpeechRecognition ||
      (window as typeof window & { webkitSpeechRecognition?: SpeechRecognitionCtor }).webkitSpeechRecognition) as
      | SpeechRecognitionCtor
      | undefined;
    if (!SpeechRecognitionCtor) {
      onStateChange({
        isRecording: false,
        isSpeaking: false,
        error: "Browser speech recognition is not supported in this browser.",
      });
      return;
    }

    const recognition = new SpeechRecognitionCtor();
    recognition.continuous = true;
    recognition.interimResults = true;
    recognition.lang = "en-US";

    recognition.onstart = () => {
      onStateChange({ isRecording: true, isSpeaking: false, error: null });
    };

    recognition.onerror = (event: any) => {
      onStateChange({
        isRecording: false,
        isSpeaking: false,
        error: event?.error ? `Speech recognition error: ${event.error}` : "Speech recognition error",
      });
    };

    recognition.onresult = (event: any) => {
      let lastIsFinal = false;
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const result = event.results[i];
        const transcript = result[0]?.transcript ?? "";
        if (transcript.trim()) {
          const isFinal = result.isFinal;
          onTranscript?.(transcript, isFinal);
          lastIsFinal = isFinal;
        }
      }
      onStateChange({ isRecording: true, isSpeaking: !lastIsFinal, error: null });
    };

    recognition.onend = () => {
      if (restartRef.current) {
        recognition.start();
        return;
      }
      onStateChange({ isRecording: false, isSpeaking: false, error: null });
    };

    recognitionRef.current = recognition;
    return () => {
      restartRef.current = false;
      recognition.stop();
    };
  }, [onStateChange, onTranscript]);

  useEffect(() => {
    const recognition = recognitionRef.current;
    if (!recognition) return;
    if (isActive) {
      restartRef.current = true;
      recognition.start();
    } else {
      restartRef.current = false;
      recognition.stop();
    }
  }, [isActive]);

  return null;
}
