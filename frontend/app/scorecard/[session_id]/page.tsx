"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowLeft,
  CheckCircle,
  XCircle,
  AlertCircle,
  Clock,
  Star,
  MessageSquare,
  BarChart3,
} from "lucide-react";

interface ScorecardData {
  session_id: string;
  problem_id: string;
  overall_score: number;
  categories: {
    name: string;
    score: number;
    max_score: number;
    feedback: string;
  }[];
  strengths: string[];
  improvements: string[];
  final_summary: string;
  duration_minutes: number;
}

export default function ScorecardPage() {
  const params = useParams<{ session_id: string }>();
  const sessionId = params.session_id;
  const [scorecard, setScorecard] = useState<ScorecardData | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    // TODO: Fetch scorecard data from API when implemented
    // For now, show a placeholder
    setIsLoading(false);
  }, [sessionId]);

  if (isLoading) {
    return (
      <main className="min-h-screen bg-slate-50 flex items-center justify-center">
        <div className="text-center">
          <div className="w-8 h-8 border-4 border-blue-600 border-t-transparent rounded-full animate-spin mx-auto mb-4" />
          <p className="text-slate-600">Loading scorecard...</p>
        </div>
      </main>
    );
  }

  if (!scorecard) {
    return (
      <main className="min-h-screen bg-slate-50">
        <header className="bg-white border-b border-slate-200 px-6 py-4">
          <Link
            href="/"
            className="flex items-center gap-2 text-slate-600 hover:text-slate-900 transition-colors"
          >
            <ArrowLeft className="w-4 h-4" />
            <span>Back to Home</span>
          </Link>
        </header>

        <div className="max-w-2xl mx-auto px-6 py-12">
          <div className="bg-white rounded-2xl shadow-sm border border-slate-200 p-8 text-center">
            <div className="w-16 h-16 bg-slate-100 rounded-full flex items-center justify-center mx-auto mb-4">
              <BarChart3 className="w-8 h-8 text-slate-400" />
            </div>
            <h1 className="text-2xl font-bold text-slate-900 mb-2">
              Scorecard Coming Soon
            </h1>
            <p className="text-slate-600 mb-6">
              The scorecard feature is under development. Complete an interview
              session to see your results here.
            </p>
            <Link
              href="/"
              className="inline-flex items-center gap-2 px-6 py-3 bg-blue-600 text-white font-medium rounded-xl hover:bg-blue-700 transition-colors"
            >
              Start an Interview
            </Link>
          </div>
        </div>
      </main>
    );
  }

  return (
    <main className="min-h-screen bg-slate-50">
      <header className="bg-white border-b border-slate-200 px-6 py-4">
        <Link
          href="/"
          className="flex items-center gap-2 text-slate-600 hover:text-slate-900 transition-colors"
        >
          <ArrowLeft className="w-4 h-4" />
          <span>Back to Home</span>
        </Link>
      </header>

      <div className="max-w-4xl mx-auto px-6 py-8">
        {/* Score Overview */}
        <div className="bg-white rounded-2xl shadow-sm border border-slate-200 p-6 mb-6">
          <div className="flex items-center justify-between mb-6">
            <div>
              <h1 className="text-2xl font-bold text-slate-900">
                Interview Scorecard
              </h1>
              <p className="text-slate-500">Session {sessionId}</p>
            </div>
            <div className="text-center">
              <div className="text-5xl font-bold text-blue-600">
                {scorecard.overall_score}
                <span className="text-2xl text-slate-400">/100</span>
              </div>
              <p className="text-sm text-slate-500 mt-1">Overall Score</p>
            </div>
          </div>

          <div className="flex items-center gap-4 text-sm text-slate-600">
            <div className="flex items-center gap-1">
              <Clock className="w-4 h-4" />
              <span>{scorecard.duration_minutes} minutes</span>
            </div>
            <div className="flex items-center gap-1">
              <BarChart3 className="w-4 h-4" />
              <span>{scorecard.categories.length} categories</span>
            </div>
          </div>
        </div>

        {/* Category Scores */}
        <div className="bg-white rounded-2xl shadow-sm border border-slate-200 p-6 mb-6">
          <h2 className="text-lg font-semibold text-slate-900 mb-4">
            Category Breakdown
          </h2>
          <div className="space-y-4">
            {scorecard.categories.map((category, index) => (
              <div key={index}>
                <div className="flex items-center justify-between mb-1">
                  <span className="font-medium text-slate-900">
                    {category.name}
                  </span>
                  <span className="text-sm text-slate-600">
                    {category.score}/{category.max_score}
                  </span>
                </div>
                <div className="h-2 bg-slate-100 rounded-full overflow-hidden">
                  <div
                    className="h-full bg-blue-500 rounded-full"
                    style={{
                      width: `${(category.score / category.max_score) * 100}%`,
                    }}
                  />
                </div>
                <p className="text-sm text-slate-600 mt-1">{category.feedback}</p>
              </div>
            ))}
          </div>
        </div>

        {/* Strengths & Improvements */}
        <div className="grid grid-cols-2 gap-6 mb-6">
          <div className="bg-white rounded-2xl shadow-sm border border-slate-200 p-6">
            <h2 className="text-lg font-semibold text-slate-900 mb-4 flex items-center gap-2">
              <CheckCircle className="w-5 h-5 text-emerald-500" />
              Strengths
            </h2>
            <ul className="space-y-2">
              {scorecard.strengths.map((strength, index) => (
                <li key={index} className="flex items-start gap-2 text-slate-700">
                  <CheckCircle className="w-4 h-4 text-emerald-500 mt-0.5 flex-shrink-0" />
                  <span>{strength}</span>
                </li>
              ))}
            </ul>
          </div>

          <div className="bg-white rounded-2xl shadow-sm border border-slate-200 p-6">
            <h2 className="text-lg font-semibold text-slate-900 mb-4 flex items-center gap-2">
              <AlertCircle className="w-5 h-5 text-amber-500" />
              Areas for Improvement
            </h2>
            <ul className="space-y-2">
              {scorecard.improvements.map((improvement, index) => (
                <li
                  key={index}
                  className="flex items-start gap-2 text-slate-700"
                >
                  <AlertCircle className="w-4 h-4 text-amber-500 mt-0.5 flex-shrink-0" />
                  <span>{improvement}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>

        {/* Final Summary */}
        <div className="bg-white rounded-2xl shadow-sm border border-slate-200 p-6">
          <h2 className="text-lg font-semibold text-slate-900 mb-4 flex items-center gap-2">
            <MessageSquare className="w-5 h-5 text-blue-500" />
            Final Summary
          </h2>
          <p className="text-slate-700 leading-relaxed">
            {scorecard.final_summary}
          </p>
        </div>
      </div>
    </main>
  );
}
