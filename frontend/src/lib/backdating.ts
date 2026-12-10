"use client";
import { useAuth } from "@/lib/auth";
import { useCurrentTenant } from "@/lib/api/hooks";

/** Recording a sale for an earlier date (Business Settings › Approval rules). Open to every till user unless the business requires
 *  the "Record sales for an earlier date" permission (orders:backdate; owners always have it). The server enforces the same rule. */
export function useBackdating(): { allowed: boolean; reasonRequired: boolean } {
  const { hasPermission } = useAuth();
  const rules = useCurrentTenant().data?.approval_rules ?? {};
  return {
    allowed: !rules.backdating_needs_permission || hasPermission("orders:backdate"),
    reasonRequired: !!rules.backdating_reason_required,
  };
}
