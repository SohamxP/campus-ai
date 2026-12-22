import Link from "next/link";
import { ThemeToggle } from "@/components/ThemeProvider";
import ReliabilityExplorer from "./ReliabilityExplorer";

export const metadata = { title: "Reliability and security" };
const repo = "https://github.com/SohamxP/campus-ai/blob/2337e6e";

const evidenceLinks = [
  ["Retrieval saturation (eval_m8b)", "benchmarks/eval_m8b/retrieval_saturation_report.json"],
  ["Pooled + per-user run (eval_m8b_pooled)", "benchmarks/eval_m8b_pooled/retrieval_saturation_report.json"],
  ["Health/root baseline (eval_m8)", "benchmarks/eval_m8/load_and_reliability_report.json"],
  ["RLS & runtime role DDL (005)", "ai-service/sql/005_rls_and_runtime_reliability.sql"],
  ["Cache epoch DDL (006)", "ai-service/sql/006_cache_epochs.sql"],
  ["Connection pool module", "ai-service/app/db/database.py"],
  ["Saturation benchmark script", "ai-service/evaluation/benchmark_retrieval_saturation.py"],
  ["Reproducibility guide", "docs/REPRODUCIBILITY.md"],
] as const;

export default function ReliabilityLab() {
  return (
    <>
      <header className="workspace-topbar">
        <Link href="/engineering-lab" className="lab-link">← Engineering Lab</Link>
        <div className="workspace-topbar-right"><ThemeToggle /></div>
      </header>
      <main className="mx-auto w-full max-w-5xl space-y-8 px-4 py-8 text-sm">
        <header className="space-y-3">
          <p className="text-xs font-medium text-[var(--muted)]">
            Recorded local PostgreSQL 17 · RS256 JWKS · campusai_app_login (NOBYPASSRLS)
          </p>
          <h1 className="text-3xl font-semibold tracking-tight">Reliability, security and performance</h1>
          <p className="max-w-3xl text-[var(--muted)] leading-6">
            Examine authenticated hybrid-retrieval saturation, SLO goodput, admission shedding, connection pooling, cross-process cache invalidation, database fault recovery and row-level tenant isolation.
          </p>
        </header>
        <ReliabilityExplorer />
        <nav aria-label="Experiment evidence" className="flex flex-wrap gap-x-5 gap-y-2 border-t border-[var(--border)] pt-4">
          <a className="lab-link" href="/lab/reliability.json">Raw explorer data</a>
          {evidenceLinks.map(([label, path]) => (
            <a className="lab-link" key={path} href={`${repo}/${path}`}>{label}</a>
          ))}
        </nav>
      </main>
    </>
  );
}
