"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Mic,
  MicOff,
  Pause,
  HelpCircle,
  Wifi,
  WifiOff,
  Sparkles,
  AlertTriangle,
  AlertCircle,
  Volume2,
  LogOut,
  Activity,
  Timer,
} from "lucide-react";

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

function formatTime(seconds: number): string {
  const hrs = Math.floor(seconds / 3600);
  const mins = Math.floor((seconds % 3600) / 60);
  const secs = seconds % 60;
  if (hrs > 0) {
    return `${hrs}:${mins.toString().padStart(2, "0")}:${secs.toString().padStart(2, "0")}`;
  }
  return `${mins}:${secs.toString().padStart(2, "0")}`;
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
  const [elapsedSeconds, setElapsedSeconds] = useState(0);

  const sttMode = "browser";
  const [recordingRequested, setRecordingRequested] = useState(false);
  const [audioState, setAudioState] = useState<{
    isRecording: boolean;
    isSpeaking: boolean;
    error: string | null;
  }>({
    isRecording: false,
    isSpeaking: false,
    error: null,
  });

  // Timer effect
  useEffect(() => {
    const interval = setInterval(() => {
      setElapsedSeconds((prev) => prev + 1);
    }, 1000);

    return () => clearInterval(interval);
  }, []);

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
  const isLowQuota =
    quotaStatus.insight_quota_remaining > 0 &&
    quotaStatus.insight_quota_remaining <= 5;

  const quotaPercentage = useMemo(() => {
    if (quotaStatus.insight_quota_total === 0) return 0;
    return (
      (quotaStatus.insight_quota_remaining / quotaStatus.insight_quota_total) *
      100
    );
  }, [quotaStatus.insight_quota_remaining, quotaStatus.insight_quota_total]);

  return (
    <main className="min-h-screen bg-slate-100 flex flex-col">
      {/* Header */}
      <header className="bg-white border-b border-slate-200 px-6 py-3 flex items-center justify-between flex-shrink-0">
        <div className="flex items-center gap-4">
          <Link
            href="/"
            className="flex items-center gap-2 text-slate-600 hover:text-slate-900 transition-colors cursor-pointer"
          >
            <LogOut className="w-4 h-4" />
            <span className="text-sm font-medium">Exit</span>
          </Link>
          <div className="w-px h-6 bg-slate-200" />
          <div className="flex items-center gap-2">
            <Activity className="w-4 h-4 text-blue-600" />
            <span className="font-semibold text-slate-900">Interview Session</span>
          </div>
        </div>

        <div className="flex items-center gap-6">
          {/* Timer */}
          <div className="flex items-center gap-2 bg-slate-100 px-3 py-1.5 rounded-lg">
            <Timer className="w-4 h-4 text-slate-600" />
            <span className="font-mono font-medium text-slate-900">
              {formatTime(elapsedSeconds)}
            </span>
          </div>

          {/* Connection Status */}
          <div className="flex items-center gap-2">
            {isConnected ? (
              <>
                <span className="w-2 h-2 bg-emerald-500 rounded-full animate-pulse" />
                <span className="text-sm text-slate-600">Connected</span>
              </>
            ) : (
              <>
                <span className="w-2 h-2 bg-red-500 rounded-full" />
                <span className="text-sm text-red-600">Disconnected</span>
              </>
            )}
          </div>

          {/* Recording Status */}
          <div className="flex items-center gap-2">
            {audioState.isRecording ? (
              <>
                <span className="w-2 h-2 bg-red-500 rounded-full animate-pulse" />
                <span className="text-sm text-slate-600">
                  {audioState.isSpeaking ? "Speaking..." : "Listening"}
                </span>
              </>
            ) : (
              <>
                <MicOff className="w-4 h-4 text-slate-400" />
                <span className="text-sm text-slate-400">Idle</span>
              </>
            )}
          </div>
        </div>
      </header>

      {/* Main Content */}
      <section className="flex-1 grid grid-cols-3 gap-4 p-4 min-h-0">
        {/* Canvas Area */}
        <div className="col-span-2 min-h-0">
          <Canvas onElementsChange={onCanvasElementsChange} />
        </div>

        {/* Sidebar */}
        <aside className="flex flex-col gap-4 overflow-hidden">
          {/* Status Card */}
          <div className="bg-white rounded-xl border border-slate-200 p-4">
            <h3 className="font-semibold text-slate-900 mb-3 flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-blue-600" />
              Session Status
            </h3>

            <div className="space-y-3">
              {/* Quota Meter */}
              <div>
                <div className="flex items-center justify-between text-sm mb-1">
                  <span className="text-slate-600">AI Insights</span>
                  <span
                    className={`font-medium ${
                      quotaExhausted
                        ? "text-red-600"
                        : isLowQuota
                        ? "text-amber-600"
                        : "text-slate-900"
                    }`}
                  >
                    {quotaStatus.insight_quota_remaining} /{" "}
                    {quotaStatus.insight_quota_total}
                  </span>
                </div>
                <div className="h-2 bg-slate-100 rounded-full overflow-hidden">
                  <div
                    className={`h-full transition-all duration-300 ${
                      quotaExhausted
                        ? "bg-red-500"
                        : isLowQuota
                        ? "bg-amber-500"
                        : "bg-blue-500"
                    }`}
                    style={{ width: `${quotaPercentage}%` }}
                  />
                </div>
              </div>

              {/* Grace Clarifications */}
              <div className="flex items-center justify-between text-sm">
                <span className="text-slate-600">Clarifications left</span>
                <span className="font-medium text-slate-900">
                  {quotaStatus.grace_clarifications_remaining}
                </span>
              </div>

              {/* Auto Pause */}
              <div className="flex items-center justify-between text-sm">
                <span className="text-slate-600 flex items-center gap-1">
                  <Pause className="w-3 h-3" />
                  Auto-paused
                </span>
                <span className="font-medium text-slate-900">
                  {formatPausedUntil(quotaStatus.auto_insights_paused_until)}
                </span>
              </div>

              {/* STT Mode */}
              <div className="flex items-center justify-between text-sm">
                <span className="text-slate-600">STT Mode</span>
                <span className="font-medium text-slate-900 capitalize">
                  {sttMode}
                </span>
              </div>
            </div>

            {/* Warnings */}
            {isLowQuota && !quotaExhausted && (
              <div className="mt-3 p-2 bg-amber-50 text-amber-700 text-xs rounded-lg flex items-center gap-2">
                <AlertTriangle className="w-4 h-4" />
                Low quota - 5 or fewer insights left
              </div>
            )}
            {quotaExhausted && (
              <div className="mt-3 p-2 bg-red-50 text-red-700 text-xs rounded-lg flex items-center gap-2">
                <AlertCircle className="w-4 h-4" />
                Quota exhausted - no AI assistance
              </div>
            )}
            {lastInvokeSkippedReason && (
              <div className="mt-3 p-2 bg-slate-50 text-slate-600 text-xs rounded-lg">
                <span className="font-medium">Skipped:</span>{" "}
                {lastInvokeSkippedReason}
              </div>
            )}
            {error && (
              <div className="mt-3 p-2 bg-red-50 text-red-700 text-xs rounded-lg flex items-center gap-2">
                <AlertCircle className="w-4 h-4" />
                {error}
              </div>
            )}
            {audioState.error && (
              <div className="mt-3 p-2 bg-red-50 text-red-700 text-xs rounded-lg flex items-center gap-2">
                <AlertCircle className="w-4 h-4" />
                {audioState.error}
              </div>
            )}
          </div>

          {/* Controls Card */}
          <div className="bg-white rounded-xl border border-slate-200 p-4">
            <h3 className="font-semibold text-slate-900 mb-3">Controls</h3>

            <div className="flex flex-wrap gap-2">
              <button
                onClick={() => setRecordingRequested(true)}
                disabled={audioState.isRecording}
                className={`flex-1 flex items-center justify-center gap-2 py-2 px-3 rounded-lg font-medium text-sm transition-all duration-200 cursor-pointer ${
                  audioState.isRecording
                    ? "bg-slate-100 text-slate-400 cursor-not-allowed"
                    : "bg-emerald-500 text-white hover:bg-emerald-600 active:bg-emerald-700"
                }`}
              >
                <Mic className="w-4 h-4" />
                Start
              </button>
              <button
                onClick={() => setRecordingRequested(false)}
                disabled={!audioState.isRecording}
                className={`flex-1 flex items-center justify-center gap-2 py-2 px-3 rounded-lg font-medium text-sm transition-all duration-200 cursor-pointer ${
                  !audioState.isRecording
                    ? "bg-slate-100 text-slate-400 cursor-not-allowed"
                    : "bg-slate-200 text-slate-700 hover:bg-slate-300 active:bg-slate-400"
                }`}
              >
                <MicOff className="w-4 h-4" />
                Stop
              </button>
              <button
                onClick={() => {
                  if (
                    quotaStatus.grace_clarifications_remaining <= 0 &&
                    !quotaExhausted
                  ) {
                    const proceed = window.confirm(
                      "This clarification will use 1 insight. Continue?",
                    );
                    if (!proceed) return;
                  }
                  sendJson({ type: "clarification_request", data: {} });
                }}
                disabled={quotaExhausted}
                className={`flex-1 flex items-center justify-center gap-2 py-2 px-3 rounded-lg font-medium text-sm transition-all duration-200 cursor-pointer ${
                  quotaExhausted
                    ? "bg-slate-100 text-slate-400 cursor-not-allowed"
                    : "bg-blue-500 text-white hover:bg-blue-600 active:bg-blue-700"
                }`}
              >
                <HelpCircle className="w-4 h-4" />
                Clarify
              </button>
            </div>

            <div className="flex gap-2 mt-2">
              <button
                onClick={() => {
                  sendJson({ type: "pause_auto_insights", data: { minutes: 5 } });
                }}
                className="flex-1 flex items-center justify-center gap-1 py-2 px-3 bg-slate-100 text-slate-700 rounded-lg font-medium text-sm hover:bg-slate-200 active:bg-slate-300 transition-all duration-200 cursor-pointer"
              >
                <Pause className="w-3 h-3" />
                5m
              </button>
              <button
                onClick={() => {
                  sendJson({ type: "pause_auto_insights", data: { minutes: 10 } });
                }}
                className="flex-1 flex items-center justify-center gap-1 py-2 px-3 bg-slate-100 text-slate-700 rounded-lg font-medium text-sm hover:bg-slate-200 active:bg-slate-300 transition-all duration-200 cursor-pointer"
              >
                <Pause className="w-3 h-3" />
                10m
              </button>
            </div>
          </div>

          {/* Transcript Card */}
          <div className="flex-1 bg-white rounded-xl border border-slate-200 p-4 flex flex-col min-h-0">
            <h3 className="font-semibold text-slate-900 mb-3 flex items-center gap-2">
              <Volume2 className="w-4 h-4 text-blue-600" />
              Transcript
            </h3>

            <div className="flex-1 overflow-y-auto space-y-2 pr-1">
              {combinedTranscripts.length === 0 ? (
                <p className="text-sm text-slate-400 text-center py-8">
                  No transcript yet. Start recording to begin.
                </p>
              ) : (
                combinedTranscripts.map((entry, index) => (
                  <div
                    key={`${entry.role}-${entry.text}-${index}`}
                    className={`flex ${
                      entry.role === "user" ? "justify-start" : "justify-end"
                    }`}
                  >
                    <div
                      className={`max-w-[85%] p-3 rounded-2xl ${
                        entry.role === "user"
                          ? "bg-slate-100 text-slate-900 rounded-bl-sm"
                          : "bg-blue-600 text-white rounded-br-sm"
                      }`}
                    >
                      <p className="text-sm">{entry.text}</p>
                      {entry.role === "ai" && (
                        <div className="mt-1 pt-1 border-t border-white/20 text-xs opacity-75">
                          {entry.invocation_kind === "clarification"
                            ? "Clarification"
                            : entry.invocation_kind === "summary"
                            ? "Summary"
                            : "Auto insight"}
                        </div>
                      )}
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </aside>
      </section>

      {/* Audio Capture Controller */}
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

      {/* Footer */}
      <footer className="bg-white border-t border-slate-200 px-6 py-2 flex items-center justify-between flex-shrink-0">
        <span className="text-sm text-slate-500">Guest Mode</span>
        <span className="text-sm text-slate-500">Session: {sessionId}</span>
      </footer>
    </main>
  );
}
