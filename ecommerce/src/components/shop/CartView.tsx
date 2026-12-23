"use client";

import Link from "next/link";
import { Trash2 } from "lucide-react";
import { money } from "@/lib/api";
import { buttonVariants } from "@/components/ui/Button";
import { ProductImage } from "./ProductImage";
import { Recommended } from "./Recommended";
import { QuantityInput } from "./QuantityInput";
import { useShop } from "./ShopContext";
import { ISSUE_TEXT, useCartCheck } from "./useCartCheck";

export function CartView() {
  const { shop, href, lines, ready, count, subtotal, setQuantity, remove } = useShop();
  const { issues, checking, error, blocked } = useCartCheck();
  const fmt = (n: number) => money(n, shop.currency);
  const qty = Math.round(count * 1000) / 1000;

  if (!ready) return <div className="h-40 animate-pulse rounded-xl bg-surface" aria-busy="true" aria-label="Loading your cart" />;
  if (lines.length === 0) {
    return (
      <div className="mx-auto max-w-md py-12 text-center">
        <h1 className="pesaa-page-title">Your cart is empty</h1>
        <p className="mt-1 text-sm text-muted">Browse the shop and add the products you want.</p>
        <Link href={href("/")} className={buttonVariants({ className: "mt-4" })}>Continue shopping</Link>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-10">
    <div className="grid gap-6 lg:grid-cols-[1fr_320px] lg:items-start">
      <section aria-labelledby="cart-title">
        <h1 id="cart-title" className="pesaa-page-title mb-4">Cart</h1>
        {error && <p role="alert" className="mb-3 rounded-lg border border-border bg-surface px-3 py-2 text-sm">{error}</p>}
        <ul className="divide-y divide-border rounded-xl border border-border bg-card">
          {lines.map((l) => (
            <li key={l.key} className="flex gap-3 p-3 sm:gap-4 sm:p-4">
              <Link href={href(`/products/${l.product_id}`)} className="shrink-0" tabIndex={-1} aria-hidden>
                <ProductImage src={l.image_url} alt="" className="size-16 rounded-lg sm:size-20" />
              </Link>
              <div className="flex min-w-0 flex-1 flex-col gap-2">
                <div className="flex justify-between gap-3">
                  <div className="min-w-0">
                    <Link href={href(`/products/${l.product_id}`)} className="text-sm font-medium hover:text-primary">{l.name}</Link>
                    {l.option && <p className="text-xs text-muted">{l.option}</p>}
                    <p className="text-xs text-muted">{fmt(l.price)} each</p>
                  </div>
                  <p className="shrink-0 text-sm font-semibold">{fmt(l.price * l.quantity)}</p>
                </div>
                {issues[l.key] && <p className={`text-xs ${issues[l.key] === "gone" || issues[l.key] === "out" ? "text-destructive" : "text-[var(--warning)]"}`}>{ISSUE_TEXT[issues[l.key]]}</p>}
                <div className="flex items-center justify-between gap-3">
                  {issues[l.key] === "gone" || issues[l.key] === "out" ? <span /> : (
                    <QuantityInput size="sm" value={l.quantity} max={l.max} whole={l.whole} label={`Quantity of ${l.name}`} onChange={(n) => setQuantity(l.key, n)} />
                  )}
                  <button type="button" onClick={() => remove(l.key)} className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs text-muted hover:bg-surface hover:text-destructive">
                    <Trash2 className="size-3.5" aria-hidden /> Remove
                  </button>
                </div>
              </div>
            </li>
          ))}
        </ul>
        <Link href={href("/")} className={buttonVariants({ variant: "ghost", className: "mt-3" })}>Continue shopping</Link>
      </section>

      <aside aria-label="Summary" className="rounded-xl border border-border bg-card p-4 lg:sticky lg:top-24">
        <dl className="flex flex-col gap-2 text-sm">
          <div className="flex justify-between"><dt className="text-muted">Items</dt><dd>{qty}</dd></div>
          <div className="flex justify-between text-base font-semibold"><dt>Subtotal</dt><dd>{fmt(subtotal)}</dd></div>
        </dl>
        <p className="mt-2 text-xs text-muted">{shop.vat_added ? "VAT is added to the total at checkout." : "Prices include any taxes."} Delivery and pickup options are at checkout.</p>
        {blocked || checking || error ? (
          <button type="button" disabled className={buttonVariants({ size: "lg", className: "mt-4 w-full" })}>
            {checking ? "Checking prices and stock…" : "Checkout"}
          </button>
        ) : (
          <Link href={href("/checkout")} className={buttonVariants({ size: "lg", className: "mt-4 w-full" })}>Checkout</Link>
        )}
      </aside>
    </div>
    <Recommended />
    </div>
  );
}
