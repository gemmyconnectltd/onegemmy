"use client";

import { Monitor, Moon, Sun } from "lucide-react";
import { cn } from "@/lib/cn";
import { useTheme, type ThemePreference } from "@/lib/theme";

/** One-click light/dark switch for the header. The icon follows the .dark class, so it is right before hydration. */
export function ThemeToggle({ className = "flex h-10 w-10" }: { className?: string }) {
  const { resolved, setPreference } = useTheme();
  const next = resolved === "dark" ? "light" : "dark";
  const label = `Switch to ${next} mode`;
  return (
    <button
      type="button"
      onClick={() => setPreference(next)}
      aria-label={label}
      title={label}
      className={cn("group relative shrink-0 items-center justify-center overflow-hidden rounded-lg border border-border text-muted transition-colors hover:border-primary/40 hover:bg-primary/5 hover:text-accent", className)}
    >
      <Sun size={18} aria-hidden="true" className="theme-toggle-icon absolute rotate-90 scale-0 opacity-0 dark:rotate-0 dark:scale-100 dark:opacity-100" />
      <Moon size={18} aria-hidden="true" className="theme-toggle-icon absolute rotate-0 scale-100 opacity-100 dark:-rotate-90 dark:scale-0 dark:opacity-0" />
    </button>
  );
}

const OPTIONS: { value: ThemePreference; label: string; icon: typeof Sun }[] = [
  { value: "light", label: "Light", icon: Sun },
  { value: "system", label: "System", icon: Monitor },
  { value: "dark", label: "Dark", icon: Moon },
];

/** Light / System / Dark choice for the mobile menu and the footer, with a sliding selection. */
export function ThemeSwitcher({ tone = "default", showLabels = true, className }: { tone?: "default" | "inverse"; showLabels?: boolean; className?: string }) {
  const { preference, setPreference } = useTheme();
  const index = OPTIONS.findIndex(option => option.value === preference);
  const inverse = tone === "inverse";
  return (
    <div
      role="radiogroup"
      aria-label="Colour theme"
      className={cn("relative inline-grid grid-cols-3 rounded-lg border p-1", inverse ? "border-white/15 bg-white/5" : "border-border bg-surface", className)}
      onKeyDown={event => {
        if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) return;
        event.preventDefault();
        const step = event.key === "ArrowLeft" || event.key === "ArrowUp" ? -1 : 1;
        const option = OPTIONS[(index + step + OPTIONS.length) % OPTIONS.length];
        setPreference(option.value);
        event.currentTarget.querySelector<HTMLButtonElement>(`[data-theme-option="${option.value}"]`)?.focus();
      }}
    >
      <span
        aria-hidden="true"
        className={cn("theme-toggle-icon absolute inset-y-1 left-1 w-[calc((100%-0.5rem)/3)] rounded-md shadow-sm", inverse ? "bg-white/15" : "bg-card ring-1 ring-border")}
        style={{ transform: `translateX(${index * 100}%)` }}
      />
      {OPTIONS.map(({ value, label, icon: Icon }) => {
        const checked = value === preference;
        return (
          <button
            key={value}
            type="button"
            role="radio"
            aria-checked={checked}
            aria-label={showLabels ? undefined : label}
            title={showLabels ? undefined : label}
            tabIndex={checked ? 0 : -1}
            data-theme-option={value}
            onClick={() => setPreference(value)}
            className={cn(
              "relative z-10 flex min-h-9 items-center justify-center gap-1.5 rounded-md px-3 text-xs font-medium transition-colors",
              inverse ? (checked ? "text-white" : "text-white/55 hover:text-white") : (checked ? "text-foreground" : "text-muted hover:text-foreground"),
            )}
          >
            <Icon size={14} aria-hidden="true" className={cn("shrink-0", checked && !inverse && "text-accent")} />
            {showLabels && label}
          </button>
        );
      })}
    </div>
  );
}
