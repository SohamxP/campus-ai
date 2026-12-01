"use client";

import { type FormEvent, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { supabase } from "@/lib/supabase";
import { authError, cooldownMs, isPrivateAccountError, normalizeEmail, resendMessage, resetMessage, secondsRemaining, signupMessage, validateNewPassword } from "@/lib/auth-flow.mjs";
import AuthShell, { authButton, authInput, authLink } from "@/components/AuthShell";
import AuthPassword from "@/components/AuthPassword";

type Mode = "login" | "signup" | "forgot" | "resend";
const copy: Record<Mode, {title: string; description: string; action: string}> = {
  login: { title: "Welcome back", description: "Sign in to continue studying.", action: "Sign in" },
  signup: { title: "Create your account", description: "Save your courses and study progress.", action: "Create account" },
  forgot: { title: "Reset your password", description: "Enter your email to request a secure reset link.", action: "Send reset link" },
  resend: { title: "Confirm your email", description: "Request another confirmation link.", action: "Resend confirmation" },
};

export default function AuthPage() {
  const router = useRouter();
  const [mode, setMode] = useState<Mode>("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [deadline, setDeadline] = useState(0);
  const [now, setNow] = useState(0);
  const inFlight = useRef(false);
  const remaining = secondsRemaining(deadline, now);
  const emailAction = mode !== "login";

  useEffect(() => {
    let active = true;
    void supabase.auth.getSession().then(({ data }) => {
      if (active && data.session) router.replace("/");
    }).catch(() => { /* form remains available if session lookup fails */ });
    return () => { active = false; };
  }, [router]);

  useEffect(() => {
    if (!deadline) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [deadline]);

  function switchMode(next: Mode) {
    if (inFlight.current) return;
    setMode(next); setPassword(""); setConfirmation(""); setError(""); setMessage("");
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (inFlight.current || (emailAction && Date.now() < deadline)) return;
    setError(""); setMessage("");
    const address = normalizeEmail(email);
    if (!address) { setError("Enter your email address."); return; }
    if (mode === "signup") {
      const issue = validateNewPassword(password, confirmation);
      if (issue) { setError(issue); return; }
    }
    inFlight.current = true; setLoading(true);
    try {
      if (mode === "login") {
        const { error } = await supabase.auth.signInWithPassword({ email: address, password });
        if (error) throw error;
        router.replace("/"); router.refresh(); return;
      }
      const start = Date.now(); setNow(start); setDeadline(start + cooldownMs);
      const emailRedirectTo = new URL("/auth", window.location.origin).href;
      if (mode === "signup") {
        const { data, error } = await supabase.auth.signUp({ email: address, password, options: { emailRedirectTo } });
        if (error && !isPrivateAccountError(error)) throw error;
        if (data?.session) { router.replace("/"); router.refresh(); return; }
        setMessage(signupMessage);
      } else if (mode === "forgot") {
        const { error } = await supabase.auth.resetPasswordForEmail(address, { redirectTo: new URL("/auth/reset-password", window.location.origin).href });
        if (error && !isPrivateAccountError(error)) throw error;
        setMessage(resetMessage);
      } else {
        const { error } = await supabase.auth.resend({ type: "signup", email: address, options: { emailRedirectTo } });
        if (error && !isPrivateAccountError(error)) throw error;
        setMessage(resendMessage);
      }
      setPassword(""); setConfirmation("");
    } catch (err) { setError(authError(err)); }
    finally { inFlight.current = false; setLoading(false); }
  }

  return <AuthShell title={copy[mode].title} description={copy[mode].description}>
    <form onSubmit={handleSubmit} className="mt-8 space-y-4" aria-busy={loading}>
      <div>
        <label htmlFor="email" className="mb-2 block text-sm text-[var(--foreground)]">Email</label>
        <input id="email" name="email" type="email" autoComplete="email" required value={email} onChange={(event) => setEmail(event.target.value)} disabled={loading} className={authInput} />
      </div>
      {(mode === "login" || mode === "signup") && <AuthPassword key={mode} id="password" label="Password" value={password} onChange={setPassword} isNew={mode === "signup"} disabled={loading} />}
      {mode === "signup" && <>
        <p className="text-xs text-[var(--muted)]">Use at least 12 characters. A unique passphrase works well.</p>
        <AuthPassword id="confirmation" label="Confirm password" value={confirmation} onChange={setConfirmation} isNew disabled={loading} />
      </>}
      {error && <p role="alert" className="text-sm text-[var(--danger)]">{error}</p>}
      {message && <p role="status" className="text-sm text-[var(--success)]">{message}</p>}
      <button disabled={loading || (emailAction && remaining > 0)} className={authButton}>{loading ? "Please wait…" : emailAction && remaining > 0 ? `Try again in ${remaining}s` : copy[mode].action}</button>
    </form>
    <div className="mt-6 flex flex-col items-start gap-3">
      {mode !== "login" && <button type="button" disabled={loading} className={authLink} onClick={() => switchMode("login")}>Back to sign in</button>}
      {mode === "login" && <button type="button" disabled={loading} className={authLink} onClick={() => switchMode("signup")}>Need an account? Sign up</button>}
      {mode !== "forgot" && <button type="button" disabled={loading} className={authLink} onClick={() => switchMode("forgot")}>Forgot password?</button>}
      {mode !== "resend" && <button type="button" disabled={loading} className={authLink} onClick={() => switchMode("resend")}>Resend confirmation email</button>}
    </div>
  </AuthShell>;
}
