import type { ReactNode } from "react";

export const authInput = "w-full rounded-xl border border-zinc-700 bg-zinc-950 px-4 py-3 text-white outline-none focus:border-zinc-400 focus:ring-1 focus:ring-zinc-400 disabled:opacity-50";
export const authButton = "w-full rounded-xl bg-white px-5 py-3 font-medium text-black disabled:opacity-50";
export const authLink = "text-sm text-zinc-300 underline underline-offset-4 hover:text-white disabled:opacity-50";

export default function AuthShell({ title, description, children }: { title: string; description: string; children: ReactNode }) {
  return (
    <main className="min-h-screen bg-zinc-950 text-white">
      <div className="mx-auto flex min-h-screen max-w-md items-center px-5 py-10">
        <div className="w-full rounded-2xl border border-zinc-800 bg-zinc-900 p-6 sm:p-8">
          <p className="text-sm uppercase tracking-[0.2em] text-zinc-400">CampusAI</p>
          <h1 className="mt-3 text-3xl font-semibold">{title}</h1>
          <p className="mt-2 text-sm text-zinc-400">{description}</p>
          {children}
        </div>
      </div>
    </main>
  );
}
