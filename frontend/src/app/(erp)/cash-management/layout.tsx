"use client";

import { Suspense, useState, type ReactNode } from "react";
import { DepositDrawer } from "@/components/cash/DepositDrawer";
import { CashDepositContext } from "@/components/cash/PageHeader";
import { RecordDrawers } from "@/components/cash/RecordDrawers";
import { ModuleLayout } from "@/components/dashboard/ModuleLayout";

/** Undeposited Funds (Cash Management when tills are on): its own Finance module. Like Inventory, each page carries its own
 *  header (CashPageHeader); the section shares the record drawers and the Record deposit drawer. */
export default function CashManagementLayout({ children }: { children: ReactNode }) {
  const [depositing, setDepositing] = useState(false);
  return (
    <ModuleLayout module="cash">
      <CashDepositContext.Provider value={() => setDepositing(true)}>
        <div className="min-w-0 space-y-4 md:space-y-5">
          {children}
          <Suspense fallback={null}><RecordDrawers /></Suspense>
          <DepositDrawer open={depositing} onClose={() => setDepositing(false)} />
        </div>
      </CashDepositContext.Provider>
    </ModuleLayout>
  );
}
