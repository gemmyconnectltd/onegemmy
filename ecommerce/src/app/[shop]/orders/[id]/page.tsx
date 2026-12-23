import type { Metadata } from "next";
import Link from "next/link";
import { headers } from "next/headers";
import { notFound } from "next/navigation";
import { Check, CheckCircle2, Circle } from "lucide-react";
import { money, serverGet, when, type Order } from "@/lib/api";
import { getShop } from "@/lib/shop";
import { buttonVariants } from "@/components/ui/Button";

export const metadata: Metadata = { title: "Your order", robots: { index: false } };
const UUID = /^[0-9a-f-]{36}$/i;

function tone(status: string) {
  if (status === "Cancelled" || status === "Delivery problem") return "pesaa-badge-error";
  if (status === "Delivered" || status === "Confirmed" || status === "Paid") return "pesaa-badge-success";
  return "pesaa-badge-warning";
}

export default async function OrderPage({ params, searchParams }: { params: Promise<{ shop: string; id: string }>; searchParams: Promise<{ t?: string; placed?: string }> }) {
  const [{ shop: slug, id }, { t, placed }] = await Promise.all([params, searchParams]);
  const shop = await getShop(slug);
  if (!shop || !UUID.test(id) || !t || !/^[0-9a-f]{16,64}$/.test(t)) notFound();
  const order = await serverGet<Order>(`${encodeURIComponent(slug)}/orders/${id}?t=${t}`);
  if (!order) notFound();
  const base = (await headers()).get("x-shop-base") ?? `/${shop.slug}`;
  const fmt = (n: number) => money(n, order.currency);
  const f = order.fulfilment;
  return (
    <div className="mx-auto flex max-w-2xl flex-col gap-6">
      {placed ? (
        <div className="text-center">
          <CheckCircle2 className="mx-auto size-10 text-primary" aria-hidden />
          <h1 className="pesaa-page-title mt-2">Thank you, your order has been placed</h1>
          <p className="mt-1 text-sm text-muted">{order.business.name} has received it and will contact you to confirm {f.method === "pickup" ? "pickup" : "delivery"} and payment.</p>
        </div>
      ) : (
        <h1 className="pesaa-page-title">Order {order.reference}</h1>
      )}

      <section className="rounded-xl border border-border bg-card p-4 sm:p-5">
        <dl className="grid gap-3 text-sm sm:grid-cols-4">
          <div><dt className="text-muted">Order reference</dt><dd className="font-mono font-semibold">{order.reference}</dd></div>
          <div><dt className="text-muted">Placed</dt><dd>{when(order.placed_at)}</dd></div>
          <div><dt className="text-muted">Status</dt><dd><span className={`pesaa-badge ${tone(order.status)}`}>{order.status}</span></dd></div>
          <div><dt className="text-muted">Payment</dt><dd><span className={`pesaa-badge ${tone(order.payment_status)}`}>{order.payment_status}</span></dd></div>
        </dl>
      </section>

      <section aria-labelledby="track-title" className="rounded-xl border border-border bg-card p-4 sm:p-5">
        <h2 id="track-title" className="pesaa-card-title mb-3">Tracking</h2>
        <ol className="flex flex-col gap-3">
          {order.timeline.map((step) => (
            <li key={step.key} className="flex items-start gap-3 text-sm">
              {step.done
                ? <span className="mt-0.5 flex size-5 items-center justify-center rounded-full bg-primary text-primary-foreground"><Check className="size-3" aria-hidden /></span>
                : <Circle className="mt-0.5 size-5 text-border" aria-hidden />}
              <div>
                <p className={step.done ? "font-medium" : "text-muted"}>{step.label}<span className="sr-only">{step.done ? " (done)" : " (not yet)"}</span></p>
                {step.at && <p className="text-xs text-muted">{when(step.at)}</p>}
              </div>
            </li>
          ))}
        </ol>
      </section>

      <section aria-labelledby="items-title" className="rounded-xl border border-border bg-card p-4 sm:p-5">
        <h2 id="items-title" className="pesaa-card-title mb-3">Items</h2>
        <ul className="flex flex-col gap-3 text-sm">
          {order.items.map((item, i) => (
            <li key={i} className="flex justify-between gap-3">
              <span>
                {item.product_id ? <Link href={`${base}/products/${item.product_id}`} className="hover:text-primary">{item.name}</Link> : item.name}
                {item.option && <span className="text-muted"> · {item.option}</span>}
                <span className="block text-xs text-muted">{item.quantity} × {fmt(item.unit_price)}</span>
              </span>
              <span className="shrink-0 font-medium">{fmt(item.line_total)}</span>
            </li>
          ))}
        </ul>
        <dl className="mt-4 flex flex-col gap-2 border-t border-border pt-3 text-sm">
          <div className="flex justify-between"><dt className="text-muted">Subtotal</dt><dd>{fmt(order.subtotal)}</dd></div>
          {order.discount > 0 && <div className="flex justify-between"><dt className="text-muted">Discount</dt><dd>−{fmt(order.discount)}</dd></div>}
          {order.tax > 0 && <div className="flex justify-between"><dt className="text-muted">{shop.vat_added ? "VAT" : "VAT included"}</dt><dd>{fmt(order.tax)}</dd></div>}
          <div className="flex justify-between"><dt className="text-muted">Order total</dt><dd>{fmt(order.total)}</dd></div>
          {order.delivery_fee > 0 && <div className="flex justify-between"><dt className="text-muted">Delivery fee (paid on delivery)</dt><dd>{fmt(order.delivery_fee)}</dd></div>}
          <div className="flex justify-between text-base font-semibold"><dt>Total to pay</dt><dd>{fmt(order.total_payable)}</dd></div>
          {order.paid > 0 && <div className="flex justify-between"><dt className="text-muted">Paid</dt><dd>{fmt(order.paid)}</dd></div>}
        </dl>
      </section>

      <section aria-labelledby="delivery-title" className="rounded-xl border border-border bg-card p-4 sm:p-5">
        <h2 id="delivery-title" className="pesaa-card-title mb-2">{f.method === "pickup" ? "Pickup" : "Delivery"}</h2>
        <dl className="grid gap-2 text-sm sm:grid-cols-2">
          <div><dt className="text-muted">Contact</dt><dd>{f.name}<br />{f.phone}{f.email && <><br />{f.email}</>}</dd></div>
          {f.method === "pickup" ? (
            <div><dt className="text-muted">Collect at</dt><dd>{f.pickup?.branch ?? order.business.name}{f.pickup?.location && <><br />{f.pickup.location}</>}</dd></div>
          ) : (
            <div><dt className="text-muted">Deliver to</dt><dd>{f.address}{f.city && <><br />{f.city}</>}</dd></div>
          )}
          {f.instructions && <div className="sm:col-span-2"><dt className="text-muted">Instructions</dt><dd>{f.instructions}</dd></div>}
        </dl>
      </section>

      <p className="text-center text-xs text-muted">Keep this page&apos;s link to follow your order{order.business.phone ? `, or call ${order.business.phone}` : ""}.</p>
      <div className="flex flex-wrap justify-center gap-2">
        <Link href={`${base}/products`} className={buttonVariants()}>Continue shopping</Link>
        <Link href={`${base}/account`} className={buttonVariants({ variant: "outline" })}>My orders</Link>
      </div>
    </div>
  );
}
