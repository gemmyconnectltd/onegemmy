/** App-wide confirm and toast, rendered by <FeedbackHost/> (never the browser's alert / confirm / prompt). */
export interface ConfirmRequest { title: string; message: string; confirmLabel?: string; cancelLabel?: string; danger?: boolean }
export interface Toast { id: number; message: string; tone: "success" | "error" | "warning" | "info" | "loading" }

/** A "this can't be done" message from the server, shown in the app-wide pop-up. */
export interface Blocked { title: string; message: string }
type State = { confirm: (ConfirmRequest & { resolve: (ok: boolean) => void }) | null; toasts: Toast[]; blocked: Blocked | null };
let state: State = { confirm: null, toasts: [], blocked: null };
const listeners = new Set<() => void>();
const emit = (next: Partial<State>) => { state = { ...state, ...next }; listeners.forEach((l) => l()); };

export const feedbackStore = {
  subscribe: (listener: () => void) => { listeners.add(listener); return () => { listeners.delete(listener); }; },
  get: () => state,
};

/** Ask in the app's own dialog; resolves true when confirmed. A second request while one is open answers the first "no". */
export function askConfirm(request: ConfirmRequest): Promise<boolean> {
  state.confirm?.resolve(false);
  return new Promise((resolve) => emit({ confirm: { ...request, resolve: (ok) => { emit({ confirm: null }); resolve(ok); } } }));
}

/** The question every form asks before throwing away typed changes. */
export const confirmDiscard = (message = "Discard unsaved changes?") =>
  askConfirm({ title: "Discard changes?", message, confirmLabel: "Discard", cancelLabel: "Keep editing", danger: true });

let next = 1;
const timers = new Map<number, number>();

/** Close one toast now. */
export function dismissToast(id: number) {
  const timer = timers.get(id);
  if (timer !== undefined && typeof window !== "undefined") window.clearTimeout(timer);
  timers.delete(id);
  emit({ toasts: state.toasts.filter((t) => t.id !== id) });
}

/** A short notice in the top-right corner. Errors and warnings stay longer (people need time to read what to do) and can be
 *  closed; a loading toast stays until it is replaced or dismissed. The same message is never shown twice at once.
 *  Returns the toast's id. Field problems belong next to the field (FormErrorSummary / Field error), not in a toast. */
export function toast(message: string, tone: Toast["tone"] = "success", ms?: number): number {
  const existing = state.toasts.find((t) => t.message === message && t.tone === tone);
  if (existing) dismissToast(existing.id);
  const id = next++;
  emit({ toasts: [...state.toasts.slice(-3), { id, message, tone }] });
  const duration = ms ?? (tone === "error" ? 9000 : tone === "warning" ? 7000 : tone === "loading" ? 0 : 4000);
  if (duration > 0 && typeof window !== "undefined") timers.set(id, window.setTimeout(() => dismissToast(id), duration));
  return id;
}

// Errors already explained in the pop-up: inline boxes skip them so the same message is never shown twice.
const presented = new WeakSet<object>();

/** Show why an action was refused (a rule, a missing permission, a clash) in the app-wide pop-up, and remember it. */
export function showBlocked(error: object, blocked: Blocked) {
  presented.add(error);
  emit({ blocked });
}

/** True when this error was already shown in the pop-up. */
export const wasPresented = (error: unknown) => typeof error === "object" && error !== null && presented.has(error);

export const closeBlocked = () => emit({ blocked: null });
