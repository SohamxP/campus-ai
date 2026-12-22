"use client";

import { useCallback, useEffect, useState } from "react";
import {
  MasteryItem,
  getMastery,
  getStudyPlan,
  type StudyPlan,
} from "@/lib/api";

import { previewMastery } from "@/lib/preview-study";

type Props = {
  courseId: string;
  demo?: boolean;
};

function masteryLabel(percentage: number) {
  if (percentage < 50) {
    return "Weak";
  }

  if (percentage < 80) {
    return "Developing";
  }

  return "Strong";
}

export default function ProgressPanel({ courseId, demo = false }: Props) {
  const [mastery, setMastery] = useState<MasteryItem[]>(demo?previewMastery:[]);
  const [loading, setLoading] = useState(!demo);
  const [error, setError] = useState("");
  const [studyPlan, setStudyPlan] = useState<StudyPlan | null>(null);

  const loadMastery = useCallback(async () => {
    try {
      setLoading(true);
      setError("");

      const data = demo ? previewMastery : await getMastery(courseId);
      setMastery(data);
      if (!demo) {
        try { setStudyPlan(await getStudyPlan(courseId)); }
        catch { setStudyPlan(null); } // Keep legacy progress available during backend rollout.
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load mastery data.");
    } finally {
      setLoading(false);
    }
  }, [courseId, demo]);

  useEffect(() => {
    void loadMastery();
  }, [loadMastery]);

  const totalAttempts = mastery.reduce(
    (sum, item) => sum + item.attempts,
    0,
  );

  const totalCorrect = mastery.reduce(
    (sum, item) => sum + item.correct,
    0,
  );

  const overallPercentage =
    totalAttempts > 0
      ? Math.round((totalCorrect / totalAttempts) * 100)
      : 0;

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-xl font-semibold">Progress</h2>
          <p className="mt-1 text-sm text-[var(--muted)]">
            Topic mastery based on your quiz performance.
          </p>
        </div>

        <button
          onClick={loadMastery}
          disabled={loading}
          className="rounded-md border border-[var(--border-strong)] px-4 py-2 text-sm transition hover:bg-[var(--hover)] disabled:opacity-50"
        >
          {loading ? "Refreshing..." : "Refresh"}
        </button>
      </div>

      {error && (
        <div className="rounded-md border border-[var(--danger-border)] bg-[var(--danger-bg)] p-4 text-sm text-[var(--danger)]">
          {error}
        </div>
      )}

      {!demo && studyPlan && <section className="rounded-md border border-[var(--border)] bg-[var(--subtle)] p-5">
        <h3 className="font-semibold">Recommended next steps</h3>
        <p className="mt-1 text-xs text-[var(--muted)]">Estimates use up to 12 distinct first attempts per topic, emphasizing recent answers. Review dates are topic-level suggestions, not card-level schedules.</p>
        {studyPlan.next_quiz.focus.length ? <div className="mt-3 space-y-2">
          {studyPlan.next_quiz.focus.map(item => <div className="flex flex-wrap justify-between gap-2 text-sm" key={item.topic}><span>{item.topic}</span><span className="text-[var(--muted)]">{item.count} questions · {item.difficulty}</span></div>)}
          <p className="text-xs text-[var(--muted)]">Open Quiz and select Generate Adaptive Quiz. Actual focus depends on available course sources.</p>
        </div> : <p className="mt-3 text-sm">Answer at least three distinct questions in a topic to establish a learning profile.</p>}
        {studyPlan.topics.length > 0 && <div className="mt-4 border-t border-[var(--border)] pt-3 space-y-2">
          {studyPlan.topics.slice(0, 8).map(topic => <div key={topic.topic} className="flex flex-wrap justify-between gap-2 text-xs">
            <span>{topic.topic} · {topic.distinct_questions} first attempts</span>
            <span className="text-[var(--muted)]">{topic.level === "insufficient_evidence" ? "More evidence needed" : topic.review_due ? "Review due" : `Review in ${topic.review_in_days}d`}</span>
          </div>)}
        </div>}
      </section>}

      {mastery.length > 0 && (
        <div className="grid gap-4 sm:grid-cols-3">
          <div className="rounded-md border border-[var(--border)] bg-[var(--subtle)] p-5">
            <p className="text-xs uppercase tracking-wide text-[var(--muted)]">
              Quiz accuracy
            </p>
            <p className="mt-2 text-3xl font-semibold">
              {totalAttempts ? overallPercentage+"%" : "—"}
            </p>
          </div>

          <div className="rounded-md border border-[var(--border)] bg-[var(--subtle)] p-5">
            <p className="text-xs uppercase tracking-wide text-[var(--muted)]">
              Questions answered
            </p>
            <p className="mt-2 text-3xl font-semibold">
              {totalAttempts}
            </p>
          </div>

          <div className="rounded-md border border-[var(--border)] bg-[var(--subtle)] p-5">
            <p className="text-xs uppercase tracking-wide text-[var(--muted)]">
              Correct answers
            </p>
            <p className="mt-2 text-3xl font-semibold">
              {totalCorrect}
            </p>
          </div>
        </div>
      )}

      {loading && mastery.length === 0 && (
        <div className="flex min-h-48 items-center justify-center rounded-md border border-[var(--border)]">
          <div className="text-center">
            <div className="mx-auto h-6 w-6 animate-spin rounded-full border-2 border-[var(--border-strong)] border-t-[var(--accent)]" />
            <p className="mt-3 text-sm text-[var(--muted)]">
              Loading progress...
            </p>
          </div>
        </div>
      )}

      {!loading && !error && mastery.length === 0 && (
        <div className="rounded-md border border-dashed border-[var(--border)] bg-[var(--subtle)] p-10 text-center">
          <p className="font-medium text-[var(--foreground)]">
            No mastery data yet
          </p>
          <p className="mt-2 text-sm text-[var(--muted)]">
            Answer quiz questions to build your mastery profile.
          </p>
        </div>
      )}

      <div className="space-y-4">
        {mastery.map((item) => {
          const percentage = Math.round(
            item.mastery_score * 100,
          );

          return (
            <div
              key={item.topic}
              className="rounded-md border border-[var(--border)] bg-[var(--subtle)] p-5"
            >
              <div className="mb-4 flex items-start justify-between gap-4">
                <div>
                  <div className="font-medium">
                    {item.topic}
                  </div>

                  <div className="mt-1 text-xs text-[var(--muted)]">
                    {item.correct}/{item.attempts} correct
                  </div>
                </div>

                <div className="text-right">
                  <div className="font-semibold">
                    {percentage}%
                  </div>

                  <span className="mt-1 inline-block rounded-full bg-[var(--subtle)] px-2.5 py-1 text-xs text-[var(--foreground)]">
                    {item.attempts < 3 ? "More evidence needed" : masteryLabel(percentage)}
                  </span>
                </div>
              </div>

              <div className="h-1.5 overflow-hidden rounded-full bg-[var(--border)]">
                <div
                  className="h-full rounded-full bg-[var(--brand)] transition-all duration-500"
                  style={{
                    width: `${percentage}%`,
                  }}
                />
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
