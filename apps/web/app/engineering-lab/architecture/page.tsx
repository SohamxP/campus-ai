import Link from "next/link";
import { ThemeToggle } from "@/components/ThemeProvider";
import ArchitectureExplorer from "./ArchitectureExplorer";

export const metadata = { title: "Architecture and case study" };
const repo = "https://github.com/SohamxP/campus-ai/blob/2337e6e";

const docLinks = [
  ["Engineering case study", "docs/ENGINEERING_CASE_STUDY.md"],
  ["Migration & rollout guide", "docs/MIGRATION_AND_ROLLOUT.md"],
  ["Reproducibility guide", "docs/REPRODUCIBILITY.md"],
  ["Human review protocol", "docs/HUMAN_REVIEW_PROTOCOL.md"],
  ["Dataset card", "benchmarks/datasets/DATASET_CARD.md"],
] as const;

export default function ArchitectureLab() {
  return (
    <>
      <header className="workspace-topbar">
        <Link href="/engineering-lab" className="lab-link">← Engineering Lab</Link>
        <div className="workspace-topbar-right"><ThemeToggle /></div>
      </header>
      <main className="mx-auto w-full max-w-5xl space-y-8 px-4 py-8 text-sm">
        <header className="space-y-3">
          <p className="text-xs font-medium text-[var(--muted)]">
            Grounded in repository source · Single-machine benchmarked · Opt-in rollout flags documented
          </p>
          <h1 className="text-3xl font-semibold tracking-tight">Architecture and engineering case study</h1>
          <p className="max-w-3xl text-[var(--muted)] leading-6">
            Trace end-to-end request, ingestion, recovery and tenant-isolation flows across CampusAI&apos;s real services, inspect component source files, and review measured decisions, rejected approaches and feature-flag defaults.
          </p>
        </header>
        <ArchitectureExplorer />
        <nav aria-label="Architecture documentation" className="flex flex-wrap gap-x-5 gap-y-2 border-t border-[var(--border)] pt-4">
          {docLinks.map(([label, path]) => (
            <a className="lab-link" key={path} href={`${repo}/${path}`}>{label}</a>
          ))}
        </nav>
      </main>
    </>
  );
}
