"use client";

import { useCallback, useEffect, useRef, useState } from "react";

const WS_BASE_URL = process.env.NEXT_PUBLIC_WS_URL ?? "ws://localhost:8000/ws";

export type WSMessage = {
  type: string;
  data?: unknown;
};

export type TranscriptEntry = {
  role: "user" | "ai";
  text: string;
  is_final?: boolean;
  invocation_kind?: "auto" | "clarification" | "summary";
};

export type QuotaStatus = {
  session_id?: string;
  duration_minutes: number;
  insight_quota_total: number;
  insight_quota_remaining: number;
  reserved_summary_calls: number;
  grace_clarifications_remaining: number;
  auto_insights_paused_until: string | null;
};

const DEFAULT_QUOTA_STATUS: QuotaStatus = {
  duration_minutes: 45,
  insight_quota_total: 30,
  insight_quota_remaining: 30,
  reserved_summary_calls: 1,
  grace_clarifications_remaining: 1,
  auto_insights_paused_until: null,
};

export function useWebSocket(sessionId: string | undefined) {
  const socketRef = useRef<WebSocket | null>(null);
  const [isConnected, setIsConnected] = useState(false);
  const [lastMessage, setLastMessage] = useState<WSMessage | null>(null);
  const [transcripts, setTranscripts] = useState<TranscriptEntry[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [quotaStatus, setQuotaStatus] = useState<QuotaStatus>(DEFAULT_QUOTA_STATUS);
  const [quotaExhausted, setQuotaExhausted] = useState(false);
  const [lastInvokeSkippedReason, setLastInvokeSkippedReason] = useState<string | null>(null);

  useEffect(() => {
    if (!sessionId) return;

    const socket = new WebSocket(`${WS_BASE_URL}/${sessionId}`);
    socketRef.current = socket;

    socket.onopen = () => {
      setIsConnected(true);
      setError(null);
      setQuotaExhausted(false);
    };

    socket.onmessage = (event) => {
      try {
        const payload = JSON.parse(event.data) as WSMessage;
        setLastMessage(payload);

        if (payload.type === "transcript" && payload.data && typeof payload.data === "object") {
          const text = (payload.data as { text?: unknown }).text;
          const isFinal = (payload.data as { is_final?: unknown }).is_final;
          if (typeof text === "string" && isFinal === true) {
            setTranscripts((prev) => [
              ...prev,
              {
                role: "user",
                text,
                is_final: typeof isFinal === "boolean" ? isFinal : false,
              },
            ]);
          }
        }

        if (payload.type === "ai_text" && payload.data && typeof payload.data === "object") {
          const text = (payload.data as { text?: unknown }).text;
          const invocationKind = (payload.data as { invocation_kind?: unknown }).invocation_kind;
          if (typeof text === "string" && text.trim()) {
            setTranscripts((prev) => [
              ...prev,
              {
                role: "ai",
                text: text.trim(),
                invocation_kind:
                  invocationKind === "auto" || invocationKind === "clarification" || invocationKind === "summary"
                    ? invocationKind
                    : "auto",
              },
            ]);
          }
        }

        if (payload.type === "quota_status" && payload.data && typeof payload.data === "object") {
          setQuotaStatus((prev) => ({
            ...prev,
            ...(payload.data as Partial<QuotaStatus>),
          }));
          const remaining = (payload.data as { insight_quota_remaining?: unknown }).insight_quota_remaining;
          if (typeof remaining === "number") {
            setQuotaExhausted(remaining <= 0);
          }
        }

        if (payload.type === "quota_exhausted") {
          setQuotaExhausted(true);
        }

        if (payload.type === "invoke_skipped" && payload.data && typeof payload.data === "object") {
          const blockedBy = (payload.data as { blocked_by?: unknown }).blocked_by;
          if (typeof blockedBy === "string") {
            setLastInvokeSkippedReason(blockedBy);
          }
        }

        if (payload.type === "error" && payload.data && typeof payload.data === "object") {
          const message = (payload.data as { message?: unknown }).message;
          if (typeof message === "string") {
            setError(message);
          }
        }
      } catch {
        setError("Failed to parse WS message");
      }
    };

    socket.onerror = () => {
      setError("WebSocket error");
    };

    socket.onclose = () => {
      setIsConnected(false);
    };

    return () => {
      socket.close();
    };
  }, [sessionId]);

  const sendJson = useCallback((message: WSMessage) => {
    if (!socketRef.current || socketRef.current.readyState !== WebSocket.OPEN) return;
    socketRef.current.send(JSON.stringify(message));
  }, []);

  return {
    isConnected,
    lastMessage,
    transcripts,
    error,
    quotaStatus,
    quotaExhausted,
    lastInvokeSkippedReason,
    sendJson,
  };
}
