"use client";

import Link from "next/link";
import { Suspense, useState, type ReactNode } from "react";
import { Plus } from "lucide-react";
import { DepositDrawer } from "@/components/cash/DepositDrawer";
import { RecordDrawers } from "@/components/cash/RecordDrawers";
import { CASH_BASE } from "@/components/cash/shared";
import { ModuleLayout } from "@/components/dashboard/ModuleLayout";
import { Button } from "@/components/ui/Button";
import { useCashOptions, usePendingSummary } from "@/lib/api/cashControl";
import { CASH_MODULE_NAME } from "@/lib/navigation";

/** Cash Management: its own Finance module (beside Expenses and Debt Management) for till cash from collection until it is
 *  banked, explained or reconciled. The ledger side (Cash on Hand, deposits as transfers) stays in Accounting. */
export default function CashManagementLayout({ children }: { children: ReactNode }) {
  const options = useCashOptions();
  const { waiting } = usePendingSummary();  // one shared query, refreshed after every deposit, decision, reversal and reopen
  const [depositing, setDepositing] = useState(false);
  const can = options.data?.can;
  return (
    <ModuleLayout module="cash">
      <div className="space-y-5">
        <header className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <h1 className="pesaa-page-title">{CASH_MODULE_NAME}</h1>
            <p className="mt-1 text-[13px] text-muted">Tills, the cash they collect, and every franc until it is deposited, explained or reconciled.</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {waiting > 0 && <Link href={`${CASH_BASE}/approvals`} className="inline-flex h-10 items-center gap-1.5 rounded-lg border border-(--warning)/40 bg-(--warning)/10 px-3 text-sm font-semibold text-(--warning) hover:bg-(--warning)/15">
              {waiting} waiting for you</Link>}
            {can?.deposit && <Button onClick={() => setDepositing(true)}><Plus aria-hidden />Record deposit</Button>}
          </div>
        </header>
        {children}
        <Suspense fallback={null}><RecordDrawers /></Suspense>
        <DepositDrawer open={depositing} onClose={() => setDepositing(false)} />
      </div>
    </ModuleLayout>
  );
}
