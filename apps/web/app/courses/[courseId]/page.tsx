"use client";

import { FormEvent, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { CampusMark } from "@/components/WorkspaceIcon";
import { ThemeToggle } from "@/components/ThemeProvider";
import { supabase } from "@/lib/supabase";
import { recordRecent } from "@/lib/dashboard.mjs";

import FlashcardsPanel from "@/components/FlashcardsPanel";
import ProgressPanel from "@/components/ProgressPanel";
import QuizPanel from "@/components/QuizPanel";

import {
  askCampusAI,
  Course,
  deleteDocument,
  DocumentItem,
  getCourse,
  getDocuments,
  Source,
  uploadDocument,
} from "@/lib/api";

type Tab = "ask" | "flashcards" | "quiz" | "progress";

export default function CoursePage() {
  const params = useParams();
  const courseId = params.courseId as string;

  const [course, setCourse] =
    useState<Course | null>(null);

  const [documents, setDocuments] = useState<
    DocumentItem[]
  >([]);

  const [selectedFile, setSelectedFile] =
    useState<File | null>(null);

  const [uploading, setUploading] =
    useState(false);

  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const [sources, setSources] = useState<
    Source[]
  >([]);

  const [asking, setAsking] = useState(false);
  const [error, setError] = useState("");

  const [activeTab, setActiveTab] =
    useState<Tab>("ask");

  const readyDocumentCount = documents.filter(
    (document) => document.status === "ready",
  ).length;

  const processingDocumentCount = documents.filter(
    (document) => document.status === "processing",
  ).length;

  const hasProcessingDocuments =
    processingDocumentCount > 0;

  async function loadCourse() {
    try {
      const [courseData, documentData] =
        await Promise.all([
          getCourse(courseId),
          getDocuments(courseId),
        ]);

      setCourse(courseData);
      try {
        const {data:{session}} = await supabase.auth.getSession();
        if (session) { const key = "campusai-recent:"+session.user.id; const raw = JSON.parse(localStorage.getItem(key)||"[]"); localStorage.setItem(key,JSON.stringify(recordRecent(Array.isArray(raw)?raw:[],courseId))); }
      } catch { /* recency is best effort only */ }
      setDocuments(documentData);
    } catch {
      setError("Could not load course.");
    }
  }

  useEffect(() => {
    loadCourse();
  }, [courseId]);

  useEffect(() => {
    if (!hasProcessingDocuments) {
      return;
    }

    const interval = window.setInterval(
      async () => {
        try {
          const updatedDocuments =
            await getDocuments(courseId);

          setDocuments(updatedDocuments);
        } catch {
          // Keep the current UI state and retry
          // on the next polling interval.
        }
      },
      2000,
    );

    return () => {
      window.clearInterval(interval);
    };
  }, [courseId, hasProcessingDocuments]);

  async function handleUpload(
    event: FormEvent<HTMLFormElement>,
  ) {
    event.preventDefault();

    if (!selectedFile) {
      return;
    }

    try {
      setUploading(true);
      setError("");

      await uploadDocument(
        courseId,
        selectedFile,
      );

      setSelectedFile(null);

      const updatedDocuments =
        await getDocuments(courseId);

      setDocuments(updatedDocuments);
    } catch {
      setError("Could not upload document.");
    } finally {
      setUploading(false);
    }
  }

  async function handleDeleteDocument(
    documentId: string,
  ) {
    if (!window.confirm("Delete this document and its indexed content?")) return;
    try {
      setError("");

      await deleteDocument(documentId);

      setDocuments((current) =>
        current.filter(
          (document) =>
            document.id !== documentId,
        ),
      );
    } catch {
      setError("Could not delete document.");
    }
  }

  async function handleQuestion(
    event: FormEvent<HTMLFormElement>,
  ) {
    event.preventDefault();

    if (!question.trim()) {
      return;
    }

    try {
      setAsking(true);
      setError("");
      setAnswer("");
      setSources([]);

      const response = await askCampusAI(
        courseId,
        question.trim(),
      );

      setAnswer(response.answer);
      setSources(response.sources);
    } catch {
      setError("Could not generate answer.");
    } finally {
      setAsking(false);
    }
  }

  const tabs: {
    id: Tab;
    label: string;
  }[] = [
    {
      id: "ask",
      label: "Ask AI",
    },
    {
      id: "flashcards",
      label: "Flashcards",
    },
    {
      id: "quiz",
      label: "Quiz",
    },
    {
      id: "progress",
      label: "Progress",
    },
  ];

  return (
    <main className="min-h-screen bg-[var(--background)] text-[var(--foreground)]">
      <header className="workspace-topbar"><Link href="/" className="flex items-center gap-2 font-semibold text-[var(--foreground)]"><CampusMark/>CampusAI</Link><span className="hidden text-[var(--muted)] sm:inline">/ Course workspace</span><div className="workspace-topbar-right"><ThemeToggle/></div></header>
      <div className="mx-auto max-w-7xl px-4 py-8 sm:px-9 sm:py-10">
        <header className="mb-7">
          <Link
            href="/"
            className="inline-flex items-center gap-2 text-sm text-[var(--muted)] transition hover:text-[var(--foreground)]"
          >
            ← Back to dashboard
          </Link>

          <div className="mt-6 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
            <div>
              <p className="text-xs text-[var(--muted)]">
                Course workspace
              </p>

              <h1 className="mt-2 text-3xl font-semibold tracking-tight sm:text-4xl">
                {course?.name || "Loading..."}
              </h1>

              {course?.code && (
                <p className="mt-2 text-[var(--muted)]">
                  {course.code}
                </p>
              )}
            </div>

            <div className="w-fit rounded-md border border-[var(--border)] bg-[var(--panel)] px-4 py-3 text-sm">
              <span className="font-medium text-[var(--foreground)]">
                {readyDocumentCount}
              </span>
              <span className="ml-2 text-[var(--muted)]">
                {readyDocumentCount === 1
                  ? "document"
                  : "documents"}
              </span>

              {processingDocumentCount > 0 && (
                <span className="ml-2 text-[var(--warning)]">
                  · {processingDocumentCount} processing
                </span>
              )}
            </div>
          </div>
        </header>

        {error && (
          <div className="mb-6 rounded-md border border-[var(--danger-border)] bg-[var(--danger-bg)] p-4 text-[var(--danger)]">
            {error}
          </div>
        )}

        <div className="grid gap-5 lg:grid-cols-[310px_minmax(0,1fr)]">
          <aside className="space-y-6">
            <section className="rounded-lg border border-[var(--border)] bg-[var(--panel)] p-6">
              <h2 className="font-semibold">
                Course material
              </h2>

              <form
                onSubmit={handleUpload}
                className="mt-5 space-y-4"
              >
                <input
                  type="file"
                  accept="application/pdf"
                  onChange={(event) =>
                    setSelectedFile(
                      event.target.files?.[0] ||
                        null,
                    )
                  }
                  className="block w-full text-sm text-[var(--muted)]"
                />

                <button
                  disabled={
                    uploading || !selectedFile
                  }
                  className="w-full rounded-md bg-[var(--brand)] px-4 py-3 font-medium text-[var(--on-brand)] disabled:opacity-40"
                >
                  {uploading
                    ? "Uploading..."
                    : "Upload PDF"}
                </button>
              </form>

              <div className="mt-7 space-y-3">
                {documents.length === 0 && (
                  <p className="text-sm text-[var(--muted)]">
                    No documents uploaded yet.
                  </p>
                )}

                {documents.map((document) => (
                  <div
                    key={document.id}
                    className="rounded-md border border-[var(--border)] bg-[var(--background)] p-4"
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium">
                          {document.filename}
                        </p>

                        {document.status === "ready" && (
                          <p className="mt-1 text-xs text-[var(--muted)]">
                            {document.page_count} pages · ready
                          </p>
                        )}

                        {document.status === "processing" && (
                          <p className="mt-1 text-xs text-[var(--warning)]">
                            Processing...
                          </p>
                        )}

                        {document.status === "failed" && (
                          <p className="mt-1 text-xs text-[var(--danger)]">
                            Processing failed
                          </p>
                        )}
                      </div>

                      <button
                        type="button"
                        onClick={() =>
                          handleDeleteDocument(
                            document.id,
                          )
                        }
                        disabled={
                          document.status ===
                          "processing"
                        }
                        className="shrink-0 text-xs text-[var(--muted)] transition hover:text-[var(--danger)] disabled:cursor-not-allowed disabled:opacity-30"
                      >
                        Delete
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </section>
          </aside>

          <div className="space-y-4">
            <nav className="flex flex-wrap gap-1 border-b border-[var(--border)] pb-2">
              {tabs.map((tab) => (
                <button
                  key={tab.id}
                  onClick={() =>
                    setActiveTab(tab.id)
                  }
                  className={`rounded-md px-4 py-2 text-sm font-medium transition ${
                    activeTab === tab.id
                      ? "bg-[var(--accent-soft)] text-[var(--accent)]"
                      : "text-[var(--muted)] hover:bg-[var(--hover)] hover:text-[var(--foreground)]"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </nav>

            <section className="rounded-lg border border-[var(--border)] bg-[var(--panel)] p-6">
              {activeTab === "ask" && (
                <>
                  <h2 className="text-xl font-semibold">
                    Ask CampusAI
                  </h2>

                  <p className="mt-2 text-sm text-[var(--muted)]">
                    Answers are grounded in the documents
                    uploaded to this course.
                  </p>

                  <form
                    onSubmit={handleQuestion}
                    className="mt-6"
                  >
                    <textarea
                      value={question}
                      onChange={(event) =>
                        setQuestion(
                          event.target.value,
                        )
                      }
                      placeholder="Ask a question about your course material…"
                      rows={4}
                      className="w-full resize-none rounded-md border border-[var(--border-strong)] bg-[var(--background)] px-4 py-3 outline-none focus:border-[var(--focus)]"
                    />

                    <button
                      disabled={asking}
                      className="mt-3 rounded-md bg-[var(--brand)] px-5 py-3 font-medium text-[var(--on-brand)] disabled:opacity-50"
                    >
                      {asking
                        ? "Thinking..."
                        : "Ask CampusAI"}
                    </button>
                  </form>

                  {answer && (
                    <div className="mt-8 border-t border-[var(--border)] pt-8">
                      <h3 className="font-semibold">
                        Answer
                      </h3>

                      <p className="mt-4 whitespace-pre-wrap leading-7 text-[var(--foreground)]">
                        {answer}
                      </p>

                      {sources.length > 0 && (
                        <div className="mt-8">
                          <h3 className="text-sm font-semibold uppercase tracking-wide text-[var(--muted)]">
                            Sources
                          </h3>

                          <div className="mt-3 space-y-2">
                            {sources.map(
                              (
                                source,
                                index,
                              ) => (
                                <div
                                  key={
                                    source.chunk_id
                                  }
                                  className="rounded-md border border-[var(--border)] bg-[var(--background)] p-4"
                                >
                                  <p className="text-sm">
                                    Source{" "}
                                    {index + 1}
                                  </p>

                                  <p className="mt-1 text-sm text-[var(--muted)]">
                                    {
                                      source.filename
                                    }{" "}
                                    · Page{" "}
                                    {
                                      source.page_number
                                    }
                                  </p>
                                </div>
                              ),
                            )}
                          </div>
                        </div>
                      )}
                    </div>
                  )}
                </>
              )}

              {activeTab ===
                "flashcards" && (
                <FlashcardsPanel
                  courseId={courseId}
                />
              )}

              {activeTab === "quiz" && (
                <QuizPanel
                  courseId={courseId}
                />
              )}

              {activeTab ===
                "progress" && (
                <ProgressPanel
                  courseId={courseId}
                />
              )}
            </section>
          </div>
        </div>
      </div>
    </main>
  );
}
