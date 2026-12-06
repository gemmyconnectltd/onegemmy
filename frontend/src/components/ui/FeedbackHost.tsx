"use client";

import { useSyncExternalStore } from "react";
import { CheckCircle2, Info, XCircle } from "lucide-react";
import { ConfirmDialog } from "./ConfirmDialog";
import { DrawerLayer } from "./Drawer";
import { feedbackStore } from "@/lib/feedback";
import { cn } from "@/lib/utils";

const empty = { confirm: null, toasts: [] };

/** Renders the app's confirm dialog (above any open drawer) and its toasts. Mounted once in the providers. */
export function FeedbackHost() {
  const { confirm, toasts } = useSyncExternalStore(feedbackStore.subscribe, feedbackStore.get, () => empty);
  return (
    <>
      {confirm && (
        <DrawerLayer depth={20}>
          <ConfirmDialog open title={confirm.title} message={confirm.message} confirmLabel={confirm.confirmLabel} cancelLabel={confirm.cancelLabel}
            danger={confirm.danger} onConfirm={() => confirm.resolve(true)} onCancel={() => confirm.resolve(false)} />
        </DrawerLayer>
      )}
      <div className="pointer-events-none fixed inset-x-0 bottom-4 z-[700] flex flex-col items-center gap-2 px-4" aria-live="polite">
        {toasts.map((t) => {
          const Icon = t.tone === "error" ? XCircle : t.tone === "info" ? Info : CheckCircle2;
          return (
            <div key={t.id} role={t.tone === "error" ? "alert" : "status"}
              className="pointer-events-auto flex max-w-md items-center gap-2 rounded-xl border border-border bg-card px-4 py-3 text-sm shadow-lg">
              <Icon size={16} aria-hidden className={cn(t.tone === "error" ? "text-(--error)" : t.tone === "info" ? "text-muted" : "text-(--success)")} />
              <span>{t.message}</span>
            </div>
          );
        })}
      </div>
    </>
  );
}
