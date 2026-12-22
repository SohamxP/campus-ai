import Link from "next/link";
import { CampusMark } from "@/components/WorkspaceIcon";
import { ThemeToggle } from "@/components/ThemeProvider";

export const metadata = { title: "Engineering Lab" };

const source = "https://github.com/SohamxP/campus-ai/blob/2337e6e";
const experiments = [
  ["Retrieval and ranking", "Compare lexical, dense and hybrid rankings on held-out queries.", "/engineering-lab/retrieval"],
  ["Vector search", "Inspect the agreement between approximate and exact nearest neighbors on semantic passages.", "benchmarks/eval_m4_semantic/pgvector_semantic_report.json"],
  ["Durable ingestion", "Follow queue throughput and worker recovery in the local ingestion experiments.", "benchmarks/eval_m5/durable_queue_report.json"],
  ["Retrieval under load", "Examine accepted requests, overload rejection and recovery during authenticated retrieval.", "benchmarks/eval_m8b/retrieval_saturation_report.json"],
];

export default function EngineeringLab() {
  return <>
    <header className="workspace-topbar">
      <span className="flex items-center gap-2 font-semibold"><CampusMark/>CampusAI</span>
      <div className="workspace-topbar-right"><Link className="lab-link" href="/">Study workspace</Link><ThemeToggle/></div>
    </header>
    <main className="mx-auto w-full max-w-3xl px-5 py-10">
      <h1 className="text-3xl font-semibold tracking-tight">Engineering Lab</h1>
      <p className="mt-3 max-w-xl text-sm leading-6 text-[var(--muted)]">Explore how CampusAI finds course passages, processes documents and handles concurrent questions through recorded local experiments.</p>
      <h2 className="mt-8 mb-2 text-sm font-semibold">Experiments</h2>
      <ul className="divide-y divide-[var(--border)] border-y border-[var(--border)]">
        {experiments.map(([title, description, path]) => <li key={path} className="py-4">
          {path.startsWith("/")?<Link className="lab-link font-semibold" href={path}>{title} →</Link>:<a className="lab-link font-semibold" href={source + "/" + path}>{title} <span aria-hidden="true">↗</span></a>}
          <p className="mt-1 text-sm text-[var(--muted)]">{description}</p>
        </li>)}
      </ul>
      <nav aria-label="Engineering documentation" className="mt-5 flex flex-wrap gap-5">
        <a className="lab-link" href={source + "/docs/ENGINEERING_CASE_STUDY.md"}>Case study</a>
        <a className="lab-link" href={source + "/docs/REPRODUCIBILITY.md"}>Reproduce the experiments</a>
      </nav>
    </main>
  </>;
}
