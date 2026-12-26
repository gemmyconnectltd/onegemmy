"use client";

import { useSyncExternalStore } from "react";
import { THEME_STORAGE_KEY } from "./theme-script";

/** Website colour theme. "system" follows the visitor's device setting and is the default. */
export type ThemePreference = "light" | "dark" | "system";
const listeners = new Set<() => void>();
const media = () => window.matchMedia("(prefers-color-scheme: dark)");

function readPreference(): ThemePreference {
  try {
    const value = localStorage.getItem(THEME_STORAGE_KEY);
    return value === "light" || value === "dark" ? value : "system";
  } catch {
    return "system";
  }
}

function applyTheme(preference: ThemePreference) {
  const root = document.documentElement;
  const dark = preference === "dark" || (preference === "system" && media().matches);
  // Switch every colour at once: no surface is caught half-way through a hover transition.
  root.classList.add("theme-switching");
  root.classList.toggle("dark", dark);
  requestAnimationFrame(() => requestAnimationFrame(() => root.classList.remove("theme-switching")));
}

export function setThemePreference(preference: ThemePreference) {
  try {
    if (preference === "system") localStorage.removeItem(THEME_STORAGE_KEY);
    else localStorage.setItem(THEME_STORAGE_KEY, preference);
  } catch { /* private mode: the choice lasts for this page only */ }
  applyTheme(preference);
  listeners.forEach(listener => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  const onSystemChange = () => { if (readPreference() === "system") { applyTheme("system"); listener(); } };
  const onStorage = (event: StorageEvent) => { if (event.key === THEME_STORAGE_KEY) { applyTheme(readPreference()); listener(); } };
  media().addEventListener("change", onSystemChange);
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(listener);
    media().removeEventListener("change", onSystemChange);
    window.removeEventListener("storage", onStorage);
  };
}

/** The saved preference and the theme actually shown. Server render assumes "system"/light. */
export function useTheme() {
  const preference = useSyncExternalStore(subscribe, readPreference, () => "system" as ThemePreference);
  const resolved = useSyncExternalStore(subscribe, () => (document.documentElement.classList.contains("dark") ? "dark" : "light"), () => "light" as const);
  return { preference, resolved, setPreference: setThemePreference };
}
