"use client";

import { Banknote, Check, ShieldPlus } from "lucide-react";
import { productAccent } from "@/components/pos/icons";

/** One insurer (or "no insurance") to pick, as a small card. Each insurer keeps its own colour so it is found at a glance. */
export function InsurerTile({ id, name, note, selected, disabled, onSelect }: {
  /** The insurer; null is "no insurance". */
  id: string | null; name: string; note?: string; selected: boolean; disabled?: boolean; onSelect: () => void;
}) {
  const Icon = id ? ShieldPlus : Banknote;
  return (
    <button type="button" aria-pressed={selected} disabled={disabled} onClick={onSelect} title={name}
      className={`relative flex min-w-0 flex-col items-center gap-1 rounded-xl border px-1.5 py-2 text-center transition-colors focus-visible:outline-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-50 ${selected ? "border-accent bg-accent/10 ring-1 ring-accent" : "border-border bg-card hover:border-accent/50 hover:bg-surface"}`}>
      <span aria-hidden className={`flex h-6 w-10 items-center justify-center gap-1 rounded-md text-white ${id ? "" : "bg-slate-600"}`} style={id ? { backgroundColor: productAccent(id) } : undefined}>
        <Icon size={13} />{id && <span className="flex flex-col gap-0.5"><span className="h-0.5 w-3 rounded-full bg-white" /><span className="h-0.5 w-2 rounded-full bg-white/70" /></span>}
      </span>
      <span className="line-clamp-3 w-full break-words text-xs font-semibold leading-tight text-foreground">{name}</span>
      {note && <span className="w-full truncate text-xs font-medium text-accent">{note}</span>}
      {selected && <span aria-hidden className="absolute -right-1 -top-1 flex h-4 w-4 items-center justify-center rounded-full bg-accent text-white"><Check size={11} strokeWidth={3} /></span>}
    </button>
  );
}
