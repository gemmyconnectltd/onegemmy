import { ModuleLayout } from "@/components/dashboard/ModuleLayout";
import type { ReactNode } from "react";

export default function PharmacyLayout({ children }: { children: ReactNode }) {
  return <ModuleLayout module="pharmacy">{children}</ModuleLayout>;
}
