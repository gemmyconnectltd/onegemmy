"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowRight, Check, Package, Store, Users } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { PageLoader } from "@/components/ui/PageLoader";
import { BillingError, billingDate, billingMoney, planAllowance } from "@/components/billing/BillingShared";
import { hrefOf, storedBranchCount } from "@/components/onboarding/steps";
import { useBillingConfirm, useBillingOverview, useBillingPlanFeatures, useBillingPreview, useBillingRecords, useCurrentTenant } from "@/lib/api/hooks";
import type { BillingPlan, BillingQuote, BillingTerms, PlanBenefit } from "@/lib/api/billing";
import { useAuth } from "@/lib/auth";

/** Step 3, Choose your plan: the business picks its own plan; a free trial starts at once, otherwise an invoice is issued. */
export default function PlanStep() {
  const { hasPermission } = useAuth();
  const router = useRouter();
  const overview = useBillingOverview();
  const canManage = hasPermission("billing:update");
  const currentPlan = overview.data?.plan_name ?? null;
  const onDone = () => router.push(hrefOf("setup"));
  const tenant = useCurrentTenant();
  const plans = useBillingRecords("plans", { page: 1, page_size: 50 });
  const features = useBillingPlanFeatures();
  const benefitsOf = (planId: string, modules: string[]): PlanBenefit[] => features.data?.get(planId) ?? modules.map(key => ({ key, name: moduleLabel(key), benefit: null }));
  const [needBranches] = useState(storedBranchCount);
  const preview = useBillingPreview();
  const confirm = useBillingConfirm();
  const [cycle, setCycle] = useState<"monthly" | "annual">("monthly");
  const [quote, setQuote] = useState<BillingQuote | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [key, setKey] = useState(() => crypto.randomUUID());
  // Businesses in Rwanda pay the RWF price; everyone else gets the international (USD) plans.
  const country = tenant.data?.country?.trim().toLowerCase();
  const inRwanda = country ? country === "rwanda" || country === "rw" : tenant.data?.currency === "RWF";
  const currency = tenant.data ? (inRwanda ? "RWF" : "USD") : undefined;
  const options = (plans.data?.items ?? []).flatMap((p: BillingPlan) => {
    const price = p.prices.find(x => x.currency === currency) ?? (p.prices.length === 1 ? p.prices[0] : undefined);
    return price ? [{ plan: p, price }] : [];
  }).sort((a, b) => a.price.monthly - b.price.monthly);
  const choose = async (planId: string, price: BillingTerms) => {
    setSelected(planId); setQuote(null);
    try { const r = await preview.mutateAsync({ data: { plan_id: planId, currency: price.currency, cycle } }); setQuote(r.data); setKey(crypto.randomUUID()); } catch { /* shown above the plans */ }
  };

  if (currentPlan && !quote) return <div className="m-auto max-w-md text-center">
    <span className="mx-auto flex h-16 w-16 items-center justify-center rounded-full bg-primary/10 text-accent"><Check size={30} aria-hidden="true" /></span>
    <h2 className="mt-5 text-xl font-bold text-foreground">You’re on the {currentPlan} plan</h2>
    <p className="mt-2 text-sm text-muted">You can change your plan anytime in Settings › Plans &amp; Billing.</p>
    <Button className="mt-6" onClick={onDone}>Continue<ArrowRight size={16} aria-hidden="true" /></Button>
  </div>;

  // Yearly saving shown on the toggle: the best saving any plan gives against paying monthly for twelve months.
  const saving = Math.max(0, ...options.map(({ price }) => price.monthly > 0 ? Math.round((1 - price.annual / (price.monthly * 12)) * 100) : 0));
  // The cheapest plan that takes the branches the owner said they have (only when they said more than one).
  const fits = needBranches && needBranches > 1 ? options.find(({ price }) => price.max_branches == null || price.max_branches >= needBranches)?.plan.id : undefined;
  // Every benefit any plan gives, in the order the cheapest plans list them, for the comparison table.
  const rows = options.flatMap(({ plan, price }) => benefitsOf(plan.id, price.modules)).filter((b, i, all) => all.findIndex(x => x.key === b.key) === i);
  const chosen = options.find(o => o.plan.id === selected);
  const per = (c: string) => c === "annual" ? "year" : "month";

  return <div className="space-y-8">
    <div className="flex flex-wrap items-center justify-between gap-4">
      <p className="max-w-md text-sm text-muted">Pick the plan that fits your business today. You can upgrade or downgrade anytime.</p>
      <div role="radiogroup" aria-label="Billing cycle" className="inline-flex items-center rounded-lg border border-border bg-surface p-1">
        {(["monthly", "annual"] as const).map(c => <button key={c} type="button" role="radio" aria-checked={cycle === c} onClick={() => { setCycle(c); setQuote(null); setSelected(null); }} className={`inline-flex min-h-9 items-center gap-1.5 rounded-md px-4 text-xs font-semibold transition-colors ${cycle === c ? "bg-card text-foreground shadow-sm ring-1 ring-border" : "text-muted hover:text-foreground"}`}>{c === "monthly" ? "Monthly" : "Yearly"}{c === "annual" && saving > 0 && <span className="rounded-full bg-primary/10 px-1.5 py-0.5 text-[10px] font-bold text-accent">Save {saving}%</span>}</button>)}
      </div>
    </div>
    {!canManage && <p className="rounded-lg border border-border bg-surface p-3 text-sm text-muted">Only the business owner can choose the plan.</p>}
    <BillingError error={plans.error || preview.error || confirm.error} />
    {plans.isLoading || tenant.isLoading ? <PageLoader variant="compact" /> : options.length === 0 ? <p className="rounded-xl border border-border bg-surface p-5 text-sm text-muted">No plans are available for {currency ?? "your currency"} yet. Contact <a className="font-medium text-accent" href="mailto:support@pesaa.io">support@pesaa.io</a> and we’ll set you up.</p> : <>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {options.map(({ plan, price }) => {
          const active = selected === plan.id;
          const tooFew = !!needBranches && price.max_branches != null && price.max_branches < needBranches;
          const amount = cycle === "annual" ? price.annual : price.monthly;
          return <article key={plan.id} className={`relative flex flex-col rounded-xl border bg-card p-4 transition-all ${active ? "border-accent ring-2 ring-accent/25" : fits === plan.id ? "border-primary/50" : "border-border hover:border-primary/40"}`}>
            {fits === plan.id && <span className="absolute -top-2.5 left-4 rounded-full bg-primary px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-primary-foreground">Fits your {needBranches} branches</span>}
            <div className="flex items-start justify-between gap-2"><h3 className="text-base font-bold text-foreground">{plan.name}</h3>{price.trial_days > 0 && <span className="shrink-0 rounded-full bg-primary/10 px-2 py-0.5 text-[10px] font-semibold text-accent">{price.trial_days}-day trial</span>}</div>
            {plan.description && <p className="mt-1 line-clamp-3 min-h-12 text-xs text-muted">{plan.description}</p>}
            <p className="mt-3 text-lg sm:text-xl font-extrabold tracking-tight text-foreground">{billingMoney(amount, price.currency)}<span className="text-xs font-normal text-muted"> /{per(cycle)}</span></p>
            {cycle === "annual" && price.annual > 0 && <p className="text-[11px] text-muted">{billingMoney(Math.round(price.annual / 12), price.currency)} a month, paid yearly</p>}
            <ul className="mt-3 space-y-1.5 border-t border-border pt-3 text-xs text-foreground">
              <li className="flex gap-2"><Users size={14} className="mt-px shrink-0 text-accent" aria-hidden="true" />{planAllowance(price.included_users, price.max_users, price.seat_monthly, price.currency, "user")}</li>
              <li className="flex gap-2"><Store size={14} className="mt-px shrink-0 text-accent" aria-hidden="true" />{planAllowance(price.included_branches, price.max_branches, price.branch_monthly, price.currency, "branch")}</li>
              <li className="flex gap-2"><Package size={14} className="mt-px shrink-0 text-accent" aria-hidden="true" />{price.max_products == null ? "Unlimited products" : `Up to ${price.max_products.toLocaleString()} products`}</li>
              <li className="flex gap-2"><Check size={14} className="mt-px shrink-0 text-accent" aria-hidden="true" />{benefitsOf(plan.id, price.modules).length} features</li>
            </ul>
            {tooFew && <p className="mt-3 rounded-md bg-(--warning)/10 px-2.5 py-1.5 text-[11px] font-medium text-(--warning)">Allows {price.max_branches === 1 ? "1 branch" : `${price.max_branches} branches`}; you have {needBranches}.</p>}
            <Button className="mt-4 w-full" size="sm" variant={active ? "default" : "secondary"} disabled={!canManage || preview.isPending} loading={preview.isPending && active} loadingLabel="Calculating…" onClick={() => void choose(plan.id, price)}>{active && quote ? <><Check size={15} aria-hidden="true" />Selected</> : <>Choose<span className="sr-only"> {plan.name}</span></>}</Button>
          </article>;
        })}
      </div>

      <section aria-labelledby="compare-heading">
        <h3 id="compare-heading" className="text-sm font-bold text-foreground">Compare what’s included</h3>
        <p className="mt-0.5 text-xs text-muted">What each part of Pesaa does for your business.</p>
        <div className="mt-3 overflow-x-auto rounded-xl border border-border">
          <table className="w-full min-w-[560px] border-collapse text-sm">
            <thead><tr className="border-b border-border bg-surface">
              <th scope="col" className="px-4 py-3 text-left text-xs font-semibold text-muted">Feature</th>
              {options.map(({ plan }) => <th key={plan.id} scope="col" className={`w-24 px-2 py-3 text-center text-xs font-bold ${selected === plan.id ? "bg-primary/10 text-accent" : "text-foreground"}`}>{plan.name}</th>)}
            </tr></thead>
            <tbody>
              {rows.map(row => <tr key={row.key} className="border-b border-border last:border-0">
                <th scope="row" className="px-4 py-2.5 text-left font-normal"><span className="block font-semibold text-foreground">{row.name}</span>{row.benefit && <span className="block text-xs text-muted">{row.benefit}</span>}</th>
                {options.map(({ plan, price }) => {
                  const has = benefitsOf(plan.id, price.modules).some(b => b.key === row.key);
                  return <td key={plan.id} className={`px-2 py-2.5 text-center ${selected === plan.id ? "bg-primary/5" : ""}`}>{has ? <><Check size={16} className="mx-auto text-accent" aria-hidden="true" /><span className="sr-only">Included</span></> : <><span className="text-muted" aria-hidden="true">—</span><span className="sr-only">Not included</span></>}</td>;
                })}
              </tr>)}
            </tbody>
          </table>
        </div>
      </section>
    </>}

    {selected && <section aria-live="polite" className="sticky bottom-3 z-20 rounded-xl border border-border bg-card/95 p-4 shadow-lg backdrop-blur sm:p-5">
      {!quote ? <p className="text-sm text-muted">{preview.isPending ? `Working out the price for ${chosen?.plan.name ?? "this plan"}…` : "We couldn’t work out the price. Choose the plan again."}</p> : <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="min-w-0">
          <p className="text-sm font-bold text-foreground">{quote.plan_name} · {quote.cycle === "annual" ? "Yearly" : "Monthly"}</p>
          <p className="mt-0.5 text-xs text-muted">{quote.trial ? `Free until ${billingDate(quote.period_end)}, then ${billingMoney(quote.recurring, quote.currency)} per ${per(quote.cycle)}, tax included.` : `${billingMoney(quote.recurring, quote.currency)} per ${per(quote.cycle)}, tax included. Next billing ${billingDate(quote.period_end)}.${quote.due_now > 0 ? " Pay the invoice with mobile money after confirming." : ""}`}</p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <div className="text-right"><p className="text-[11px] text-muted">Due now</p><p className="text-lg sm:text-xl font-extrabold tracking-tight text-foreground">{billingMoney(quote.due_now, quote.currency)}</p></div>
          <Button variant="secondary" onClick={() => { setQuote(null); setSelected(null); }}>Change</Button>
          <Button loading={confirm.isPending} loadingLabel="Activating…" onClick={async () => { try { await confirm.mutateAsync({ quoteId: quote.quote_id, key }); setQuote(null); onDone(); } catch { /* shown above */ } }}>{quote.trial ? "Start free trial" : "Confirm plan"}<ArrowRight size={16} aria-hidden="true" /></Button>
        </div>
      </div>}
    </section>}
  </div>;
}

const ACRONYMS = new Set(["crm", "hr", "pos", "vat"]);
/** "crm" → "CRM", "cash_management" → "Cash management". */
const moduleLabel = (key: string) => key.split("_").map((w, i) => ACRONYMS.has(w) ? w.toUpperCase() : i === 0 ? w.charAt(0).toUpperCase() + w.slice(1) : w).join(" ");
