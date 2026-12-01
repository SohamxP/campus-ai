import type { SVGProps } from "react";

export type IconName = "book" | "home" | "clock" | "search" | "plus" | "arrow" | "file" | "more" | "sun" | "moon" | "logout" | "close" | "check" | "menu" | "grid" | "list" | "chart" | "refresh" | "edit" | "trash" | "chevron";
const paths: Record<IconName, React.ReactNode> = {
  book: <><path d="M4 5h7a3 3 0 0 1 3 3v12a4 4 0 0 0-4-3H4z"/><path d="M14 8a3 3 0 0 1 3-3h3v12h-3a3 3 0 0 0-3 3"/></>,
  home: <><path d="m3 10 9-7 9 7v10H3z"/><path d="M9 20v-7h6v7"/></>,
  clock: <><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></>,
  search: <><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4 4"/></>,
  plus: <path d="M12 5v14M5 12h14"/>,
  arrow: <path d="M5 12h14m-6-6 6 6-6 6"/>,
  file: <><path d="M6 3h8l4 4v14H6z"/><path d="M14 3v5h4M9 12h6m-6 4h6"/></>,
  more: <><circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/></>,
  sun: <><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/></>,
  moon: <path d="M20 15.5A9 9 0 0 1 8.5 4a9 9 0 1 0 11.5 11.5Z"/>,
  logout: <><path d="M10 4H4v16h6m4-12 4 4-4 4m-6-4h10"/></>,
  close: <path d="m6 6 12 12M18 6 6 18"/>,
  check: <path d="m5 12 4 4L19 6"/>,
  menu: <path d="M4 6h16M4 12h16M4 18h16"/>,
  grid: <><rect x="4" y="4" width="6" height="6" rx="1"/><rect x="14" y="4" width="6" height="6" rx="1"/><rect x="4" y="14" width="6" height="6" rx="1"/><rect x="14" y="14" width="6" height="6" rx="1"/></>,
  list: <path d="M4 6h16M4 12h16M4 18h16"/>,
  chart: <><path d="M4 3v17h17M8 15l4-5 4 3 4-6"/></>,
  refresh: <><path d="M20 7v5h-5M4 17v-5h5"/><path d="M5 9a8 8 0 0 1 13-4l2 3M4 16l2 3a8 8 0 0 0 13-4"/></>,
  edit: <><path d="m4 16 12-12 4 4L8 20H4zM13 7l4 4"/></>,
  trash: <><path d="M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7"/></>,
  chevron: <path d="m9 5 7 7-7 7"/>,
};
export default function WorkspaceIcon({name,...props}: SVGProps<SVGSVGElement> & {name: IconName}) {
  return <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...props}>{paths[name]}</svg>;
}
export function CampusMark() {
  return <span className="campus-mark" aria-hidden="true"><svg viewBox="0 0 32 32" width="25" height="25" fill="none"><path d="M5 8.5 16 4l11 4.5v15L16 28 5 23.5z" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round"/><path d="M5 8.5 16 13l11-4.5M16 13v15M10 15l2.5 1M19.5 16l2.5-1" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"/></svg></span>;
}
