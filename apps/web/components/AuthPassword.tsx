"use client";
import { useState } from "react";
import { authInput, authLink } from "./AuthShell";

export default function AuthPassword({ id, label, value, onChange, isNew, disabled }: { id: string; label: string; value: string; onChange: (value: string) => void; isNew?: boolean; disabled: boolean }) {
  const [visible, setVisible] = useState(false);
  return <div>
    <div className="mb-2 flex items-center justify-between gap-2">
      <label htmlFor={id} className="text-sm text-[var(--foreground)]">{label}</label>
      <button type="button" className={authLink} aria-pressed={visible} aria-label={`${visible ? "Hide" : "Show"} ${label.toLowerCase()}`} onClick={() => setVisible(!visible)}>{visible ? "Hide" : "Show"}</button>
    </div>
    <input id={id} name={id} required type={visible ? "text" : "password"} autoComplete={isNew ? "new-password" : "current-password"} value={value} onChange={(event) => onChange(event.target.value)} disabled={disabled} className={authInput} />
  </div>;
}
