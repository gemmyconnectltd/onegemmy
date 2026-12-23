import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { money } from "@/lib/api";
import { getShop } from "@/lib/shop";

export const metadata: Metadata = { title: "Delivery and policies" };

export default async function Policies({ params }: { params: Promise<{ shop: string }> }) {
  const shop = await getShop((await params).shop);
  if (!shop) notFound();
  return (
    <div className="mx-auto flex max-w-2xl flex-col gap-6">
      <h1 className="pesaa-page-title">Delivery and policies</h1>
      <section className="rounded-xl border border-border bg-card p-4 sm:p-5">
        <h2 className="pesaa-card-title mb-2">Receiving your order</h2>
        <ul className="flex flex-col gap-2 text-sm">
          <li>{shop.delivery.enabled ? <>Delivery: {shop.delivery.fee > 0 ? `${money(shop.delivery.fee, shop.currency)}, paid on delivery` : "no delivery fee"}.{shop.delivery.note ? ` ${shop.delivery.note}` : ""}</> : "This shop doesn't deliver."}</li>
          <li>{shop.pickup.enabled ? <>Pickup: free, at {shop.pickup.branch}{shop.pickup.location ? ` (${shop.pickup.location})` : ""}.{shop.pickup.note ? ` ${shop.pickup.note}` : ""}</> : "Pickup isn't offered."}</li>
          <li>Payment: no payment is taken online. {shop.name} confirms your order and how you pay.</li>
        </ul>
      </section>
      {shop.policies && (
        <section className="rounded-xl border border-border bg-card p-4 sm:p-5">
          <h2 className="pesaa-card-title mb-2">Store policies</h2>
          <p className="whitespace-pre-line text-sm leading-relaxed text-muted">{shop.policies}</p>
        </section>
      )}
    </div>
  );
}
