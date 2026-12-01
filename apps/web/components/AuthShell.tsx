import type { ReactNode } from "react";
import { CampusMark } from "./WorkspaceIcon";
import { ThemeToggle } from "./ThemeProvider";

export const authInput = "w-full rounded-md border border-[var(--border-strong)] bg-[var(--background)] px-4 py-3 text-[var(--foreground)] outline-none focus:border-[var(--focus)] focus:ring-1 focus:ring-[var(--focus)] disabled:opacity-50";
export const authButton = "w-full rounded-md bg-[var(--brand)] px-5 py-3 font-medium text-[var(--on-brand)] disabled:opacity-50";
export const authLink = "text-sm text-[var(--foreground)] underline underline-offset-4 hover:text-[var(--foreground)] disabled:opacity-50";

export default function AuthShell({ title, description, children }: { title: string; description: string; children: ReactNode }) {
  return (
    <main className="min-h-screen bg-[var(--background)] text-[var(--foreground)]"><header className="workspace-topbar"><div className="flex items-center gap-2 font-semibold text-[var(--foreground)]"><CampusMark/>CampusAI</div><div className="workspace-topbar-right"><ThemeToggle/></div></header>
      <div className="mx-auto flex min-h-[calc(100dvh-64px)] max-w-md items-center px-5 py-10">
        <div className="w-full rounded-lg border border-[var(--border)] bg-[var(--panel)] p-6 sm:p-8">
          <p className="text-xs font-medium text-[var(--accent)]">Your study workspace</p>
          <h1 className="mt-3 text-3xl font-semibold">{title}</h1>
          <p className="mt-2 text-sm text-[var(--muted)]">{description}</p>
          {children}
        </div>
      </div>
    </main>
  );
}
