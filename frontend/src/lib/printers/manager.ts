// Live printer connections and print jobs for this browser tab. The sale is always saved before anything prints, and
// nothing here touches it: a failed print leaves the sale as it is, can be retried, or printed elsewhere.
//
// Job results are reported honestly. A thermal printer like the P58E doesn't report "printed": the most it can say is
// that it took the data. So a job ends as
//   "accepted": the printer acknowledged every part (Bluetooth LE with response, USB);
//   "sent":     the data left the computer, but the link gives no acknowledgement (serial / Bluetooth Classic);
//   "failed":   with the reason.
// Whether paper came out is for the cashier to see.
import { logPrint, markPrinted, type JobState, type SavedPrinter } from "./store";
import { PrinterError, pick, reopen, withTimeout, type ConnectionKind, type Transport } from "./transports";

export type LinkState = "disconnected" | "connecting" | "connected" | "error";
export interface LinkStatus { state: LinkState; message?: string }

const links = new Map<string, Transport>();
const statuses = new Map<string, LinkStatus>();
const inFlight = new Map<string, Promise<JobState>>();
const listeners = new Set<() => void>();
const DISCONNECTED: LinkStatus = { state: "disconnected" };

export const subscribeLinks = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };
export const linkStatus = (printerId: string): LinkStatus => statuses.get(printerId) ?? DISCONNECTED;
function setStatus(printerId: string, status: LinkStatus) { statuses.set(printerId, status); listeners.forEach((l) => l()); }

function adopt(printerId: string, transport: Transport) {
  links.set(printerId, transport);
  transport.onDisconnect(() => {
    if (links.get(printerId) !== transport) return;
    links.delete(printerId);
    setStatus(printerId, { state: "disconnected", message: "The printer disconnected. It reconnects on the next print." });
  });
  setStatus(printerId, { state: "connected" });
}

/** Opens the browser's chooser for a new printer (from a click). Null when the person closed it. */
export async function choose(kind: Exclude<ConnectionKind, "system">) {
  return pick(kind);
}

/** Keeps a transport opened by the setup wizard, so the test print and the first sale reuse it. */
export function attach(printerId: string, transport: Transport) { adopt(printerId, transport); }

/** Connects a saved printer: reuses a live link, else reopens it without a chooser, else (from a click) asks the browser. */
export async function connect(printer: SavedPrinter, { interactive }: { interactive: boolean }): Promise<Transport> {
  if (printer.connection === "system") throw new PrinterError("This printer prints through the system dialog.");
  const live = links.get(printer.id);
  if (live) return live;
  setStatus(printer.id, { state: "connecting" });
  try {
    let transport = await withTimeout(reopen(printer.connection, printer.deviceKey), 15000, "The printer didn't answer within 15 seconds. Make sure it is on, charged and close by.");
    if (!transport && interactive) {
      const picked = await pick(printer.connection);
      transport = picked?.transport ?? null;
    }
    if (!transport) throw new PrinterError(interactive ? "No printer was chosen." : "Connect the printer once with the Connect button.");
    adopt(printer.id, transport);
    return transport;
  } catch (e) {
    setStatus(printer.id, { state: "error", message: (e as Error).message });
    throw e;
  }
}

export async function disconnect(printerId: string) {
  const t = links.get(printerId);
  links.delete(printerId);
  await t?.close().catch(() => undefined);
  setStatus(printerId, { state: "disconnected" });
}

/** Sends a job, once at a time per printer: a second click while a job runs joins the running job instead of printing twice. */
export function send(tenantId: string, printer: SavedPrinter, data: Uint8Array, { reference, copies = 1, interactive = true }: { reference: string; copies?: number; interactive?: boolean }): Promise<JobState> {
  const running = inFlight.get(printer.id);
  if (running) return running;
  const job = (async (): Promise<JobState> => {
    const at = new Date().toISOString();
    try {
      let transport = await connect(printer, { interactive });
      const timeout = Math.max(20000, data.length * 3);  // ~3 ms per byte covers slow Bluetooth links
      for (let copy = 0; copy < Math.max(1, Math.min(5, copies)); copy++) {
        try { await withTimeout(transport.write(data), timeout, "The printer stopped responding. Check its paper and battery."); }
        catch (e) {
          if (copy > 0) throw e;
          // The link may have gone stale (printer slept, Bluetooth dropped): reconnect once, then try again.
          await disconnect(printer.id);
          transport = await connect(printer, { interactive });
          await withTimeout(transport.write(data), timeout, "The printer stopped responding. Check its paper and battery.");
        }
      }
      const state: JobState = transport.confirms === "printer" ? "accepted" : "sent";
      markPrinted(tenantId, printer.id, at);
      logPrint(tenantId, { at, printerId: printer.id, printerName: printer.name, reference, state });
      return state;
    } catch (e) {
      const detail = (e as Error).message || "Printing failed.";
      logPrint(tenantId, { at, printerId: printer.id, printerName: printer.name, reference, state: "failed", detail });
      console.warn("[Pesaa printer]", printer.name, reference, detail);
      throw e instanceof PrinterError ? e : new PrinterError(detail);
    } finally {
      inFlight.delete(printer.id);
    }
  })();
  inFlight.set(printer.id, job);
  return job;
}

export function jobMessage(state: JobState, printerName: string): string {
  return state === "accepted" ? `${printerName} received the receipt. Check that it printed.`
    : state === "sent" ? `Receipt sent to ${printerName}. Check that it printed.`
    : state === "sending" ? `Sending to ${printerName}…` : `${printerName} couldn't print.`;
}
