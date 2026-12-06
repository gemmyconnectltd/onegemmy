"use client";

import Link from "next/link";
import { createContext, useContext, type ReactNode } from "react";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { useCashOptions, usePendingSummary } from "@/lib/api/cashControl";
import { CASH_BASE } from "./shared";

/** Opens the module's Record deposit drawer (owned by the section layout, so every page shares one). */
export const CashDepositContext = createContext<() => void>(() => {});

/**
 * The page header every Undeposited Funds page uses, the same as Inventory's: the page's own title and description on the
 * left; its filters (period, branch), "waiting for you" and Record deposit on the right.
 */
export function CashPageHeader({ title, description, children, deposit = true }: {
  title: string; description: string; children?: ReactNode; deposit?: boolean;
}) {
  const options = useCashOptions();
  const { waiting } = usePendingSummary();
  const openDeposit = useContext(CashDepositContext);
  const can = options.data?.can;
  return (
    <header className="flex flex-wrap items-start justify-between gap-3 pesaa-responsive-toolbar">
      <div className="min-w-0">
        <h1 className="pesaa-page-title text-foreground">{title}</h1>
        <p className="mt-0.5 text-sm text-muted">{description}</p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {children}
        {waiting > 0 && <Link href={`${CASH_BASE}/approvals`} className="inline-flex h-10 items-center gap-1.5 rounded-lg border border-(--warning)/40 bg-(--warning)/10 px-3 text-sm font-semibold text-(--warning) hover:bg-(--warning)/15">
          {waiting} waiting for you</Link>}
        {deposit && can?.deposit && <Button onClick={openDeposit}><Plus aria-hidden />Record deposit</Button>}
      </div>
    </header>
  );
}
