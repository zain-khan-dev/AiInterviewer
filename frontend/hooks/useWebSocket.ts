"use client";

import { useCallback, useEffect, useRef, useState } from "react";

const WS_BASE_URL = process.env.NEXT_PUBLIC_WS_URL ?? "ws://localhost:8000/ws";

export type TranscriptMessage = {
  type: "transcript";
  data: {
    text: string;
    is_final: boolean;
  };
};

export type EchoMessage = {
  type: "echo";
  data: {
    session_id: string;
    message: unknown;
  };
};

export type WSMessage = TranscriptMessage | EchoMessage;

export function useWebSocket(sessionId: string | undefined) {
  const socketRef = useRef<WebSocket | null>(null);
  const [isConnected, setIsConnected] = useState(false);
  const [lastMessage, setLastMessage] = useState<WSMessage | null>(null);
  const [transcripts, setTranscripts] = useState<TranscriptMessage[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!sessionId) return;

    const socket = new WebSocket(`${WS_BASE_URL}/${sessionId}`);
    socketRef.current = socket;

    socket.onopen = () => {
      setIsConnected(true);
      setError(null);
      socket.send(JSON.stringify({ type: "ping", data: "hello" }));
    };

    socket.onmessage = (event) => {
      try {
        const payload = JSON.parse(event.data) as WSMessage;
        setLastMessage(payload);
        if (payload.type === "transcript") {
          setTranscripts((prev) => [...prev, payload]);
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

  const sendJson = useCallback((message: unknown) => {
    if (!socketRef.current || socketRef.current.readyState !== WebSocket.OPEN) return;
    socketRef.current.send(JSON.stringify(message));
  }, []);

  const sendMessage = useCallback((message: string) => {
    if (!socketRef.current || socketRef.current.readyState !== WebSocket.OPEN) return;
    socketRef.current.send(message);
  }, []);

  return { isConnected, lastMessage, transcripts, error, sendJson, sendMessage };
}
