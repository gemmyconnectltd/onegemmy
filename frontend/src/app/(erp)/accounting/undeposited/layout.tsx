"use client";

import { Suspense, useState, type ReactNode } from "react";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { DepositDrawer } from "@/components/cash/DepositDrawer";
import { RecordDrawers } from "@/components/cash/RecordDrawers";
import { CASH_BASE, CashTabs } from "@/components/cash/shared";
import { useCashInbox, useCashOptions } from "@/lib/api/cashControl";

/** Undeposited funds: till cash from collection until it is banked, explained or reconciled. */
export default function UndepositedLayout({ children }: { children: ReactNode }) {
  const options = useCashOptions();
  const inbox = useCashInbox();
  const waiting = inbox.data ? inbox.data.review.length + inbox.data.mine.length + inbox.data.deposits.length + inbox.data.reconciliations.length : 0;
  const [depositing, setDepositing] = useState(false);
  const can = options.data?.can;
  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="pesaa-page-title">Undeposited funds</h1>
          <p className="mt-1 text-[13px] text-muted">Cash collected at the till until it is deposited, explained or reconciled.</p>
        </div>
        {can?.deposit && <Button onClick={() => setDepositing(true)}><Plus aria-hidden />Record deposit</Button>}
      </header>
      <CashTabs can={can} badges={{ [`${CASH_BASE}/approvals`]: waiting }} />
      {children}
      <Suspense fallback={null}><RecordDrawers /></Suspense>
      <DepositDrawer open={depositing} onClose={() => setDepositing(false)} />
    </div>
  );
}
