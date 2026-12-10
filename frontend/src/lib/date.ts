// Shared date/time display formatting — one consistent look everywhere an
// order (or any other timestamped record) shows when it happened, instead of
// each page inventing its own date-only format.

// Every timestamp is shown in the BUSINESS's time zone (Tenant.timezone, e.g. Africa/Kigali), not the viewer's device, so a cashier,
// a manager and the owner see the same sale at the same date and time, and on the same day the reports put it on. Storage stays
// UTC. Set once per session by <BusinessTimeZone/> (remembered between visits so the first paint is right too).
const TZ_KEY = "pesaa.business-tz";
let businessTz: string | undefined = typeof window !== "undefined" ? window.localStorage?.getItem(TZ_KEY) || undefined : undefined;

export function setBusinessTimeZone(tz: string | null | undefined): void {
  if (!tz) return;
  try {
    new Intl.DateTimeFormat("en-GB", { timeZone: tz });  // refuse a name the browser doesn't know
  } catch {
    return;
  }
  businessTz = tz;
  if (typeof window !== "undefined") window.localStorage?.setItem(TZ_KEY, tz);
}

/** The business's IANA time zone, or undefined (the device's) before it is known. */
export function businessTimeZone(): string | undefined {
  return businessTz;
}

/** The calendar day (YYYY-MM-DD) a moment falls on in the business's time zone: the day the reports and the books use. */
export function businessDay(value: string | Date | null | undefined, timeZone: string | undefined = businessTz): string | null {
  const d = toDate(value);
  if (!d) return null;
  const parts = new Intl.DateTimeFormat("en-CA", { year: "numeric", month: "2-digit", day: "2-digit", timeZone }).formatToParts(d);
  const get = (t: string) => parts.find((p) => p.type === t)?.value;
  return `${get("year")}-${get("month")}-${get("day")}`;
}

function wallClock(d: Date, timeZone: string | undefined): { y: number; m: number; d: number; h: number; mi: number } {
  const parts = new Intl.DateTimeFormat("en-GB", { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone })
    .formatToParts(d);
  const get = (t: string) => Number(parts.find((p) => p.type === t)?.value);
  return { y: get("year"), m: get("month"), d: get("day"), h: get("hour"), mi: get("minute") };
}

const pad2 = (n: number) => String(n).padStart(2, "0");

/** A moment as a `datetime-local` value ("2026-12-10T10:30") on the business's clock, for date-and-time inputs. */
export function toBusinessInput(value: string | Date | null | undefined, timeZone: string | undefined = businessTz): string {
  const d = toDate(value);
  if (!d) return "";
  const c = wallClock(d, timeZone);
  return `${c.y}-${pad2(c.m)}-${pad2(c.d)}T${pad2(c.h)}:${pad2(c.mi)}`;
}

/** A `datetime-local` value typed on the business's clock, as the exact moment (ISO, UTC) to send to the server. */
export function fromBusinessInput(local: string, timeZone: string | undefined = businessTz): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(local);
  if (!m) return new Date(local).toISOString();
  const wanted = Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5]);
  let guess = wanted;
  for (let i = 0; i < 3; i++) {  // the zone's offset at that moment (twice more around a daylight-saving change)
    const c = wallClock(new Date(guess), timeZone);
    guess += wanted - Date.UTC(c.y, c.m - 1, c.d, c.h, c.mi);
  }
  return new Date(guess).toISOString();
}

function toDate(value: string | Date | null | undefined): Date | null {
  if (!value) return null;
  const d = value instanceof Date ? value : new Date(value);
  return Number.isNaN(d.getTime()) ? null : d;
}

/** e.g. "17 Sep 2026" */
export function fmtDate(value: string | Date | null | undefined): string {
  const d = toDate(value);
  if (!d) return "—";
  // A plain date ("2026-12-10", a due date or a business day) is a calendar day, not a moment: shown as written, never shifted.
  const dayOnly = typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value);
  return d.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric", timeZone: dayOnly ? "UTC" : businessTz });
}

/** e.g. "14:30" */
export function fmtTime(value: string | Date | null | undefined): string {
  const d = toDate(value);
  if (!d) return "—";
  return d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: businessTz });
}

/** e.g. "17 Sep 2026, 14:30" — the default for any per-record date display. */
export function fmtDateTime(value: string | Date | null | undefined): string {
  const d = toDate(value);
  if (!d) return "—";
  return `${fmtDate(d)}, ${fmtTime(d)}`;
}

/** e.g. "2 days ago", "Just now" — for "last active"-style glances where the
 *  exact timestamp matters less than roughly how stale it is. */
export function fmtRelative(value: string | Date | null | undefined): string {
  const d = toDate(value);
  if (!d) return "Never";
  const seconds = Math.round((Date.now() - d.getTime()) / 1000);
  if (seconds < 60) return "Just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.round(hours / 24);
  if (days < 30) return `${days}d ago`;
  const months = Math.round(days / 30);
  if (months < 12) return `${months}mo ago`;
  return `${Math.round(months / 12)}y ago`;
}
