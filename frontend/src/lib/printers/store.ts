// Receipt printers set up on THIS device. A printer is linked to the browser that paired it (the browser keeps the
// Bluetooth/USB permission), so the list lives on the device, per business, and holds no secrets: a display name, the
// browser's own device id, and print preferences. Every read and write tolerates blocked storage.
import type { ConnectionKind } from "./transports";
import type { ThermalPaper } from "./escpos";

export interface SavedPrinter {
  id: string;
  name: string;
  model: string;
  connection: ConnectionKind;
  /** The browser's id for the device (Bluetooth device id, USB vendor:product, serial port kind). Empty for "system". */
  deviceKey: string;
  deviceName: string;
  paper: ThermalPaper;
  branchId: string | null;
  branchName: string | null;
  terminal: string;
  isDefault: boolean;
  autoPrint: boolean;
  copies: number;
  header: string;
  footer: string;
  showLogo: boolean;
  showCustomer: boolean;
  showTax: boolean;
  showQr: boolean;
  createdAt: string;
  lastPrintedAt?: string | null;
}

export type JobState = "sending" | "sent" | "accepted" | "failed";
export interface PrintLogEntry { at: string; printerId: string; printerName: string; reference: string; state: JobState; detail?: string }

export const PRINTER_DEFAULTS: Omit<SavedPrinter, "id" | "name" | "connection" | "deviceKey" | "deviceName" | "branchId" | "branchName" | "terminal" | "createdAt"> = {
  model: "P58E", paper: "58mm", isDefault: false, autoPrint: false, copies: 1,
  header: "", footer: "", showLogo: true, showCustomer: true, showTax: true, showQr: false,
};

const key = (tenantId: string) => `pesaa.printers.v1.${tenantId}`;
const logKey = (tenantId: string) => `pesaa.printlog.v1.${tenantId}`;
const TERMINAL_KEY = "pesaa.terminal.v1";
const listeners = new Set<() => void>();
export const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };
const emit = () => listeners.forEach((l) => l());

function read<T>(k: string, fallback: T): T {
  try { const raw = window.localStorage.getItem(k); return raw ? (JSON.parse(raw) as T) : fallback; } catch { return fallback; }
}
function write(k: string, value: unknown) {
  try { window.localStorage.setItem(k, JSON.stringify(value)); } catch { /* storage blocked: the change lasts for this visit only */ }
  emit();
}
if (typeof window !== "undefined") window.addEventListener("storage", (e) => { if (e.key?.startsWith("pesaa.print")) emit(); });

const cache = new Map<string, unknown>();
/** Stable snapshots for useSyncExternalStore: the same array until the stored text changes. */
function snapshot<T>(k: string, fallback: T): T {
  let raw: string | null = null;
  try { raw = window.localStorage.getItem(k); } catch { /* blocked */ }
  const hit = cache.get(k) as { raw: string | null; value: T } | undefined;
  if (hit && hit.raw === raw) return hit.value;
  const value = raw ? read(k, fallback) : fallback;
  cache.set(k, { raw, value });
  return value;
}

const NONE: SavedPrinter[] = [];
const NO_LOG: PrintLogEntry[] = [];
export const listPrinters = (tenantId: string): SavedPrinter[] => typeof window === "undefined" ? NONE : snapshot(key(tenantId), NONE);
export const printLog = (tenantId: string): PrintLogEntry[] => typeof window === "undefined" ? NO_LOG : snapshot(logKey(tenantId), NO_LOG);

export function savePrinter(tenantId: string, printer: SavedPrinter) {
  let all = listPrinters(tenantId).filter((p) => p.id !== printer.id);
  // One default per branch on this device; the first printer of a branch becomes its default.
  const sameBranch = all.filter((p) => p.branchId === printer.branchId);
  const next = { ...printer, isDefault: printer.isDefault || !sameBranch.some((p) => p.isDefault) };
  if (next.isDefault) all = all.map((p) => p.branchId === next.branchId ? { ...p, isDefault: false } : p);
  write(key(tenantId), [...all, next].sort((a, b) => a.createdAt.localeCompare(b.createdAt)));
}

export function removePrinter(tenantId: string, id: string) {
  const gone = listPrinters(tenantId).find((p) => p.id === id);
  let rest = listPrinters(tenantId).filter((p) => p.id !== id);
  if (gone?.isDefault) {  // the branch's next printer takes over as default
    const heir = rest.find((p) => p.branchId === gone.branchId);
    if (heir) rest = rest.map((p) => p.id === heir.id ? { ...p, isDefault: true } : p);
  }
  write(key(tenantId), rest);
}

export function markPrinted(tenantId: string, id: string, at: string) {
  write(key(tenantId), listPrinters(tenantId).map((p) => p.id === id ? { ...p, lastPrintedAt: at } : p));
}

export function logPrint(tenantId: string, entry: PrintLogEntry) {
  write(logKey(tenantId), [entry, ...printLog(tenantId)].slice(0, 50));
}
export const clearLog = (tenantId: string) => write(logKey(tenantId), []);

/** The printers a till uses: those of its branch, or every printer on this device when no branch is chosen. Default first. */
export function printersFor(all: SavedPrinter[], branchId: string | null): SavedPrinter[] {
  const mine = branchId ? all.filter((p) => p.branchId === branchId || p.branchId === null) : all;
  return [...mine].sort((a, b) => Number(b.isDefault) - Number(a.isDefault));
}

/** The name of this device as a POS till ("Till 1", "Front counter"); asked once, stored on the device. */
export const terminalName = (): string => { try { return window.localStorage.getItem(TERMINAL_KEY) ?? ""; } catch { return ""; } };
export const setTerminalName = (name: string) => { try { window.localStorage.setItem(TERMINAL_KEY, name.trim().slice(0, 60)); } catch { /* blocked */ } emit(); };

export const newPrinterId = () => (typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `p-${Date.now()}-${Math.random().toString(36).slice(2)}`);
