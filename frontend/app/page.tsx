"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  Bot,
  MessageSquare,
  Clock,
  ChevronRight,
  AlertCircle,
  Loader2,
  Sparkles,
} from "lucide-react";

import { createGuestSession, fetchProblems, type Problem } from "../lib/api";

const difficultyColors = {
  easy: "bg-emerald-100 text-emerald-700 border-emerald-200",
  medium: "bg-amber-100 text-amber-700 border-amber-200",
  hard: "bg-rose-100 text-rose-700 border-rose-200",
};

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

  const selectedProblem = problems.find((p) => p.id === selectedProblemId);

  return (
    <main className="min-h-screen bg-gradient-to-br from-slate-50 via-blue-50 to-indigo-50">
      {/* Header */}
      <header className="border-b border-slate-200 bg-white/80 backdrop-blur-sm sticky top-0 z-50">
        <div className="max-w-5xl mx-auto px-6 py-4 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 bg-gradient-to-br from-blue-600 to-indigo-600 rounded-xl flex items-center justify-center shadow-lg shadow-blue-600/20">
              <Bot className="w-5 h-5 text-white" />
            </div>
            <div>
              <h1 className="font-bold text-slate-900 text-lg">AI Interviewer</h1>
              <p className="text-xs text-slate-500">System Design Practice</p>
            </div>
          </div>
        </div>
      </header>

      <div className="max-w-4xl mx-auto px-6 py-12">
        {/* Hero Section */}
        <div className="text-center mb-12">
          <div className="inline-flex items-center gap-2 px-4 py-2 bg-blue-100 text-blue-700 rounded-full text-sm font-medium mb-6">
            <Sparkles className="w-4 h-4" />
            <span>Practice with AI-powered feedback</span>
          </div>
          <h2 className="text-4xl font-bold text-slate-900 mb-4">
            Master System Design Interviews
          </h2>
          <p className="text-lg text-slate-600 max-w-2xl mx-auto">
            Practice real interview scenarios with an AI interviewer. Get instant
            feedback on your architecture decisions and communication skills.
          </p>
        </div>

        {/* Problem Selection */}
        <div className="bg-white rounded-2xl shadow-xl border border-slate-200 overflow-hidden">
          <div className="bg-slate-50 border-b border-slate-200 px-6 py-4">
            <h3 className="font-semibold text-slate-900 flex items-center gap-2">
              <MessageSquare className="w-5 h-5 text-blue-600" />
              Select a Problem
            </h3>
          </div>

          <div className="p-6">
            {isLoading ? (
              <div className="flex items-center justify-center py-12">
                <Loader2 className="w-8 h-8 animate-spin text-blue-600" />
                <span className="ml-3 text-slate-500">Loading problems...</span>
              </div>
            ) : (
              <>
                {/* Problem Cards Grid */}
                <div className="grid gap-3 mb-6">
                  {problems.map((problem) => (
                    <button
                      key={problem.id}
                      onClick={() => setSelectedProblemId(problem.id)}
                      className={`w-full text-left p-4 rounded-xl border-2 transition-all duration-200 hover:shadow-md ${
                        selectedProblemId === problem.id
                          ? "border-blue-500 bg-blue-50 shadow-md"
                          : "border-slate-200 hover:border-slate-300 bg-white"
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-4">
                          <div
                            className={`w-5 h-5 rounded-full border-2 flex items-center justify-center ${
                              selectedProblemId === problem.id
                                ? "border-blue-500 bg-blue-500"
                                : "border-slate-300"
                            }`}
                          >
                            {selectedProblemId === problem.id && (
                              <div className="w-2 h-2 bg-white rounded-full" />
                            )}
                          </div>
                          <span className="font-medium text-slate-900">
                            {problem.title}
                          </span>
                        </div>
                        <div className="flex items-center gap-3">
                          <span
                            className={`px-3 py-1 rounded-full text-xs font-medium border ${difficultyColors[problem.difficulty]}`}
                          >
                            {problem.difficulty}
                          </span>
                          <span className="flex items-center gap-1 text-sm text-slate-500">
                            <Clock className="w-4 h-4" />
                            {problem.duration_minutes} min
                          </span>
                        </div>
                      </div>
                    </button>
                  ))}
                </div>

                {/* Selected Problem Info */}
                {selectedProblem && (
                  <div className="bg-slate-50 rounded-xl p-4 mb-6 border border-slate-200">
                    <h4 className="font-medium text-slate-900 mb-2">
                      About this problem
                    </h4>
                    <p className="text-sm text-slate-600">
                      You'll have {selectedProblem.duration_minutes} minutes to
                      design a {selectedProblem.title.toLowerCase()}. The AI
                      interviewer will ask clarifying questions and provide
                      feedback on your approach.
                    </p>
                  </div>
                )}

                {/* Error Message */}
                {error && (
                  <div className="flex items-center gap-2 text-red-600 bg-red-50 p-4 rounded-xl mb-6">
                    <AlertCircle className="w-5 h-5 flex-shrink-0" />
                    <span className="text-sm">{error}</span>
                  </div>
                )}

                {/* Start Button */}
                <button
                  onClick={handleStart}
                  disabled={isLoading || isStarting || !selectedProblemId}
                  className="w-full flex items-center justify-center gap-2 py-4 px-6 bg-gradient-to-r from-blue-600 to-indigo-600 text-white font-semibold rounded-xl hover:from-blue-700 hover:to-indigo-700 disabled:from-slate-300 disabled:to-slate-400 disabled:cursor-not-allowed transition-all duration-200 shadow-lg shadow-blue-600/20 hover:shadow-xl"
                >
                  {isStarting ? (
                    <>
                      <Loader2 className="w-5 h-5 animate-spin" />
                      Starting session...
                    </>
                  ) : (
                    <>
                      Start Interview
                      <ChevronRight className="w-5 h-5" />
                    </>
                  )}
                </button>
              </>
            )}
          </div>
        </div>

        {/* Features */}
        <div className="grid grid-cols-3 gap-4 mt-8">
          <div className="text-center p-4">
            <div className="w-12 h-12 bg-blue-100 rounded-xl flex items-center justify-center mx-auto mb-3">
              <MessageSquare className="w-6 h-6 text-blue-600" />
            </div>
            <h4 className="font-medium text-slate-900 text-sm">Real-time Q&A</h4>
            <p className="text-xs text-slate-500 mt-1">
              Interactive interview with AI questions
            </p>
          </div>
          <div className="text-center p-4">
            <div className="w-12 h-12 bg-indigo-100 rounded-xl flex items-center justify-center mx-auto mb-3">
              <Bot className="w-6 h-6 text-indigo-600" />
            </div>
            <h4 className="font-medium text-slate-900 text-sm">AI Feedback</h4>
            <p className="text-xs text-slate-500 mt-1">
              Get instant insights on your design
            </p>
          </div>
          <div className="text-center p-4">
            <div className="w-12 h-12 bg-amber-100 rounded-xl flex items-center justify-center mx-auto mb-3">
              <Clock className="w-6 h-6 text-amber-600" />
            </div>
            <h4 className="font-medium text-slate-900 text-sm">Timed Practice</h4>
            <p className="text-xs text-slate-500 mt-1">
              Simulate real interview pressure
            </p>
          </div>
        </div>
      </div>
    </main>
  );
}
