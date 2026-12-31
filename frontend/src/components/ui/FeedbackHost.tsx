"use client";

import { useSyncExternalStore } from "react";
import { AlertTriangle, CheckCircle2, Info, Loader2, ShieldAlert, X, XCircle } from "lucide-react";
import { Button } from "./Button";
import { ConfirmDialog } from "./ConfirmDialog";
import { Drawer, DrawerLayer } from "./Drawer";
import { closeBlocked, dismissToast, feedbackStore, type Toast } from "@/lib/feedback";
import { cn } from "@/lib/utils";

const empty = { confirm: null, toasts: [], blocked: null };

const TONES: Record<Toast["tone"], { Icon: typeof Info; color: string }> = {
  success: { Icon: CheckCircle2, color: "text-(--success)" },
  error: { Icon: XCircle, color: "text-(--error)" },
  warning: { Icon: AlertTriangle, color: "text-(--warning)" },
  info: { Icon: Info, color: "text-muted" },
  loading: { Icon: Loader2, color: "text-muted" },
};

/** Renders the app's confirm dialog (above any open drawer) and its toasts. Mounted once in the providers. */
export function FeedbackHost() {
  const { confirm, toasts, blocked } = useSyncExternalStore(feedbackStore.subscribe, feedbackStore.get, () => empty);
  return (
    <>
      {/* Why an action was refused, the same way everywhere in the ERP. */}
      {blocked && (
        <DrawerLayer depth={19}>
          <Drawer open side="center" size="sm" title={blocked.title} onClose={closeBlocked} trackChanges={false}
            footer={<div className="flex justify-end"><Button onClick={closeBlocked} autoFocus>OK</Button></div>}>
            <div role="alert" className="flex items-start gap-3 p-5 text-sm text-foreground">
              <ShieldAlert size={20} aria-hidden className="mt-0.5 shrink-0 text-(--warning)" />
              <p className="min-w-0">{blocked.message}</p>
            </div>
          </Drawer>
        </DrawerLayer>
      )}
      {confirm && (
        <DrawerLayer depth={20}>
          <ConfirmDialog open title={confirm.title} message={confirm.message} confirmLabel={confirm.confirmLabel} cancelLabel={confirm.cancelLabel}
            danger={confirm.danger} onConfirm={() => confirm.resolve(true)} onCancel={() => confirm.resolve(false)} />
        </DrawerLayer>
      )}
      {/* Top right on wide screens (clear of the page's own actions), full width at the top on phones. */}
      <div className="pointer-events-none fixed inset-x-0 top-3 z-[700] flex flex-col items-center gap-2 px-3 sm:inset-x-auto sm:right-4 sm:top-16 sm:items-end" aria-live="polite">
        {toasts.map((t) => {
          const { Icon, color } = TONES[t.tone];
          return (
            <div key={t.id} role={t.tone === "error" || t.tone === "warning" ? "alert" : "status"}
              className="pointer-events-auto flex w-full max-w-sm items-start gap-2.5 rounded-xl border border-border bg-card py-3 pl-4 pr-2 text-sm shadow-lg">
              <Icon size={16} aria-hidden className={cn("mt-0.5 shrink-0", color, t.tone === "loading" && "animate-spin")} />
              <span className="min-w-0 flex-1">{t.message}</span>
              <button type="button" aria-label="Dismiss" onClick={() => dismissToast(t.id)} className="shrink-0 rounded p-1 text-muted hover:bg-surface hover:text-foreground"><X size={14} /></button>
            </div>
          );
        })}
      </div>
    </>
  );
}
