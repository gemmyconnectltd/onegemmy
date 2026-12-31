"use client";

import { useEffect } from "react";

/** Runs `onFound` once when the page was opened with `?{name}=1` (e.g. Getting started's "Import your products" link
 *  opens the import window), then drops the flag from the address so a refresh or Back doesn't open it again. */
export function useUrlFlag(name: string, onFound: () => void, enabled = true) {
  useEffect(() => {
    if (!enabled) return;
    const url = new URL(window.location.href);
    if (url.searchParams.get(name) !== "1") return;
    url.searchParams.delete(name);
    window.history.replaceState(window.history.state, "", url);
    onFound();
  }, [name, onFound, enabled]);
}
