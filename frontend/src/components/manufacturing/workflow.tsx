"use client";
import { apiErrorMessage } from "@/lib/api/errors";
import Link from "next/link";
import { ToggleRight } from "lucide-react";
import { useMfgSettings } from "@/lib/api/hooks";
import type { MfgSwitch } from "@/lib/api/manufacturing";
import { useAppConfig } from "@/lib/appConfig";
import { fmtMoney } from "@/lib/config";

/** The manufacturing workflows this business switched on (Manufacturing › Settings). Every one is off until an owner switches it on;
 *  the server refuses their actions either way, this only decides what the screens offer. */
export function useMfgFlags() {
  const q = useMfgSettings();
  const flags = (q.data?.settings ?? {}) as Partial<Record<MfgSwitch, boolean>>;
  return { flags, on: (key: MfgSwitch) => flags[key] === true, loading: q.isLoading, canChange: q.data?.can_change ?? false,
    label: (key: MfgSwitch) => q.data?.switches.find((s) => s.key === key)?.label ?? key };
}

/** Shown instead of a page whose workflow is switched off. */
export function WorkflowOff({ name, help }: { name: string; help: string }) {
  const { canChange } = useMfgFlags();
  return (
    <div className="rounded-xl border border-border bg-card px-6 py-14 text-center">
      <ToggleRight size={32} className="mx-auto mb-3 text-muted" aria-hidden />
      <p className="pesaa-card-title text-foreground">{name} is switched off</p>
      <p className="mx-auto mt-1 max-w-md text-sm text-muted">{help}</p>
      {canChange ? (
        <Link href="/manufacturing/settings" className="mt-4 inline-block text-sm font-semibold text-accent underline-offset-2 hover:underline">
          Switch it on in Manufacturing settings
        </Link>
      ) : (
        <p className="mt-4 text-xs text-muted">An owner or administrator can switch it on in Manufacturing settings.</p>
      )}
    </div>
  );
}

export function useMoney() {
  const { currencySymbol } = useAppConfig();
  return (v: number | string | null | undefined) => (v == null || v === "" ? "—" : fmtMoney(Number(v), currencySymbol));
}

/** A quantity as people write it: 30, 2.5 (never 30.0000). */
export const qty = (v: number | string | null | undefined) => (v == null || v === "" ? "—" : Number(v).toLocaleString(undefined, { maximumFractionDigits: 4 }));

export function errorText(err: unknown, fallback: string) {
  return apiErrorMessage(err, fallback);
}
