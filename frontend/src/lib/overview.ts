/** Overview (/dashboard) rules with no React in them, so they are unit-tested (tests/overview.test.cjs). */

export type PresetKey = "today" | "week" | "month" | "last_month" | "quarter" | "year";
export interface OverviewPeriod { key: PresetKey | "custom"; from: string; to: string }

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const pad = (n: number) => String(n).padStart(2, "0");
const iso = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const isIso = (v: string | null) => !!v && /^\d{4}-\d{2}-\d{2}$/.test(v);

/** The page's period from its link: ?period=today|week|month|last_month, or ?from=&to= for custom dates. This month by default. */
export function periodFromSearch(search: string, now: Date = new Date()): OverviewPeriod {
  const p = new URLSearchParams(search);
  const from = p.get("from"), to = p.get("to"), key = p.get("period");
  if (key === "custom" || (!key && isIso(from) && isIso(to))) {
    if (isIso(from) && isIso(to) && from! <= to!) return { key: "custom", from: from!, to: to! };
  }
  const today = iso(now);
  switch (key) {
    case "today": return { key, from: today, to: today };
    case "week": { const monday = new Date(now); monday.setDate(now.getDate() - ((now.getDay() + 6) % 7)); return { key, from: iso(monday), to: today }; }
    case "last_month": return { key, from: iso(new Date(now.getFullYear(), now.getMonth() - 1, 1)), to: iso(new Date(now.getFullYear(), now.getMonth(), 0)) };
    case "quarter": return { key, from: iso(new Date(now.getFullYear(), Math.floor(now.getMonth() / 3) * 3, 1)), to: today };
    case "year": return { key, from: `${now.getFullYear()}-01-01`, to: today };
    default: return { key: "month", from: iso(new Date(now.getFullYear(), now.getMonth(), 1)), to: today };
  }
}

/** "November" for a whole calendar month, otherwise the period's own name or dates. */
export function periodName(period: { key: string; from: string; to: string }): string {
  const [fy, fm, fd] = period.from.split("-").map(Number), [ty, tm] = period.to.split("-").map(Number);
  if (fd === 1 && fy === ty && fm === tm) return MONTHS[fm - 1];
  if (period.key === "today") return "Today";
  if (period.key === "week") return "This week";
  if (period.key === "quarter") return "This quarter";
  if (period.key === "year") return "This year";
  return `${fd} ${MONTHS[fm - 1].slice(0, 3)} – ${period.to.split("-").map(Number)[2]} ${MONTHS[tm - 1].slice(0, 3)}`;
}

/**
 * The header's one sentence, from the figures with plain rules (no AI):
 * "November: sales up RWF 120,000 and profit up RWF 21,000 on October. 5 things need you today."
 * The comparison is left out when there is no previous period to compare with; the count when nothing needs attention.
 */
export function summarySentence(input: {
  name: string; previousName?: string | null; salesChange?: string | null; profitChange?: string | null; hasPrevious: boolean; attention: number;
}): string {
  const parts: string[] = [];
  if (input.hasPrevious) {
    const changes = [
      input.salesChange ? `sales ${input.salesChange}` : null,
      input.profitChange ? `profit ${input.profitChange}` : null,
    ].filter(Boolean);
    if (changes.length) parts.push(`${input.name}: ${changes.join(" and ")}${input.previousName ? ` on ${input.previousName}` : " on the previous period"}.`);
  }
  if (!parts.length) parts.push(`${input.name}.`);
  if (input.attention > 0) parts.push(`${input.attention} thing${input.attention === 1 ? "" : "s"} need${input.attention === 1 ? "s" : ""} you today.`);
  return parts.join(" ");
}

/** The comparison month's name when the period is a whole month ("October"), otherwise null ("the previous period"). */
export function previousName(period: { from: string; to: string }): string | null {
  const [fy, fm, fd] = period.from.split("-").map(Number);
  const [ty, tm, td] = period.to.split("-").map(Number);
  const last = new Date(ty, tm, 0).getDate();
  return fd === 1 && fy === ty && fm === tm && td === last ? MONTHS[(fm + 10) % 12] : null;
}

/** A money amount in full, or compactly from a billion up ("RWF 10.51 B"); the full amount goes in a title. */
export function compactMoney(amount: number, currency: string, decimals = 0): string {
  const v = Number(amount) || 0, abs = Math.abs(v), sign = v < 0 ? "-" : "";
  if (abs >= 1e12) return `${currency} ${sign}${(abs / 1e12).toFixed(2)} T`;
  if (abs >= 1e9) return `${currency} ${sign}${(abs / 1e9).toFixed(2)} B`;
  return `${currency} ${sign}${abs.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals })}`;
}

/** Axis ticks: 312k, 1.2M. */
export const axisAmount = (v: number) => (Math.abs(v) >= 1e9 ? `${Math.round(v / 1e8) / 10}B` : Math.abs(v) >= 1e6 ? `${Math.round(v / 1e5) / 10}M` : Math.abs(v) >= 1e3 ? `${Math.round(v / 100) / 10}k` : String(v));

/** Whether a change is good news: more sales and profit are good, more expenses are not. */
export const changeIsGood = (percent: number, inverse = false) => (inverse ? percent <= 0 : percent >= 0);

export type SectionKey = "headline" | "chart" | "attention" | "money" | "topProducts" | "categories" | "team" | "payments" | "customers" | "expenses" | "latest";

/**
 * Which sections the page shows. A section the server left out (no permission, module off: null) is not shown at all, never
 * as zeros; a card with nothing in the period is hidden too. When the whole period is empty, only the one empty state shows.
 */
export function visibleSections(o: {
  sales: number; hasMoney: boolean; topProducts?: unknown[] | null; categories?: { rows: unknown[] } | null; team?: unknown[] | null;
  payments?: { methods: unknown[] } | null; customers?: { bought: number; walk_ins: number } | null; expenses?: { rows: unknown[] } | null;
  attention: number; latest: number;
}): { empty: boolean; show: SectionKey[] } {
  const show: SectionKey[] = ["headline"];
  const empty = o.sales === 0 && !(o.expenses?.rows.length);
  if (!empty) show.push("chart");
  show.push("attention");
  if (o.hasMoney) show.push("money");
  if (!empty) {
    if (o.topProducts?.length) show.push("topProducts");
    if (o.categories?.rows.length) show.push("categories");
    if (o.team?.length) show.push("team");
    if (o.payments?.methods.length) show.push("payments");
    if (o.customers && (o.customers.bought || o.customers.walk_ins)) show.push("customers");
  }
  if (o.expenses?.rows.length) show.push("expenses");
  if (o.latest) show.push("latest");
  return { empty, show };
}

/** Shares that add up to 100 (largest remainder), for the payment mix legend. */
export function shares(values: number[]): number[] {
  const total = values.reduce((a, b) => a + b, 0);
  if (!total) return values.map(() => 0);
  const raw = values.map((v) => (v / total) * 100), floor = raw.map(Math.floor);
  let left = 100 - floor.reduce((a, b) => a + b, 0);
  raw.map((v, i) => [v - floor[i], i] as const).sort((a, b) => b[0] - a[0]).forEach(([, i]) => { if (left-- > 0) floor[i]++; });
  return floor;
}

/** "30 Nov, 17:42": the exact time of a sale, never "1 days ago". */
export function saleTime(isoString: string | null, timeZone?: string): string {
  if (!isoString) return "—";
  const d = new Date(isoString);
  const day = d.toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone });
  const time = d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone });
  return `${day}, ${time}`;
}

const WEEKDAYS = ["", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const hour12 = (h: number) => `${h % 12 || 12}`;
/** "Sat, 2–5 pm" from the server's busiest weekday (ISO 1-7) and three-hour window. */
export function busiestLabel(b: { weekday: number; from_hour: number; to_hour: number } | null): string | null {
  if (!b) return null;
  const end = b.to_hour === 0 ? 24 : b.to_hour;
  const mer = (h: number) => (h < 12 || h === 24 ? "am" : "pm");
  const same = mer(b.from_hour) === mer(end);
  return `${WEEKDAYS[b.weekday]}, ${hour12(b.from_hour)}${same ? "" : ` ${mer(b.from_hour)}`}–${hour12(end)} ${mer(end)}`;
}
