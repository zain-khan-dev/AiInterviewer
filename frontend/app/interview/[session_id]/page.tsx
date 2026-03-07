"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import Canvas from "../../../components/Canvas";
import { useAudioCapture } from "../../../hooks/useAudioCapture";
import { useWebSocket } from "../../../hooks/useWebSocket";
import { transcribeWithGladia } from "../../../lib/gladia";

export default function InterviewPage() {
  const params = useParams<{ session_id: string }>();
  const sessionId = params.session_id;
  const { isConnected, transcripts, error, sendJson, sendMessage } = useWebSocket(sessionId);
  const { isRecording, error: audioError, startRecording, stopRecording } = useAudioCapture(
    (chunk) => {
      sendJson({ type: "audio_chunk", data: chunk });
    },
  );
  const [isTranscribing, setIsTranscribing] = useState(false);
  const [transcriptionError, setTranscriptionError] = useState<string | null>(null);
  const [localTranscripts, setLocalTranscripts] = useState<string[]>([]);
  const combinedTranscripts = [
    ...transcripts.map((entry) => entry.data.text),
    ...localTranscripts,
  ];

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
          <Canvas />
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
          {error ? <p style={{ color: "#b91c1c" }}>{error}</p> : null}
          {audioError ? <p style={{ color: "#b91c1c" }}>{audioError}</p> : null}
          {transcriptionError ? <p style={{ color: "#b91c1c" }}>{transcriptionError}</p> : null}
          <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
            <button
              onClick={() => startRecording()}
              disabled={isRecording}
              style={{
                padding: "8px 12px",
                borderRadius: 8,
                border: "1px solid #cbd5e1",
                background: isRecording ? "#e2e8f0" : "#0f172a",
                color: isRecording ? "#475569" : "white",
                cursor: isRecording ? "not-allowed" : "pointer",
              }}
            >
              Start Recording
            </button>
            <button
              onClick={() => {
                const blob = stopRecording();
                sendJson({ type: "audio_end" });
                if (!blob) return;
                setIsTranscribing(true);
                setTranscriptionError(null);
                transcribeWithGladia(blob)
                  .then((result) => {
                    if (result.text) {
                      setLocalTranscripts((prev) => [...prev, result.text]);
                    }
                  })
                  .catch(() => setTranscriptionError("Gladia transcription failed"))
                  .finally(() => setIsTranscribing(false));
              }}
              disabled={!isRecording}
              style={{
                padding: "8px 12px",
                borderRadius: 8,
                border: "1px solid #cbd5e1",
                background: !isRecording ? "#e2e8f0" : "#f8fafc",
                cursor: !isRecording ? "not-allowed" : "pointer",
              }}
            >
              {isTranscribing ? "Transcribing..." : "Stop Recording"}
            </button>
          </div>
          <button
            onClick={() => sendMessage("hello from client")}
            style={{
              marginTop: 8,
              padding: "8px 12px",
              borderRadius: 8,
              border: "1px solid #cbd5e1",
              background: "#f8fafc",
              cursor: "pointer",
            }}
          >
            Send Test Message
          </button>
          <div style={{ marginTop: 12 }}>
            <strong style={{ fontSize: 14 }}>Transcript</strong>
            <div
              style={{
                marginTop: 6,
                maxHeight: 160,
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
                combinedTranscripts.map((text, index) => (
                  <div
                    key={`${text}-${index}`}
                    style={{
                      display: "flex",
                      justifyContent: index % 2 === 0 ? "flex-start" : "flex-end",
                      marginBottom: 6,
                    }}
                  >
                    <div
                      style={{
                        maxWidth: "80%",
                        padding: "6px 10px",
                        borderRadius: 10,
                        background: index % 2 === 0 ? "#e2e8f0" : "#1e293b",
                        color: index % 2 === 0 ? "#0f172a" : "white",
                        fontSize: 13,
                      }}
                    >
                      {text}
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </aside>
      </section>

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
