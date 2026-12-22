"use client";
import { useSyncExternalStore } from "react";

function subscribe(update: () => void) {
  window.addEventListener("online", update);
  window.addEventListener("offline", update);
  return () => {
    window.removeEventListener("online", update);
    window.removeEventListener("offline", update);
  };
}

export default function ConnectionNotice() {
  const online = useSyncExternalStore(subscribe, () => navigator.onLine, () => true);
  return online ? null : <p role="status" className="workspace-message">You’re offline. Reconnect to sync course materials and use study tools.</p>;
}
