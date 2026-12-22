import Link from "next/link";
import { ThemeToggle } from "@/components/ThemeProvider";
import VectorExplorer from "./VectorExplorer";

export const metadata = { title: "Vector search" };
const repo = "https://github.com/SohamxP/campus-ai/blob/2337e6e";

const evidenceLinks = [
  ["Semantic report (eval_m4_semantic)", "benchmarks/eval_m4_semantic/pgvector_semantic_report.json"],
  ["Synthetic stress report (eval_m4)", "benchmarks/eval_m4/pgvector_scaling_report.json"],
  ["Semantic benchmark script", "ai-service/evaluation/benchmark_pgvector_semantic.py"],
  ["Synthetic benchmark script", "ai-service/evaluation/benchmark_pgvector.py"],
  ["AI schema DDL", "ai-service/sql/001_ai_schema.sql"],
  ["Reproducibility guide", "docs/REPRODUCIBILITY.md"],
] as const;

export default function VectorLab() {
  return (
    <>
      <header className="workspace-topbar">
        <Link href="/engineering-lab" className="lab-link">← Engineering Lab</Link>
        <div className="workspace-topbar-right"><ThemeToggle /></div>
      </header>
      <main className="mx-auto w-full max-w-5xl space-y-8 px-4 py-8 text-sm">
        <header className="space-y-3">
          <p className="text-xs font-medium text-[var(--muted)]">
            Recorded local PostgreSQL 17.10 · pgvector 1.0.0 · Apple M4 (16 GB unified memory)
          </p>
          <h1 className="text-3xl font-semibold tracking-tight">Vector search</h1>
          <p className="max-w-3xl text-[var(--muted)] leading-6">
            Compare exact sequential scan, IVFFlat and HNSW indexes across semantic passage embeddings, jittered manifold copies and synthetic worst-case vectors.
          </p>
        </header>
        <VectorExplorer />
        <nav aria-label="Experiment evidence" className="flex flex-wrap gap-x-5 gap-y-2 border-t border-[var(--border)] pt-4">
          <a className="lab-link" href="/lab/vectors.json">Raw explorer data</a>
          {evidenceLinks.map(([label, path]) => (
            <a className="lab-link" key={path} href={`${repo}/${path}`}>{label}</a>
          ))}
        </nav>
      </main>
    </>
  );
}
