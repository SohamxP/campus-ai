import Link from "next/link";
import { CampusMark } from "@/components/WorkspaceIcon";
import { ThemeToggle } from "@/components/ThemeProvider";
import retrievalData from "@/public/lab/retrieval.json";
import vectorsData from "@/public/lab/vectors.json";
import ingestionData from "@/public/lab/ingestion.json";
import reliabilityData from "@/public/lab/reliability.json";

export const metadata = { title: "Engineering Lab" };

const source = "https://github.com/SohamxP/campus-ai/blob/2337e6e";

const rrf = retrievalData.leaderboard.find((r) => r.name === "hybrid_rrf_tuned")!;
const hnsw17k = vectorsData.semantic.workloads[0].configs.find((c) => c.label === "hnsw_ef20")!;
const queue4x2 = ingestionData.runs.find((r) => r.workers === 4)!;
const overload = reliabilityData.retrieval_unpooled.phases.find((p) => p.name === "overload_100rps")!;

const highlights = [
  {
    label: "Hybrid retrieval (SciFact test)",
    value: rrf.ndcg_at_k[10].toFixed(4),
    note: `nDCG@10 · p95 ${rrf.latency_ms.p95.toFixed(1)} ms`,
    href: "/engineering-lab/retrieval",
  },
  {
    label: "Vector search (17K real)",
    value: hnsw17k.recall10_vs_exact.toFixed(4),
    note: `ANN Recall@10 · ${hnsw17k.latency_ms.p95.toFixed(3)} ms p95`,
    href: "/engineering-lab/vectors",
  },
  {
    label: "Durable queue (synthetic 4×2)",
    value: `${queue4x2.throughput_jobs_per_sec.toFixed(1)}/s`,
    note: "0 duplicate chunks · SIGKILL safe",
    href: "/engineering-lab/ingestion",
  },
  {
    label: "Overload control (100 RPS)",
    value: `${overload.errors_5xx_or_timeout} 5xx`,
    note: `${overload.shed_429} clean 429s · recovered at 10 RPS`,
    href: "/engineering-lab/reliability",
  },
];

const experiments = [
  ["Architecture and case study", "Trace ingestion, Q&A streaming, crash recovery and RLS isolation across source files and opt-in flags.", "/engineering-lab/architecture"],
  ["Retrieval and ranking", "Compare lexical, dense, hybrid RRF and cross-encoder rankings on held-out queries.", "/engineering-lab/retrieval"],
  ["Vector search", "Explore exact scan, IVFFlat and HNSW Pareto frontiers across semantic, jittered and synthetic stress workloads.", "/engineering-lab/vectors"],
  ["Durable ingestion", "Inspect measured queue throughput, SIGKILL recovery and deterministic lifecycle state machines.", "/engineering-lab/ingestion"],
  ["Reliability and security", "Examine retrieval saturation, SLO goodput, pooling, cache epochs, DB kill recovery and RLS isolation.", "/engineering-lab/reliability"],
];

export default function EngineeringLab() {
  return <>
    <header className="workspace-topbar">
      <span className="flex items-center gap-2 font-semibold"><CampusMark/>CampusAI</span>
      <div className="workspace-topbar-right"><Link className="lab-link" href="/">Study workspace</Link><ThemeToggle/></div>
    </header>
    <main className="mx-auto w-full max-w-4xl px-5 py-10">
      <p className="text-xs font-medium text-[var(--muted)]">Single-machine local benchmarks · Apple M4 (16 GB) · Offline models · $0 API spend</p>
      <h1 className="mt-2 text-3xl font-semibold tracking-tight">Engineering Lab</h1>
      <p className="mt-3 max-w-2xl text-sm leading-6 text-[var(--muted)]">Explore how CampusAI retrieves grounded course passages, indexes vectors, processes documents durably and sheds overload safely — backed directly by committed benchmark artifacts and source code.</p>

      <section aria-label="Headline recorded metrics" className="mt-7 grid grid-cols-2 gap-3 lg:grid-cols-4">
        {highlights.map((item) => (
          <Link key={item.label} href={item.href} className="rounded-md border border-[var(--border)] bg-[var(--panel)] p-3.5 hover:border-[var(--border-strong)] transition-colors">
            <p className="text-[11px] font-medium text-[var(--muted)]">{item.label}</p>
            <p className="mt-1 text-2xl font-semibold tracking-tight tabular-nums">{item.value}</p>
            <p className="mt-1 text-[11px] text-[var(--muted)] tabular-nums">{item.note}</p>
          </Link>
        ))}
      </section>

      <h2 className="mt-9 mb-2 text-sm font-semibold">Interactive laboratories</h2>
      <ul className="divide-y divide-[var(--border)] border-y border-[var(--border)]">
        {experiments.map(([title, description, path]) => <li key={path} className="py-4">
          <Link className="lab-link font-semibold" href={path}>{title} →</Link>
          <p className="mt-1 text-sm text-[var(--muted)]">{description}</p>
        </li>)}
      </ul>
      <nav aria-label="Engineering documentation" className="mt-6 flex flex-wrap gap-5">
        <a className="lab-link" href={source + "/docs/ENGINEERING_CASE_STUDY.md"}>Case study</a>
        <a className="lab-link" href={source + "/docs/REPRODUCIBILITY.md"}>Reproduce the experiments</a>
        <a className="lab-link" href={source + "/docs/MIGRATION_AND_ROLLOUT.md"}>Migration &amp; rollout flags</a>
      </nav>
    </main>
  </>;
}
