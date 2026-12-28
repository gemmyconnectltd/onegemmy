import type { ReactNode } from "react";
import { ModuleLayout } from "@/components/dashboard/ModuleLayout";

export default function InsuranceLayout({ children }: { children: ReactNode }) {
  return <ModuleLayout module="insurance">{children}</ModuleLayout>;
}
