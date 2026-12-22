"use client";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import WorkspaceIcon from "./WorkspaceIcon";

type Theme = "light" | "dark";
const ThemeContext = createContext<{theme: Theme; toggle: () => void}>({theme: "light", toggle: () => {}});
export function ThemeProvider({children}: {children: ReactNode}) {
  const [theme, setTheme] = useState<Theme>("light");
  useEffect(() => {
    let saved: Theme = "light";
    try { if (localStorage.getItem("campusai-theme") === "dark") saved = "dark"; } catch {}
    document.documentElement.dataset.theme = saved;
    setTheme(saved);
  }, []);
  function toggle() {
    const next = theme === "light" ? "dark" : "light";
    document.documentElement.dataset.theme = next;
    setTheme(next);
    try { localStorage.setItem("campusai-theme", next); } catch {}
  }
  return <ThemeContext.Provider value={{theme, toggle}}>{children}</ThemeContext.Provider>;
}
export function ThemeToggle({label = false}: {label?: boolean}) {
  const {theme, toggle} = useContext(ThemeContext);
  const title = theme === "light" ? "Dark mode" : "Light mode";
  return <button type="button" className={label ? "workspace-nav-item" : "workspace-icon-button"} aria-label={title} title={title} onClick={toggle}><WorkspaceIcon name={theme === "light" ? "moon" : "sun"}/>{label && <span>{title}</span>}</button>;
}
