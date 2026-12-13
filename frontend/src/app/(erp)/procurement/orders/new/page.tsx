"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { PurchaseEditor } from "@/components/procurement/PurchaseEditor";
import { useAuth } from "@/lib/auth";
function NewPurchase() {
  const params = useSearchParams();
  const router = useRouter();
  const {hasPermission} = useAuth();
  if (!hasPermission("purchase_orders:create")) return <p role="alert">You do not have permission to create purchase orders.</p>;
  return <PurchaseEditor page prefillProductId={params.get("product") || undefined} onClose={() => router.push("/procurement/orders")} onSaved={order => router.push(`/procurement/orders/${order.id}`)} />;
}

export default function NewPurchasePage() {
  return <Suspense fallback={null}><NewPurchase /></Suspense>;
}
