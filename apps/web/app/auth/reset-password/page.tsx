"use client";

import { type FormEvent, useEffect, useRef, useState } from "react";
import { createClient, type SupabaseClient } from "@supabase/supabase-js";
import Link from "next/link";
import AuthShell, { authButton, authLink } from "@/components/AuthShell";
import AuthPassword from "@/components/AuthPassword";
import { authError, recoveryTokens, validateNewPassword } from "@/lib/auth-flow.mjs";

// Use an isolated in-memory client so an expired recovery link cannot change
// the password of a different account already signed in on this browser.
async function openRecovery(): Promise<{ client: SupabaseClient; email: string }> {
  const tokens = recoveryTokens(window.location.hash);
  window.history.replaceState(window.history.state, "", window.location.pathname);
  if (!tokens) throw new Error("Invalid recovery link");
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const key = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;
  if (!url || !key) throw new Error("Missing auth configuration");
  const client = createClient(url, key, { auth: { persistSession: false, autoRefreshToken: false, detectSessionInUrl: false, storageKey: "campusai-recovery" } });
  const { data, error } = await client.auth.setSession(tokens);
  if (error || !data.session || !data.user?.email) throw new Error("Invalid recovery session");
  return { client, email: data.user.email };
}

export default function ResetPasswordPage() {
  const pending = useRef<ReturnType<typeof openRecovery> | null>(null);
  const client = useRef<SupabaseClient | null>(null);
  const inFlight = useRef(false);
  const [status, setStatus] = useState<"checking" | "ready" | "invalid" | "done">("checking");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let active = true;
    pending.current ??= openRecovery();
    void pending.current.then((result) => {
      if (!active) return;
      client.current = result.client; setEmail(result.email); setStatus("ready");
    }).catch(() => { if (active) setStatus("invalid"); });
    return () => { active = false; };
  }, []);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (status !== "ready" || !client.current || inFlight.current) return;
    const issue = validateNewPassword(password, confirmation);
    if (issue) { setError(issue); return; }
    inFlight.current = true; setLoading(true); setError("");
    try {
      const { error } = await client.current.auth.updateUser({ password });
      if (error) throw error;
      setPassword(""); setConfirmation(""); setStatus("done");
      // Password update succeeded even if session cleanup encounters a network error.
      try { await client.current.auth.signOut({ scope: "local" }); } catch { /* isolated session is never persisted */ }
      client.current = null;
    } catch (err) { setError(authError(err)); }
    finally { inFlight.current = false; setLoading(false); }
  }

  return <AuthShell title="Choose a new password" description="Set a unique password for your CampusAI account.">
    {status === "checking" && <p role="status" className="mt-6 text-[var(--foreground)]">Checking recovery link…</p>}
    {status === "invalid" && <p role="alert" className="mt-6 text-sm text-[var(--danger)]">This recovery link is invalid or expired. Return to sign in and request a new password reset email.</p>}
    {status === "done" && <p role="status" className="mt-6 text-sm text-[var(--success)]">Your password has been updated. You can now sign in with the new password.</p>}
    {status === "ready" && <form onSubmit={handleSubmit} className="mt-6 space-y-4" aria-busy={loading}>
      <p className="break-all text-sm text-[var(--foreground)]">Resetting password for {email}</p>
      <AuthPassword id="new-password" label="New password" value={password} onChange={setPassword} isNew disabled={loading} />
      <p className="text-xs text-[var(--muted)]">Use at least 12 characters.</p>
      <AuthPassword id="confirm-password" label="Confirm password" value={confirmation} onChange={setConfirmation} isNew disabled={loading} />
      {error && <p role="alert" className="text-sm text-[var(--danger)]">{error}</p>}
      <button disabled={loading} className={authButton}>{loading ? "Updating…" : "Update password"}</button>
    </form>}
    {!loading && <div className="mt-6"><Link href="/auth" className={authLink}>Back to CampusAI</Link></div>}
  </AuthShell>;
}
