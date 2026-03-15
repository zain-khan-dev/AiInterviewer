"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import Canvas, { type CanvasElementLite } from "../../../components/Canvas";
import { AudioCaptureController } from "../../../components/AudioCaptureController";
import { useWebSocket } from "../../../hooks/useWebSocket";

const CANVAS_DEBOUNCE_MS = 450;

function fingerprintCanvas(elements: CanvasElementLite[]): string {
  return elements
    .map((element) => {
      const id = typeof element.id === "string" ? element.id : "unknown";
      const version = typeof element.version === "number" ? element.version : 0;
      return `${id}:${version}`;
    })
    .sort()
    .join("|");
}

function formatPausedUntil(iso: string | null): string {
  if (!iso) return "Not paused";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "Not paused";
  if (date.getTime() < Date.now()) return "Not paused";
  return date.toLocaleTimeString();
}

export default function InterviewPage() {
  const params = useParams<{ session_id: string }>();
  const sessionId = params.session_id;
  const {
    isConnected,
    transcripts,
    error,
    quotaStatus,
    quotaExhausted,
    lastInvokeSkippedReason,
    sendJson,
  } = useWebSocket(sessionId);

  const canvasTimerRef = useRef<number | null>(null);
  const pendingCanvasRef = useRef<CanvasElementLite[]>([]);
  const lastCanvasFingerprintRef = useRef("");

  const sttMode = "browser";
  const [recordingRequested, setRecordingRequested] = useState(false);
  const [audioState, setAudioState] = useState<{ isRecording: boolean; isSpeaking: boolean; error: string | null }>({
    isRecording: false,
    isSpeaking: false,
    error: null,
  });

  useEffect(() => {
    if (!isConnected) return;
    sendJson({ type: "session_start", data: {} });
  }, [isConnected, sendJson]);

  useEffect(() => {
    return () => {
      if (canvasTimerRef.current !== null) {
        window.clearTimeout(canvasTimerRef.current);
      }
    };
  }, []);

  const onCanvasElementsChange = useCallback(
    (elements: CanvasElementLite[]) => {
      const nextFingerprint = fingerprintCanvas(elements);
      if (nextFingerprint === lastCanvasFingerprintRef.current) {
        return;
      }

      pendingCanvasRef.current = elements;
      if (canvasTimerRef.current !== null) {
        window.clearTimeout(canvasTimerRef.current);
      }

      canvasTimerRef.current = window.setTimeout(() => {
        const latest = pendingCanvasRef.current;
        const latestFingerprint = fingerprintCanvas(latest);
        if (latestFingerprint === lastCanvasFingerprintRef.current) {
          return;
        }

        lastCanvasFingerprintRef.current = latestFingerprint;
        sendJson({ type: "canvas_update", data: latest });
      }, CANVAS_DEBOUNCE_MS);
    },
    [sendJson],
  );

  const combinedTranscripts = useMemo(() => transcripts, [transcripts]);
  const isLowQuota = quotaStatus.insight_quota_remaining > 0 && quotaStatus.insight_quota_remaining <= 5;

  return (
    <main
      style={{
        minHeight: "100vh",
        display: "grid",
        gridTemplateRows: "64px 1fr 56px",
        background: "#eef2ff",
      }}
    >
      <header
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "0 20px",
          borderBottom: "1px solid #cbd5e1",
          background: "white",
        }}
      >
        <strong>AI Interviewer</strong>
        <span style={{ color: "#475569", fontSize: 14 }}>Session: {sessionId}</span>
      </header>

      <section
        style={{
          display: "grid",
          gridTemplateColumns: "2fr 1fr",
          gap: 12,
          padding: 12,
        }}
      >
        <div style={{ minHeight: 0 }}>
          <Canvas onElementsChange={onCanvasElementsChange} />
        </div>

        <aside
          style={{
            background: "white",
            border: "1px solid #cbd5e1",
            borderRadius: 12,
            padding: 12,
          }}
        >
          <h2 style={{ marginTop: 0, fontSize: 18 }}>Interview Panel</h2>
          <p style={{ color: "#475569", marginTop: 0 }}>
            WebSocket status: {isConnected ? "connected" : "disconnected"}
          </p>
          <p style={{ color: "#475569", marginTop: 0 }}>
            Mic state: {audioState.isRecording ? (audioState.isSpeaking ? "speaking" : "listening") : "idle"}
          </p>
          <p style={{ color: "#475569", marginTop: 0 }}>STT mode: {sttMode}</p>
          <p style={{ color: "#475569", marginTop: 0 }}>
            Insights: {quotaStatus.insight_quota_remaining}/{quotaStatus.insight_quota_total}
          </p>
          <p style={{ color: "#475569", marginTop: 0 }}>
            Grace clarification: {quotaStatus.grace_clarifications_remaining}
          </p>
          <p style={{ color: "#475569", marginTop: 0 }}>
            Auto paused until: {formatPausedUntil(quotaStatus.auto_insights_paused_until)}
          </p>

          {isLowQuota ? <p style={{ color: "#92400e" }}>Low quota warning: 5 or fewer insights left.</p> : null}
          {quotaExhausted ? (
            <p style={{ color: "#b91c1c" }}>Quota exhausted. Interview continues without AI assistance.</p>
          ) : null}
          {lastInvokeSkippedReason ? (
            <p style={{ color: "#475569" }}>Last skipped reason: {lastInvokeSkippedReason}</p>
          ) : null}
          {error ? <p style={{ color: "#b91c1c" }}>{error}</p> : null}
          {audioState.error ? <p style={{ color: "#b91c1c" }}>{audioState.error}</p> : null}

          <div style={{ display: "flex", gap: 8, marginTop: 8, flexWrap: "wrap" }}>
            <button
              onClick={() => setRecordingRequested(true)}
              disabled={audioState.isRecording}
              style={{
                padding: "8px 12px",
                borderRadius: 8,
                border: "1px solid #cbd5e1",
                background: audioState.isRecording ? "#e2e8f0" : "#0f172a",
                color: audioState.isRecording ? "#475569" : "white",
                cursor: audioState.isRecording ? "not-allowed" : "pointer",
              }}
            >
              Start Recording
            </button>
            <button
              onClick={() => {
                setRecordingRequested(false);
              }}
              disabled={!audioState.isRecording}
              style={{
                padding: "8px 12px",
                borderRadius: 8,
                border: "1px solid #cbd5e1",
                background: !audioState.isRecording ? "#e2e8f0" : "#f8fafc",
                cursor: !audioState.isRecording ? "not-allowed" : "pointer",
              }}
            >
              Stop Recording
            </button>
            <button
              onClick={() => {
                if (quotaStatus.grace_clarifications_remaining <= 0 && !quotaExhausted) {
                  const proceed = window.confirm("This clarification will use 1 insight. Continue?");
                  if (!proceed) return;
                }
                sendJson({ type: "clarification_request", data: {} });
              }}
              disabled={quotaExhausted}
              style={{
                padding: "8px 12px",
                borderRadius: 8,
                border: "1px solid #cbd5e1",
                background: quotaExhausted ? "#e2e8f0" : "#0ea5e9",
                color: quotaExhausted ? "#475569" : "white",
                cursor: quotaExhausted ? "not-allowed" : "pointer",
              }}
            >
              Clarify (uses 1 insight)
            </button>
            <button
              onClick={() => {
                sendJson({ type: "pause_auto_insights", data: { minutes: 5 } });
              }}
              style={{
                padding: "8px 12px",
                borderRadius: 8,
                border: "1px solid #cbd5e1",
                background: "#f8fafc",
                cursor: "pointer",
              }}
            >
              Pause Auto 5m
            </button>
            <button
              onClick={() => {
                sendJson({ type: "pause_auto_insights", data: { minutes: 10 } });
              }}
              style={{
                padding: "8px 12px",
                borderRadius: 8,
                border: "1px solid #cbd5e1",
                background: "#f8fafc",
                cursor: "pointer",
              }}
            >
              Pause Auto 10m
            </button>
          </div>

          <div style={{ marginTop: 12 }}>
            <strong style={{ fontSize: 14 }}>Transcript</strong>
            <div
              style={{
                marginTop: 6,
                maxHeight: 220,
                overflowY: "auto",
                border: "1px solid #e2e8f0",
                borderRadius: 8,
                padding: 8,
                background: "#f8fafc",
              }}
            >
              {combinedTranscripts.length === 0 ? (
                <p style={{ margin: 0, color: "#64748b", fontSize: 13 }}>
                  No transcript yet.
                </p>
              ) : (
                combinedTranscripts.map((entry, index) => (
                  <div
                    key={`${entry.role}-${entry.text}-${index}`}
                    style={{
                      display: "flex",
                      justifyContent: entry.role === "user" ? "flex-start" : "flex-end",
                      marginBottom: 6,
                    }}
                  >
                    <div
                      style={{
                        maxWidth: "80%",
                        padding: "6px 10px",
                        borderRadius: 10,
                        background: entry.role === "user" ? "#e2e8f0" : "#1e293b",
                        color: entry.role === "user" ? "#0f172a" : "white",
                        fontSize: 13,
                      }}
                    >
                      {entry.text}
                      {entry.role === "ai" ? (
                        <div style={{ marginTop: 4, fontSize: 11, opacity: 0.8 }}>
                          {entry.invocation_kind === "clarification"
                            ? "Clarification"
                            : entry.invocation_kind === "summary"
                              ? "Summary"
                              : "Auto insight"}
                        </div>
                      ) : null}
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </aside>
      </section>

      <AudioCaptureController
        mode="browser"
        isActive={recordingRequested}
        onChunk={(chunk) => {
          void chunk;
        }}
        onSilence={(durationMs) => {
          void durationMs;
        }}
        onTranscript={(text, isFinal) => {
          sendJson({ type: "browser_transcript", data: { text, is_final: isFinal } });
        }}
        onStateChange={(state) => {
          setAudioState(state);
        }}
      />

      <footer
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "0 20px",
          borderTop: "1px solid #cbd5e1",
          background: "white",
        }}
      >
        <span style={{ color: "#475569" }}>Guest Mode</span>
        <Link href="/" style={{ color: "#1d4ed8", fontWeight: 600 }}>
          End Interview
        </Link>
      </footer>
    </main>
  );
}
