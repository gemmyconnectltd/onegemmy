import type { ReactNode } from "react";
import { ModuleLayout } from "@/components/dashboard/ModuleLayout";

/** Tax Management: its own Finance module. Each page carries its own header (TaxPageHeader). */
export default function TaxLayout({ children }: { children: ReactNode }) {
  return (
    <ModuleLayout module="tax">
      <div className="min-w-0 space-y-4 md:space-y-5">{children}</div>
    </ModuleLayout>
  );
}
