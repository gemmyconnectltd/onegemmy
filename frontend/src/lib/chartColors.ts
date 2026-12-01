import type { CSSProperties } from "react";

/**
 * Chart colours from the design tokens, so charts follow light and dark themes and the business's own brand colour
 * (--primary is replaced at runtime by the tenant's colour). Bars of the period use the primary; the previous period is a
 * dashed muted line; expenses use the error red; the payment mix is cash = primary, MoMo = warning, bank = blue, credit = gray.
 * Only bank blue has no token (the design system has no info colour), so it is the one literal, per theme.
 */
export type ChartPalette = {
  grid: string;
  tick: string;
  tooltip: CSSProperties;
  /** The period's own figures: sales bars, cash. */
  income: string;
  expenses: string;
  profit: string;
  primary: string;
  /** Previous period, neutral series, credit. */
  muted: string;
  /** Mobile money (and anything "attention"). Kept as `gold` for older charts. */
  gold: string;
  warning: string;
  /** Bank. */
  blue: string;
  gray: string;
};

export function chartPalette(dark: boolean): ChartPalette {
  return {
    grid: "var(--border)",
    tick: "var(--muted)",
    tooltip: {
      backgroundColor: "var(--card)",
      border: "1px solid var(--border)",
      color: "var(--foreground)",
      borderRadius: 8,
      fontSize: 12,
    },
    income: "var(--primary)",
    expenses: "var(--error)",
    profit: "var(--success)",
    primary: "var(--primary)",
    muted: "var(--muted)",
    gold: "var(--warning)",
    warning: "var(--warning)",
    blue: dark ? "#60A5FA" : "#2563EB",
    gray: "var(--muted)",
  };
}

/** Payment mix colours, one rule everywhere (cash = primary, MoMo = warning, bank = blue, card = success, credit = gray). */
export function paymentColor(c: ChartPalette, method: string): string {
  return { cash: c.primary, momo: c.warning, bank: c.blue, card: c.profit, credit: c.gray }[method] ?? c.muted;
}
