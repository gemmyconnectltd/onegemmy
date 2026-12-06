/** App-wide confirm and toast, rendered by <FeedbackHost/> (never the browser's alert / confirm / prompt). */
export interface ConfirmRequest { title: string; message: string; confirmLabel?: string; cancelLabel?: string; danger?: boolean }
export interface Toast { id: number; message: string; tone: "success" | "error" | "info" }

type State = { confirm: (ConfirmRequest & { resolve: (ok: boolean) => void }) | null; toasts: Toast[] };
let state: State = { confirm: null, toasts: [] };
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
export function toast(message: string, tone: Toast["tone"] = "success", ms = 4000) {
  const id = next++;
  emit({ toasts: [...state.toasts, { id, message, tone }] });
  if (typeof window !== "undefined") window.setTimeout(() => emit({ toasts: state.toasts.filter((t) => t.id !== id) }), ms);
}
