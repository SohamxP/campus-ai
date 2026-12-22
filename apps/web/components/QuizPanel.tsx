"use client";

import { useEffect, useState } from "react";
import {
  QuizAnswerResult,
  QuizQuestion,
  generateQuiz,
  generateAdaptiveQuiz,
  type AdaptivePlan,
  getQuiz,
  submitQuizAnswer,
} from "@/lib/api";

import { previewQuestions, previewGrade } from "@/lib/preview-study";

type Props = {
  courseId: string;
  demo?: boolean;
  ready?: boolean;
};

export default function QuizPanel({ courseId, demo = false, ready = true }: Props) {
  const [questions, setQuestions] = useState<QuizQuestion[]>(demo?previewQuestions:[]);
  const [index, setIndex] = useState(0);
  const [selected, setSelected] = useState("");
  const [result, setResult] =
    useState<QuizAnswerResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [initialLoading, setInitialLoading] = useState(!demo);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [plan, setPlan] = useState<AdaptivePlan | null>(null);

  useEffect(() => {
    if (demo) return;
    setInitialLoading(true);
    setError("");

    getQuiz(courseId)
      .then(setQuestions)
      .catch((e) => {
        setError(e instanceof Error ? e.message : "Could not load quiz questions.");
      })
      .finally(() => {
        setInitialLoading(false);
      });
  }, [courseId, demo]);

  async function handleGenerate(adaptive = false) {
    setLoading(true);
    setError("");

    try {
      let data: QuizQuestion[];
      if (adaptive && !demo) {
        const response = await generateAdaptiveQuiz(courseId, 5);
        data = response.questions;
        setPlan(response.plan);
      } else {
        data = demo ? previewQuestions : await generateQuiz(courseId, 5);
        setPlan(null);
      }
      setQuestions(data);
      setIndex(0);
      setSelected("");
      setResult(null);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Quiz generation failed.",
      );
    } finally {
      setLoading(false);
    }
  }

  async function handleSubmit() {
    const question = questions[index];

    if (!question || !selected) {
      return;
    }

    try {
      setSubmitting(true);
      setError("");

      const answerResult = demo ? previewGrade(question, selected) : await submitQuizAnswer(
        question.id,
        selected,
      );

      setResult(answerResult);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Answer submission failed.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  const question = questions[index];
  const progress =
    questions.length > 0
      ? ((index + 1) / questions.length) * 100
      : 0;

  function optionClasses(option: string) {
    if (!result) {
      return selected === option
        ? "border-[var(--accent)] bg-[var(--subtle)] text-[var(--foreground)]"
        : "border-[var(--border)] bg-[var(--subtle)] hover:border-[var(--border-strong)] hover:bg-[var(--panel)]";
    }

    if (option === result.correct_answer) {
      return "border-[var(--success-border)] bg-[var(--success-bg)] text-[var(--success)]";
    }

    if (
      option === selected &&
      option !== result.correct_answer
    ) {
      return "border-[var(--danger-border)] bg-[var(--danger-bg)] text-[var(--danger)]";
    }

    return "border-[var(--border)] bg-[var(--subtle)] text-[var(--muted)]";
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-xl font-semibold">Quiz</h2>
          <p className="mt-1 text-sm text-[var(--muted)]">
            Test your understanding of the material.
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
        <button
          onClick={() => void handleGenerate(false)}
          disabled={!ready || loading || initialLoading || submitting}
          className="rounded-md bg-[var(--brand)] px-4 py-2.5 text-sm font-medium text-[var(--on-brand)] transition hover:bg-[var(--brand-hover)] disabled:cursor-not-allowed disabled:opacity-50"
        >
          {loading ? "Generating quiz..." : "Generate Quiz"}
        </button>
        {!demo && <button type="button" onClick={() => void handleGenerate(true)}
          disabled={!ready || loading || initialLoading || submitting}
          className="rounded-md border border-[var(--border-strong)] px-4 py-2.5 text-sm font-medium hover:bg-[var(--hover)] disabled:opacity-50">
          Generate Adaptive Quiz
        </button>}
        </div>
      </div>

      {plan && <div className="rounded-md border border-[var(--border)] bg-[var(--subtle)] p-4 text-sm" aria-live="polite">
        <p className="font-medium">{plan.focus.length ? "Personalized practice" : "General practice"}</p>
        {plan.focus.length ? <><p className="mt-1 text-xs text-[var(--muted)]">Based on your first attempts and recent study history. Difficulty is a generation target.</p>
          <ul className="mt-2 space-y-1">{plan.focus.map(item => <li key={item.topic}>{item.count} · {item.topic} ({item.difficulty})</li>)}</ul>
          {plan.general_count > 0 && <p className="mt-1">{plan.general_count} general practice</p>}</>
          : <p className="mt-1 text-[var(--muted)]">Not enough distinct attempts or matching source material yet. This quiz covers general material.</p>}
      </div>}
      {!demo && !ready && <p className="text-xs text-[var(--muted)]">Upload a readable PDF before generating study material.</p>}
      {!demo && ready && <p className="text-xs text-[var(--muted)]">Generation sends course excerpts to Google Gemini. Existing saved material can be reviewed without AI requests.</p>}
      {error && (
        <div className="rounded-md border border-[var(--danger-border)] bg-[var(--danger-bg)] p-4 text-sm text-[var(--danger)]">
          {error}
        </div>
      )}

      {(initialLoading || loading) && !question && (
        <div className="flex min-h-56 items-center justify-center rounded-md border border-[var(--border)] bg-[var(--subtle)]">
          <div className="text-center">
            <div className="mx-auto h-6 w-6 animate-spin rounded-full border-2 border-[var(--border-strong)] border-t-[var(--accent)]" />
            <p className="mt-3 text-sm text-[var(--muted)]">
              {loading
                ? "Generating your quiz..."
                : "Loading quiz..."}
            </p>
          </div>
        </div>
      )}

      {!question && !initialLoading && !loading && (
        <div className="rounded-md border border-dashed border-[var(--border)] bg-[var(--subtle)] p-10 text-center">
          <p className="font-medium text-[var(--foreground)]">
            No quiz questions yet
          </p>
          <p className="mt-2 text-sm text-[var(--muted)]">
            Generate a quiz from your uploaded material.
          </p>
        </div>
      )}

      {question && (
        <div className="space-y-5">
          <div>
            <div className="mb-2 flex items-center justify-between text-sm">
              <span className="text-[var(--muted)]">
                Question {index + 1} of {questions.length}
              </span>
              <span className="text-[var(--muted)]">
                {Math.round(progress)}%
              </span>
            </div>

            <div className="h-1.5 overflow-hidden rounded-full bg-[var(--subtle)]">
              <div
                className="h-full rounded-full bg-[var(--brand)] transition-all duration-300"
                style={{ width: `${progress}%` }}
              />
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
            <span className="rounded-full bg-[var(--subtle)] px-3 py-1 text-xs font-medium text-[var(--foreground)]">
              {question.topic}
            </span>
            <span className="rounded-full border border-[var(--border)] bg-[var(--background)] px-3 py-1 text-xs text-[var(--muted)]">
              Page {question.source_page}
            </span>
          </div>

          <h3 className="text-xl font-medium leading-8">
            {question.question}
          </h3>

          <div className="space-y-3">
            {question.options.map((option, optionIndex) => (
              <button
                key={option}
                disabled={result !== null || submitting}
                aria-pressed={selected === option}
                onClick={() => setSelected(option)}
                className={`flex w-full items-start gap-3 rounded-md border p-4 text-left transition ${optionClasses(
                  option,
                )}`}
              >
                <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-current text-xs font-semibold opacity-70">
                  {String.fromCharCode(65 + optionIndex)}
                </span>

                <span className="pt-0.5">{option}</span>
              </button>
            ))}
          </div>

          {!result && (
            <button
              onClick={handleSubmit}
              disabled={!selected || submitting}
              className="rounded-md bg-[var(--brand)] px-5 py-2.5 font-medium text-[var(--on-brand)] transition hover:bg-[var(--brand-hover)] disabled:cursor-not-allowed disabled:opacity-30"
            >
              {submitting ? "Submitting..." : "Submit answer"}
            </button>
          )}

          {result && (
            <div
              className={`rounded-md border p-5 ${
                result.is_correct
                  ? "border-[var(--success-border)] bg-[var(--success-bg)]"
                  : "border-[var(--danger-border)] bg-[var(--danger-bg)]"
              }`}
            >
              <div className="font-semibold">
                {result.is_correct ? "Correct" : "Incorrect"}
              </div>

              {!result.is_correct && (
                <div className="mt-2 text-sm text-[var(--foreground)]">
                  Correct answer:{" "}
                  <strong>{result.correct_answer}</strong>
                </div>
              )}

              <p className="mt-3 text-sm leading-6 text-[var(--foreground)]">
                {result.explanation}
              </p>
            </div>
          )}

          {result && index < questions.length - 1 && (
            <button
              onClick={() => {
                setIndex(index + 1);
                setSelected("");
                setResult(null);
              }}
              className="rounded-md border border-[var(--border-strong)] px-5 py-2.5 text-sm transition hover:bg-[var(--hover)]"
            >
              Next question
            </button>
          )}

          {result && index === questions.length - 1 && (
            <div className="rounded-md border border-[var(--border)] bg-[var(--subtle)] p-4 text-sm text-[var(--muted)]">
              {demo ? "Sample quiz complete. Progress displays example results." : "Quiz complete. Open Progress to review your mastery."}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
