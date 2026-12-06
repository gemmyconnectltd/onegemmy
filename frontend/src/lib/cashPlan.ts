/** Pure helpers for Cash Management screens, kept free of React so tests can check them against the server's rules. */

export interface PlanLine { key: string; amount: number; available: number; unexplained: number }

/** How a deposit of `amount` spreads over the chosen cash, oldest first (the server allocates the same way), and what each batch
 *  still holds afterwards. Cash no case explains yet is a batch's newest cash, so it is banked last; what stays of it needs a reason. */
export function planDeposit(lines: PlanLine[], amount: number) {
  const rows = lines.map((line, i) => {
    const earlier = lines.slice(0, i).reduce((s, l) => s + l.amount, 0);
    const take = Math.min(line.amount, Math.max(amount - earlier, 0));
    const explained = line.available - line.unexplained;
    return { key: line.key, take, held: line.available - take, unexplained: Math.max(line.unexplained - Math.max(take - explained, 0), 0) };
  });
  return { rows, unexplained: rows.reduce((s, r) => s + r.unexplained, 0), remaining: rows.reduce((s, r) => s + r.held, 0) };
}

export interface CsvColumn<T> { label: string; value: (row: T) => string | number | null | undefined }

/** CSV text of the rows a report shows (quotes, commas and line breaks escaped). */
export function toCsv<T>(rows: T[], columns: CsvColumn<T>[]): string {
  const cell = (v: unknown) => { const s = v === null || v === undefined ? "" : String(v); return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
  return [columns.map((c) => cell(c.label)).join(","), ...rows.map((r) => columns.map((c) => cell(c.value(r))).join(","))].join("\n");
}
