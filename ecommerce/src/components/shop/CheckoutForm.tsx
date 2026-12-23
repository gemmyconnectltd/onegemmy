"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { Check, Store, Truck } from "lucide-react";
import { useEffect, useState } from "react";
import { ApiError, clientFetch, money, type Address, type Method, type Order, type Quote } from "@/lib/api";
import { Button, buttonVariants } from "@/components/ui/Button";
import { useShop } from "./ShopContext";
import { ISSUE_TEXT, useCartCheck } from "./useCartCheck";

type Fields = { full_name: string; phone: string; email: string; delivery_address: string; city: string; instructions: string };
type Step = "details" | "method" | "address" | "review";
const EMPTY: Fields = { full_name: "", phone: "", email: "", delivery_address: "", city: "", instructions: "" };

function check(step: Step, f: Fields): Partial<Record<keyof Fields, string>> {
  const e: Partial<Record<keyof Fields, string>> = {};
  if (step === "details") {
    if (f.full_name.trim().length < 2) e.full_name = "Enter your full name";
    if (!/^\+?\d{7,15}$/.test(f.phone.replace(/[\s\-().]/g, ""))) e.phone = "Enter a valid phone number, e.g. 0788 123 456";
    if (f.email.trim() && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(f.email.trim())) e.email = "Enter a valid email, or leave it empty";
  }
  if (step === "address") {
    if (f.delivery_address.trim().length < 3) e.delivery_address = "Enter the delivery address";
    if (f.city.trim().length < 2) e.city = "Enter the city or district";
  }
  return e;
}

/** One id per checkout attempt of this cart: sending it again (a retry, a double click) returns the same order, never a second one. */
function checkoutId(slug: string, signature: string): string {
  const key = `pesaa-shop-checkout:${slug}`;
  try {
    const saved = JSON.parse(sessionStorage.getItem(key) || "null");
    if (saved?.signature === signature && typeof saved.id === "string") return saved.id;
    const id = crypto.randomUUID();
    sessionStorage.setItem(key, JSON.stringify({ signature, id }));
    return id;
  } catch {
    return crypto.randomUUID();
  }
}

export function CheckoutForm() {
  const { shop, href, lines, ready, clear, account, token } = useShop();
  const { issues, checking, error: checkError, blocked } = useCartCheck();
  const router = useRouter();
  const methods: Method[] = [...(shop.delivery.enabled ? ["delivery" as const] : []), ...(shop.pickup.enabled ? ["pickup" as const] : [])];
  const [fields, setFields] = useState<Fields>(EMPTY);
  const [method, setMethod] = useState<Method>(methods[0] ?? "delivery");
  const [step, setStep] = useState<Step>("details");
  const [errors, setErrors] = useState<Partial<Record<keyof Fields, string>>>({});
  const [addresses, setAddresses] = useState<Address[]>([]);
  const [quote, setQuote] = useState<Quote | null>(null);
  const [quoting, setQuoting] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const fmt = (n: number) => money(n, shop.currency);
  const items = lines.map((l) => ({ product_id: l.product_id, variant_id: l.variant_id, packaging_id: l.packaging_id, quantity: l.quantity }));

  // Signed in: the details and the default saved address are filled in.
  useEffect(() => {
    if (!account || !token) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- prefill once from the signed-in account
    setFields((f) => ({ ...f, full_name: f.full_name || account.full_name, phone: f.phone || account.phone, email: f.email || account.email || "" }));
    clientFetch<Address[]>(`${encodeURIComponent(shop.slug)}/account/addresses`, { token }).then((list) => {
      setAddresses(list);
      const d = list.find((a) => a.is_default);
      if (d) setFields((f) => (f.delivery_address ? f : { ...f, delivery_address: d.address, city: d.city, instructions: d.instructions ?? "" }));
    }).catch(() => setAddresses([]));
  }, [account, token, shop.slug]);

  if (!ready) return <div className="h-40 animate-pulse rounded-xl bg-surface" aria-busy="true" aria-label="Loading checkout" />;
  if (lines.length === 0) {
    return (
      <div className="mx-auto max-w-md py-12 text-center">
        <h1 className="pesaa-page-title">Your cart is empty</h1>
        <p className="mt-1 text-sm text-muted">Add products to your cart before checking out.</p>
        <Link href={href("/products")} className={buttonVariants({ className: "mt-4" })}>Continue shopping</Link>
      </div>
    );
  }
  if (methods.length === 0) {
    return <p role="alert" className="mx-auto max-w-md py-12 text-center text-sm">This shop isn&apos;t taking orders right now. Contact {shop.name}{shop.phone ? ` on ${shop.phone}` : ""}.</p>;
  }

  const steps: Step[] = method === "delivery" ? ["details", "method", "address", "review"] : ["details", "method", "review"];
  const LABEL: Record<Step, string> = { details: "Your details", method: "Delivery or pickup", address: "Delivery address", review: "Review and place order" };
  const set = (name: keyof Fields) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => {
    setFields((f) => ({ ...f, [name]: e.target.value }));
    if (errors[name]) setErrors((x) => ({ ...x, [name]: undefined }));
  };

  async function loadQuote(m: Method) {
    setQuoting(true);
    setFailure(null);
    try { setQuote(await clientFetch<Quote>(`${encodeURIComponent(shop.slug)}/quote`, { method: "POST", body: { method: m, items } })); }
    catch (e) { setQuote(null); setFailure(e instanceof Error ? e.message : "The order couldn't be priced. Try again."); }
    finally { setQuoting(false); }
  }

  function next() {
    const found = check(step, fields);
    setErrors(found);
    if (Object.keys(found).length) { document.getElementById(Object.keys(found)[0])?.focus(); return; }
    const following = steps[steps.indexOf(step) + 1];
    if (following === "review") void loadQuote(method);
    setStep(following);
  }

  async function submit() {
    if (submitting || !quote) return;
    setSubmitting(true);
    setFailure(null);
    try {
      const order = await clientFetch<Order>(`${encodeURIComponent(shop.slug)}/orders`, { method: "POST", token, body: {
        checkout_id: checkoutId(shop.slug, JSON.stringify([items, method])), method,
        full_name: fields.full_name.trim(), phone: fields.phone.trim(), email: fields.email.trim() || null,
        delivery_address: method === "delivery" ? fields.delivery_address.trim() : null, city: method === "delivery" ? fields.city.trim() : null,
        instructions: fields.instructions.trim() || null, items,
      } });
      clear();
      try { sessionStorage.removeItem(`pesaa-shop-checkout:${shop.slug}`); } catch { /* nothing kept */ }
      router.replace(href(`/orders/${order.id}?t=${order.token}&placed=1`));
    } catch (err) {
      setFailure(err instanceof ApiError && err.status === 409
        ? "Prices changed since you added these items. Go back to your cart to see the current prices."
        : err instanceof Error ? err.message : "Your order couldn't be placed. Try again.");
      setSubmitting(false);
    }
  }

  const field = (name: keyof Fields, label: string, props: React.InputHTMLAttributes<HTMLInputElement> = {}, optional = false) => (
    <div>
      <label htmlFor={name} className="pesaa-label">{label}{optional && <span className="font-normal text-muted"> (optional)</span>}</label>
      <input id={name} name={name} value={fields[name]} onChange={set(name)} className="pesaa-control" aria-invalid={errors[name] ? true : undefined}
        aria-describedby={errors[name] ? `${name}-error` : undefined} required={!optional} {...props} />
      {errors[name] && <p id={`${name}-error`} className="mt-1 text-xs text-destructive">{errors[name]}</p>}
    </div>
  );
  const at = steps.indexOf(step);

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_340px] lg:items-start">
      <div className="flex flex-col gap-4">
        <h1 className="pesaa-page-title">Checkout</h1>
        {!account && (
          <p className="rounded-lg border border-border bg-surface px-3 py-2 text-sm">
            Checking out as a guest. <Link href={href("/account/login?next=/checkout")} className="font-medium text-primary hover:underline">Sign in</Link> to use saved addresses and follow your orders.
          </p>
        )}
        <ol className="flex flex-wrap gap-x-4 gap-y-1 text-xs" aria-label="Checkout steps">
          {steps.map((s, i) => (
            <li key={s} aria-current={s === step ? "step" : undefined} className={`inline-flex items-center gap-1.5 ${i <= at ? "font-medium text-foreground" : "text-muted"}`}>
              <span className={`flex size-5 items-center justify-center rounded-full text-[11px] ${i < at ? "bg-primary text-primary-foreground" : i === at ? "border-2 border-primary" : "border border-border"}`}>
                {i < at ? <Check className="size-3" aria-hidden /> : i + 1}
              </span>{LABEL[s]}
            </li>
          ))}
        </ol>

        <form onSubmit={(e) => { e.preventDefault(); if (step === "review") void submit(); else next(); }} noValidate
          className="flex flex-col gap-4 rounded-xl border border-border bg-card p-4 sm:p-5">
          <h2 className="pesaa-card-title">{LABEL[step]}</h2>

          {step === "details" && <>
            {field("full_name", "Full name", { autoComplete: "name", maxLength: 120 })}
            <div className="grid gap-4 sm:grid-cols-2">
              {field("phone", "Phone number", { type: "tel", autoComplete: "tel", inputMode: "tel", maxLength: 30 })}
              {field("email", "Email", { type: "email", autoComplete: "email", maxLength: 255 }, true)}
            </div>
          </>}

          {step === "method" && (
            <fieldset className="grid gap-3 sm:grid-cols-2">
              <legend className="sr-only">How you receive your order</legend>
              {methods.map((m) => (
                <label key={m} className={`flex cursor-pointer gap-3 rounded-lg border p-3 has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring ${method === m ? "border-primary bg-[var(--primary-light)]" : "border-border"}`}>
                  <input type="radio" name="method" value={m} checked={method === m} onChange={() => setMethod(m)} className="sr-only" />
                  {m === "delivery" ? <Truck className="size-5 shrink-0 text-primary" aria-hidden /> : <Store className="size-5 shrink-0 text-primary" aria-hidden />}
                  <span className="text-sm">
                    <span className="block font-medium">{m === "delivery" ? "Delivery" : "Pickup"}</span>
                    <span className="block text-muted">
                      {m === "delivery"
                        ? `${shop.delivery.fee > 0 ? `${fmt(shop.delivery.fee)}, paid on delivery` : "No delivery fee"}${shop.delivery.note ? `. ${shop.delivery.note}` : ""}`
                        : `Free, at ${shop.pickup.branch}${shop.pickup.location ? `, ${shop.pickup.location}` : ""}${shop.pickup.note ? `. ${shop.pickup.note}` : ""}`}
                    </span>
                  </span>
                </label>
              ))}
            </fieldset>
          )}

          {step === "address" && <>
            {addresses.length > 0 && (
              <div>
                <label htmlFor="saved" className="pesaa-label">Saved addresses</label>
                <select id="saved" className="pesaa-control" defaultValue="" onChange={(e) => {
                  const a = addresses.find((x) => x.id === e.target.value);
                  if (a) setFields((f) => ({ ...f, delivery_address: a.address, city: a.city, instructions: a.instructions ?? "" }));
                }}>
                  <option value="">Choose a saved address…</option>
                  {addresses.map((a) => <option key={a.id} value={a.id}>{[a.label, a.address, a.city].filter(Boolean).join(" · ")}</option>)}
                </select>
              </div>
            )}
            {field("delivery_address", "Delivery address", { autoComplete: "street-address", maxLength: 300, placeholder: "Street, house number, landmark" })}
            {field("city", "City or district", { autoComplete: "address-level2", maxLength: 100 })}
            <div>
              <label htmlFor="instructions" className="pesaa-label">Delivery instructions <span className="font-normal text-muted">(optional)</span></label>
              <textarea id="instructions" rows={3} maxLength={500} value={fields.instructions} onChange={set("instructions")} className="pesaa-control" />
            </div>
          </>}

          {step === "review" && (
            <div className="flex flex-col gap-3 text-sm">
              <dl className="grid gap-3 sm:grid-cols-2">
                <div><dt className="text-muted">Contact</dt><dd>{fields.full_name}<br />{fields.phone}{fields.email && <><br />{fields.email}</>}</dd></div>
                <div><dt className="text-muted">{method === "delivery" ? "Deliver to" : "Pickup"}</dt>
                  <dd>{method === "delivery" ? <>{fields.delivery_address}<br />{fields.city}</> : <>{shop.pickup.branch}{shop.pickup.location && <><br />{shop.pickup.location}</>}</>}</dd></div>
              </dl>
              <p className="text-xs text-muted">No payment is taken now. {shop.name} confirms the order and how you pay.</p>
            </div>
          )}

          {(failure || checkError) && <p role="alert" className="rounded-lg border border-destructive/30 bg-destructive/5 px-3 py-2 text-sm text-destructive">{failure || checkError}</p>}
          {blocked && <p className="text-sm text-destructive">Some items can&apos;t be ordered. <Link href={href("/cart")} className="underline">Review your cart</Link>.</p>}

          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
            {at > 0 ? <Button type="button" variant="ghost" onClick={() => { setStep(steps[at - 1]); setFailure(null); }}>Back</Button>
              : <Link href={href("/cart")} className={buttonVariants({ variant: "ghost" })}>Back to cart</Link>}
            {step === "review" ? (
              <Button type="submit" size="lg" disabled={submitting || quoting || !quote || checking || blocked}>
                {submitting ? "Placing your order…" : quoting ? "Checking prices…" : "Place order"}
              </Button>
            ) : (
              <Button type="submit" size="lg" disabled={checking || blocked}>Continue</Button>
            )}
          </div>
        </form>
      </div>

      <aside aria-label="Order summary" className="rounded-xl border border-border bg-card p-4 sm:p-5 lg:sticky lg:top-32">
        <h2 className="pesaa-card-title mb-3">Order summary</h2>
        <ul className="flex flex-col gap-3 text-sm">
          {lines.map((l) => (
            <li key={l.key}>
              <div className="flex justify-between gap-3">
                <span className="min-w-0">{l.name}{l.option && <span className="text-muted"> · {l.option}</span>}<span className="block text-xs text-muted">{l.quantity} × {fmt(l.price)}</span></span>
                <span className="shrink-0 font-medium">{fmt(l.price * l.quantity)}</span>
              </div>
              {issues[l.key] && <p className={`text-xs ${issues[l.key] === "gone" || issues[l.key] === "out" ? "text-destructive" : "text-[var(--warning)]"}`}>{ISSUE_TEXT[issues[l.key]]}</p>}
            </li>
          ))}
        </ul>
        <dl className="mt-4 flex flex-col gap-2 border-t border-border pt-3 text-sm">
          {step === "review" && quote ? <>
            <div className="flex justify-between"><dt className="text-muted">Subtotal</dt><dd>{fmt(quote.subtotal)}</dd></div>
            {quote.tax > 0 && <div className="flex justify-between"><dt className="text-muted">{quote.vat_added ? "VAT" : "VAT included"}</dt><dd>{fmt(quote.tax)}</dd></div>}
            <div className="flex justify-between"><dt className="text-muted">Order total</dt><dd>{fmt(quote.total)}</dd></div>
            {method === "delivery" && <div className="flex justify-between"><dt className="text-muted">Delivery{quote.delivery_fee > 0 ? " (paid on delivery)" : ""}</dt><dd>{quote.delivery_fee > 0 ? fmt(quote.delivery_fee) : "Free"}</dd></div>}
            <div className="flex justify-between text-base font-semibold"><dt>Total to pay</dt><dd>{fmt(quote.total_payable)}</dd></div>
          </> : <>
            <div className="flex justify-between"><dt className="text-muted">Subtotal</dt><dd>{fmt(lines.reduce((n, l) => n + l.price * l.quantity, 0))}</dd></div>
            <p className="text-xs text-muted">{shop.vat_added ? "VAT and delivery" : "Delivery"} are shown at the review step, priced by the shop.</p>
          </>}
        </dl>
      </aside>
    </div>
  );
}
