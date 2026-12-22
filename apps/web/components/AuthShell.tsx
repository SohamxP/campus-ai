import Link from "next/link";
import type { ReactNode } from "react";
import { CampusMark } from "./WorkspaceIcon";
import { ThemeToggle } from "./ThemeProvider";

export const authInput = "w-full rounded-md border border-[var(--border-strong)] bg-[var(--panel)] px-3 py-2.5 text-[var(--foreground)] outline-none focus:border-[var(--focus)] focus:ring-1 focus:ring-[var(--focus)] disabled:opacity-50";
export const authButton = "w-full rounded-md bg-[var(--brand)] px-4 py-2.5 font-medium text-[var(--on-brand)] hover:bg-[var(--brand-hover)] disabled:opacity-50";
export const authLink = "text-sm text-[var(--accent)] underline-offset-4 hover:underline disabled:opacity-50";

export default function AuthShell({ title, description, children }: { title: string; description: string; children: ReactNode }) {
  return <main className="index-auth-shell">
    <header className="workspace-topbar"><div className="flex items-center gap-2 font-semibold text-[var(--foreground)]"><CampusMark/>CampusAI</div><div className="workspace-topbar-right"><Link href="/engineering-lab" className="lab-link">Engineering Lab</Link><ThemeToggle/></div></header>
    <div className="index-auth-content">
      <h1>{title}</h1>
      <p className="mt-2 text-sm leading-6 text-[var(--muted)]">{description}</p>
      {children}
    </div>
  </main>;
}
