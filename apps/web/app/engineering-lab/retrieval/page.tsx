import Link from "next/link";
import { ThemeToggle } from "@/components/ThemeProvider";
import RankingExplorer from "./RankingExplorer";

export const metadata = {title: "Retrieval and ranking"};
const repo = "https://github.com/SohamxP/campus-ai/blob/2337e6e";

export default function RetrievalLab() {
  return <>
    <header className="workspace-topbar"><Link href="/engineering-lab" className="lab-link">← Engineering Lab</Link><ThemeToggle/></header>
    <main className="mx-auto w-full max-w-5xl space-y-8 px-4 py-8 text-sm">
      <header><h1 className="text-3xl font-semibold tracking-tight">Retrieval and ranking</h1>
        <p className="mt-2 text-[var(--muted)]">Inspect the passages each method returns, then compare quality and latency on held-out SciFact queries.</p></header>
      <RankingExplorer/>
      <nav aria-label="Experiment evidence" className="flex flex-wrap gap-4 border-t border-[var(--border)] pt-4">
        <a className="lab-link" href="/lab/retrieval.json">Raw explorer data</a>
        {Object.entries({"Original report":"benchmarks/eval_m3/retrieval_optimization_report.json","Evaluation script":"ai-service/evaluation/optimize_retrieval.py","Dataset card":"benchmarks/datasets/DATASET_CARD.md","Reproducibility guide":"docs/REPRODUCIBILITY.md"}).map(([label,path])=><a className="lab-link" key={path} href={repo+"/"+path}>{label}</a>)}
      </nav>
    </main>
  </>;
}
