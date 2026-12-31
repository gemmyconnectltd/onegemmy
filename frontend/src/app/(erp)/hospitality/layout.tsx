import type { ReactNode } from "react";
import { ModuleLayout } from "@/components/dashboard/ModuleLayout";

export default function HospitalityLayout({ children }: { children: ReactNode }) {
  return <ModuleLayout module="hospitality">{children}</ModuleLayout>;
}
