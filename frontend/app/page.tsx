"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";

import { createGuestSession, fetchProblems, type Problem } from "../lib/api";

export default function LandingPage() {
  const router = useRouter();
  const [problems, setProblems] = useState<Problem[]>([]);
  const [selectedProblemId, setSelectedProblemId] = useState<string>("");
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isStarting, setIsStarting] = useState<boolean>(false);
  const [error, setError] = useState<string>("");

  useEffect(() => {
    let mounted = true;

    fetchProblems()
      .then((items) => {
        if (!mounted) return;
        setProblems(items);
        if (items.length > 0) {
          setSelectedProblemId(items[0].id);
        }
      })
      .catch(() => {
        if (!mounted) return;
        setError("Could not load problems. Check backend is running.");
      })
      .finally(() => {
        if (!mounted) return;
        setIsLoading(false);
      });

    return () => {
      mounted = false;
    };
  }, []);

  async function handleStart() {
    if (!selectedProblemId) return;
    setIsStarting(true);
    setError("");

    try {
      const session = await createGuestSession(selectedProblemId);
      router.push(`/interview/${session.session_id}`);
    } catch {
      setError("Failed to create session. Try again.");
    } finally {
      setIsStarting(false);
    }
  }

  return (
    <main
      style={{
        minHeight: "100vh",
        display: "grid",
        placeItems: "center",
        padding: 24,
      }}
    >
      <section
        style={{
          width: "100%",
          maxWidth: 560,
          background: "white",
          border: "1px solid #e2e8f0",
          borderRadius: 16,
          padding: 24,
          boxShadow: "0 10px 30px rgba(15, 23, 42, 0.08)",
        }}
      >
        <h1 style={{ margin: 0, fontSize: 28 }}>AI System Design Interviewer</h1>
        <p style={{ color: "#475569" }}>Start a guest interview session and practice in real time.</p>

        <label htmlFor="problem" style={{ display: "block", marginBottom: 8, fontWeight: 600 }}>
          Select a problem
        </label>
        <select
          id="problem"
          value={selectedProblemId}
          onChange={(e) => setSelectedProblemId(e.target.value)}
          disabled={isLoading || isStarting || problems.length === 0}
          style={{
            width: "100%",
            padding: "10px 12px",
            borderRadius: 10,
            border: "1px solid #cbd5e1",
            marginBottom: 16,
          }}
        >
          {problems.map((problem) => (
            <option key={problem.id} value={problem.id}>
              {problem.title} ({problem.difficulty})
            </option>
          ))}
        </select>

        <button
          onClick={handleStart}
          disabled={isLoading || isStarting || !selectedProblemId}
          style={{
            width: "100%",
            padding: "12px 16px",
            border: "none",
            borderRadius: 10,
            background: "#0f172a",
            color: "white",
            cursor: "pointer",
            opacity: isLoading || isStarting ? 0.65 : 1,
          }}
        >
          {isStarting ? "Starting session..." : "Start Interview"}
        </button>

        {error ? <p style={{ color: "#b91c1c", marginTop: 12 }}>{error}</p> : null}
      </section>
    </main>
  );
}
