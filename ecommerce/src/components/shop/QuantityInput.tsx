"use client";

import { Minus, Plus } from "lucide-react";
import { useEffect, useState } from "react";

/** − quantity +, clamped to [min, max]; typing is allowed and settles on blur. */
export function QuantityInput({ value, onChange, max, whole = true, label = "Quantity", size = "default" }: {
  value: number; onChange: (n: number) => void; max: number | null; whole?: boolean; label?: string; size?: "default" | "sm";
}) {
  const min = whole ? 1 : 0.001;
  const step = 1;
  const [text, setText] = useState(String(value));
  // eslint-disable-next-line react-hooks/set-state-in-effect -- keep the typed text in step with the value set from outside
  useEffect(() => setText(String(value)), [value]);
  const settle = (n: number) => {
    let q = Number.isFinite(n) ? n : min;
    q = whole ? Math.floor(q) : Math.round(q * 1000) / 1000;
    if (max != null) q = Math.min(q, max);
    q = Math.max(min, q);
    setText(String(q));
    onChange(q);
  };
  const h = size === "sm" ? "h-8" : "h-10";
  return (
    <div className={`inline-flex ${h} items-center rounded-lg border border-border bg-card`} role="group" aria-label={label}>
      <button type="button" className={`inline-flex ${h} w-9 items-center justify-center disabled:opacity-40`} aria-label="Decrease quantity"
        disabled={value <= min} onClick={() => settle(value - step)}><Minus className="size-4" /></button>
      <input inputMode={whole ? "numeric" : "decimal"} aria-label={label} value={text} onChange={(e) => setText(e.target.value)}
        onBlur={() => settle(Number(text))} onKeyDown={(e) => { if (e.key === "Enter") settle(Number(text)); }}
        className="h-full w-12 border-x border-border bg-transparent text-center text-sm outline-none focus-visible:bg-surface" />
      <button type="button" className={`inline-flex ${h} w-9 items-center justify-center disabled:opacity-40`} aria-label="Increase quantity"
        disabled={max != null && value + step > max} onClick={() => settle(value + step)}><Plus className="size-4" /></button>
    </div>
  );
}
