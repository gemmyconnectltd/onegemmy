"use client";

import { usePathname } from "next/navigation";
import { useAuth } from "@/lib/auth";
import { useMyEntitlements } from "@/lib/api/hooks";
import { featureForPath } from "@/lib/moduleAvailability";
import { noticeFor, partForPath, readOnlyReason } from "@/lib/featureParts";

export type FeatureActionKey = "create" | "edit" | "delete" | "approve" | "import" | "export";
const WRITES: FeatureActionKey[] = ["create", "edit", "delete", "approve", "import"];

/** Which actions Pesaa's controls block on the current page (module and part), and why. Shared buttons use it to
 *  hide or disable themselves; the server refuses the same actions either way. */
export function useFeatureActions(): { blocked: Set<FeatureActionKey>; reason: string | null } {
  const pathname = usePathname();
  const { user } = useAuth();
  const { data } = useMyEntitlements({ enabled: !!user?.tenantId });
  const blocked = new Set<FeatureActionKey>();
  const moduleKey = featureForPath(pathname)?.key ?? null;
  const part = partForPath(pathname);
  for (const key of [moduleKey, part?.key]) {
    const c = key ? data?.controls?.[key] : undefined;
    if (!c) continue;
    if (!c.writable) WRITES.forEach((a) => blocked.add(a));
    c.blocked_actions.forEach((a) => blocked.add(a as FeatureActionKey));
  }
  if (readOnlyReason(pathname, data?.parts)) WRITES.forEach((a) => blocked.add(a));
  const notice = blocked.size ? noticeFor(pathname, moduleKey, data?.parts, data?.controls) : null;
  return { blocked, reason: notice?.message ?? (blocked.size ? "This action is switched off here by Pesaa." : null) };
}

const METHOD_PARTS: Record<string, string> = { cash: "pos.cash", mobile: "pos.mobile_money", card: "pos.card", split: "pos.split" };

/** Every switchable part of the till and the section it sits in (see backend feature_tree.TREE). */
const POS_PARTS: Record<string, string | null> = {
  "pos.cash": "pos.payments", "pos.mobile_money": "pos.payments", "pos.card": "pos.payments", "pos.split": "pos.payments",
  "pos.manual_discounts": null,
  "pos.credit": "pos.paying_later", "pos.partial": "pos.paying_later",
  "pos.hold": "pos.till_tools", "pos.quotes": "pos.till_tools", "pos.returns": "pos.till_tools",
  "pos.price_change": "pos.cashier", "pos.backdate": "pos.cashier", "pos.new_customer": "pos.cashier", "pos.notes": "pos.cashier",
};

/** Parts of the till that are off for this business: switched off by Pesaa, restricted for it (by its industry or by hand)
 *  or not opened to it. The till hides them; the server refuses the ones a sale carries. */
export function usePosPartsOff(): Set<string> {
  const { user } = useAuth();
  const { data } = useMyEntitlements({ enabled: !!user?.tenantId });
  const off = new Set<string>();
  const closed = (key: string | null) => { const c = key ? data?.controls?.[key] : undefined; return !!c && (!c.visible || !c.writable); };
  for (const [key, section] of Object.entries(POS_PARTS)) {
    const status = data?.parts?.[key];
    if (closed(key) || closed(section) || status === "restricted" || status === "switched_off") off.add(key);
  }
  return off;
}

/** Payment methods (and split) that are off at the till. The server refuses them too. */
export function useDisabledPayMethods(): Set<string> {
  const parts = usePosPartsOff();
  return new Set(Object.entries(METHOD_PARTS).filter(([, key]) => parts.has(key)).map(([method]) => method));
}
