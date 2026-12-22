import Link from "next/link";
import { ThemeToggle } from "@/components/ThemeProvider";
import IngestionExplorer from "./IngestionExplorer";

export const metadata = { title: "Durable ingestion" };
const repo = "https://github.com/SohamxP/campus-ai/blob/2337e6e";

const evidenceLinks = [
  ["Queue report (eval_m5)", "benchmarks/eval_m5/durable_queue_report.json"],
  ["Queue schema (002)", "ai-service/sql/002_ingestion_queue.sql"],
  ["Lifecycle schema (003)", "ai-service/sql/003_document_lifecycle.sql"],
  ["Queue–lifecycle link (004)", "ai-service/sql/004_queue_lifecycle_link.sql"],
  ["Queue implementation", "ai-service/app/worker/queue.py"],
  ["Lifecycle implementation", "ai-service/app/db/lifecycle.py"],
  ["Worker runner", "ai-service/app/worker/runner.py"],
  ["Queue benchmark script", "ai-service/evaluation/benchmark_queue.py"],
] as const;

export default function IngestionLab() {
  return (
    <>
      <header className="workspace-topbar">
        <Link href="/engineering-lab" className="lab-link">← Engineering Lab</Link>
        <div className="workspace-topbar-right"><ThemeToggle /></div>
      </header>
      <main className="mx-auto w-full max-w-5xl space-y-8 px-4 py-8 text-sm">
        <header className="space-y-3">
          <p className="text-xs font-medium text-[var(--muted)]">
            Recorded PostgreSQL 17 worker benchmark + deterministic state-machine simulations
          </p>
          <h1 className="text-3xl font-semibold tracking-tight">Durable ingestion and document lifecycle</h1>
          <p className="max-w-3xl text-[var(--muted)] leading-6">
            Inspect measured queue throughput and SIGKILL lease recovery from independent OS worker processes, then step through deterministic simulations of fencing, retries, atomic version publication and index rollback.
          </p>
        </header>
        <IngestionExplorer />
        <nav aria-label="Experiment evidence" className="flex flex-wrap gap-x-5 gap-y-2 border-t border-[var(--border)] pt-4">
          <a className="lab-link" href="/lab/ingestion.json">Raw explorer data</a>
          {evidenceLinks.map(([label, path]) => (
            <a className="lab-link" key={path} href={`${repo}/${path}`}>{label}</a>
          ))}
        </nav>
      </main>
    </>
  );
}
