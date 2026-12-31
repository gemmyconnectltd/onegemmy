"use client";

import { useEffect, useId, useState } from "react";
import { CircleCheck } from "lucide-react";
import { CardFields, EMPTY_CARD, cardBody, cardProblems, type CardValues } from "@/components/insurance/CardForm";
import { InsurerTile } from "@/components/insurance/InsurerTile";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FieldErrors, Input, Select } from "@/components/ui/Form";
import { FormErrorSummary, MoneyField } from "@/components/ui/FormKit";
import type { ApiCustomer } from "@/lib/api";
import { apiErrorMessage, fieldErrorsOf } from "@/lib/api/errors";
import { useCreateCustomer, useCustomers } from "@/lib/api/hooks";
import { insuranceApi, useInsurers, type Insurer } from "@/lib/api/insurance";
import { useDebouncedValue } from "@/lib/useDebouncedValue";
import { useSubmit } from "@/lib/useSubmit";

const digits = (v: string | null | undefined) => (v ?? "").replace(/\D/g, "");
/** 0788 640 112 and +250 788 640 112 are the same phone: compare the last nine digits. */
const samePhone = (a: string, b: string | null | undefined) => digits(a).length >= 9 && digits(a).slice(-9) === digits(b).slice(-9);
const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };

/** A new customer of a business that works with insurers, in a full window: first who they are and their insurer, then their card. At the
 *  till (`sale`) the sale stays in view and only the name is needed; on the Customers page (`office`) the TIN is required and the
 *  customer's type, status and credit limit can be set. Businesses without the Insurance module keep the short forms. */
export function NewCustomerPage({ initialName = "", customers, sale, office, onClose, onPicked }: {
  initialName?: string; customers: ApiCustomer[]; onClose: () => void;
  sale?: { lines: { id: string; name: string; note: string; total: number }[]; total: number; money: (v: number) => string };
  /** `creditCurrency` only for someone who may set a credit limit. */
  office?: { types: string[]; creditCurrency?: string; onOpenExisting: (customer: ApiCustomer) => void };
  /** The customer was saved, or (at the till) an existing one was chosen instead. */
  onPicked: (id: string, name: string, cardId?: string) => void;
}) {
  const formId = useId();
  const [who, setWho] = useState({ type: "individual", name: initialName, phone: "", birthday: "", address: "", email: "", tin: "", active: true, creditLimit: "" });
  const person = who.type === "individual" || who.type === "vip";
  const [insurer, setInsurer] = useState<Insurer | null>(null);
  const [card, setCard] = useState<CardValues>(EMPTY_CARD);
  const [step, setStep] = useState<"details" | "card">("details");
  const [tried, setTried] = useState(false);
  const insurers = useInsurers(true);
  const create = useCreateCustomer();

  // The till's shortcuts (F8 hold, F9 pay…) must not act on the sale behind this window.
  useEffect(() => {
    const stop = (e: KeyboardEvent) => { if (["F2", "F4", "F8", "F9"].includes(e.key)) { e.preventDefault(); e.stopImmediatePropagation(); } };
    window.addEventListener("keydown", stop, true);
    return () => window.removeEventListener("keydown", stop, true);
  }, []);

  // The same phone or email is the same person: offer them instead of creating a second record. The till holds the first customers
  // only, so the phone is looked up on the server too.
  const phoneTail = digits(who.phone).length >= 9 ? digits(who.phone).slice(-9) : "";
  const wanted = useDebouncedValue(phoneTail);
  const found = useCustomers(1, 5, wanted || undefined, undefined, { enabled: !!wanted });
  const email = who.email.trim().toLowerCase();
  const byPhone = phoneTail ? [...customers, ...(found.data?.items ?? [])].find((c) => samePhone(who.phone, c.phone)) : undefined;
  const duplicate = byPhone ?? (email ? customers.find((c) => (c.email ?? "").toLowerCase() === email) : undefined);
  // The till uses the existing customer. The office is only warned: a family may share one phone.
  const usesExisting = !!duplicate && !office;
  const phoneIsNew = !!phoneTail && wanted === phoneTail && found.isSuccess && !found.isFetching && !byPhone;

  const save = useSubmit(async (withCard: boolean) => {
    const res = await create.mutateAsync({
      name: who.name.trim(), phone: who.phone.trim() || null, email: who.email.trim() || null, address: who.address.trim() || null, tin: who.tin.trim() || null,
      birthday: person ? who.birthday || null : null, customer_type: who.type, source: office ? "customers" : "pos", is_active: who.active,
      ...(office?.creditCurrency ? { credit_daily_limit: who.creditLimit.trim() || null } : {}), ...(withCard ? { insurance: cardBody(card) } : {}),
    });
    // The customer is saved by now: if their card can't be read back, the cashier picks it in the payment panel.
    const saved = withCard ? await insuranceApi.cards({ customer_id: res.data.id }).then((r) => r.data.find((c) => !c.unusable_reason), () => undefined) : undefined;
    return { id: res.data.id as string, name: res.data.name as string, cardId: saved?.id };
  }, {
    success: (r) => `${r.name} added to Customers.`,
    onSuccess: (r) => onPicked(r.id, r.name, r.cardId),
    // Back to the page the problem is on.
    onError: (e) => { const keys = Object.keys(fieldErrorsOf(e)); if (keys.length && !keys.some((k) => k.startsWith("insurance"))) setStep("details"); },
  });

  const detailProblems: Record<string, string> = {
    ...(who.name.trim() ? {} : { name: person ? "Enter the customer's name." : "Enter the business name." }),
    ...(office && !who.tin.trim() ? { tin: "Enter the customer's TIN. It appears on their receipts and invoices." } : {}),
    ...(who.birthday && who.birthday > today() ? { birthday: "The date of birth can't be in the future." } : {}),
  };
  const problems = step === "details" ? detailProblems : cardProblems(card);
  const shown: Record<string, string> = tried ? problems : {};
  const set = (patch: Partial<typeof who>) => setWho((w) => ({ ...w, ...patch }));
  const pickInsurer = (p: Insurer | null) => {
    if (p?.id !== insurer?.id) setCard({ ...EMPTY_CARD, providerId: p?.id ?? "", needsPlan: !!p?.plans });
    setInsurer(p);
  };
  const go = (to: "details" | "card") => { setTried(false); save.reset(); setStep(to); };

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (usesExisting && duplicate) { onPicked(duplicate.id, duplicate.name); return; }
    setTried(true);
    if (Object.keys(problems).length) return;
    if (step === "details" && insurer) { go("card"); return; }
    void save.submit(step === "card");
  };
  const saveWithoutCard = () => {
    setTried(true);
    if (Object.keys(detailProblems).length) { setStep("details"); return; }
    void save.submit(false);
  };
  const primary = save.busy ? "Saving…" : usesExisting ? `Use ${duplicate?.name}` : step === "card" ? "Save customer and card" : insurer ? `Next: record ${insurer.name} card` : office ? "Add customer" : "Save & select";

  return (
    <Drawer open side="center" size="page" onClose={() => { if (!save.busy) onClose(); }} dirty={!!(who.name.trim() !== initialName || who.phone || insurer)}
      title={step === "details" ? "New customer" : `${insurer?.name} card`}
      description={step === "details" ? office ? "The name and TIN are needed. The rest can wait." : "Only the name is needed. The rest can wait." : `For ${who.name.trim()}. Copy it from the card.`}>
      <div className="grid min-h-full gap-4 bg-background p-3 sm:p-4 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <form id={formId} onSubmit={submit} noValidate className="flex min-w-0 flex-col rounded-2xl border border-border bg-card">
          <div className="flex-1 space-y-5 p-4 sm:p-6">
            <FormErrorSummary errors={Object.values(shown)} error={save.error} />
            <FieldErrors errors={save.fieldErrors}>
              <fieldset disabled={save.busy} className="min-w-0 space-y-5">
                {step === "details" ? <>
                  {!office && <div role="group" aria-label="Customer type" className="grid max-w-xs grid-cols-2 gap-1 rounded-lg border border-border p-1 text-xs font-semibold">
                    {([["individual", "Individual"], ["business", "Business"]] as const).map(([k, l]) => <button key={k} type="button" aria-pressed={who.type === k} onClick={() => set({ type: k })} className={`rounded-md py-1.5 ${who.type === k ? "bg-accent text-white" : "text-muted hover:text-foreground"}`}>{l}</button>)}
                  </div>}
                  <div className="grid gap-4 sm:grid-cols-2">
                    <Field label={person ? "Full name" : "Business name"} required name="name" error={shown.name}><Input data-autofocus maxLength={255} value={who.name} onChange={(e) => set({ name: e.target.value })} /></Field>
                    <div>
                      <Field label="Phone number" name="phone"><Input type="tel" maxLength={50} value={who.phone} onChange={(e) => set({ phone: e.target.value })} /></Field>
                      {phoneIsNew && <p role="status" className="mt-1.5 flex items-center gap-1.5 text-xs text-emerald-700 dark:text-emerald-400"><CircleCheck size={14} aria-hidden />New number, not used by another customer</p>}
                    </div>
                    {person && <Field label="Date of birth (optional)" name="birthday" error={shown.birthday}><Input type="date" max={today()} value={who.birthday} onChange={(e) => set({ birthday: e.target.value })} /></Field>}
                    <Field label="District or address (optional)" name="address"><Input value={who.address} onChange={(e) => set({ address: e.target.value })} /></Field>
                    <Field label="Email (optional)" name="email"><Input type="email" maxLength={255} value={who.email} onChange={(e) => set({ email: e.target.value })} /></Field>
                    {office && <>
                      <Field label="Customer type" name="customer_type"><Select value={who.type} onChange={(e) => set({ type: e.target.value })}>{office.types.map((t) => <option key={t} value={t}>{t === "vip" ? "VIP" : t.charAt(0).toUpperCase() + t.slice(1)}</option>)}</Select></Field>
                      <Field label="Status" name="is_active"><Select value={who.active ? "active" : "inactive"} onChange={(e) => set({ active: e.target.value === "active" })}><option value="active">Active</option><option value="inactive">Inactive</option></Select></Field>
                    </>}
                    <Field label={office ? "TIN" : "TIN (optional)"} required={!!office} name="tin" error={shown.tin}><Input inputMode="numeric" maxLength={50} value={who.tin} onChange={(e) => set({ tin: e.target.value })} /></Field>
                    {office?.creditCurrency && <MoneyField id="credit_daily_limit" label="Daily credit limit (optional)" aria-label="Customer daily credit limit" currency={office.creditCurrency} value={who.creditLimit} onChange={(creditLimit) => set({ creditLimit })} hint="Empty uses the business default. Zero requires approval for any credit." />}
                  </div>
                  {duplicate ? <p role="status" className="rounded-lg bg-amber-500/10 px-3 py-2 text-sm font-medium text-amber-800 dark:text-amber-300">{duplicate.name} already has this {byPhone ? "phone number" : "email"}. {usesExisting ? "Use them instead of adding a second record." : "Check it isn't the same customer."}{office && <> <button type="button" className="font-semibold underline" onClick={() => office.onOpenExisting(duplicate)}>Open {duplicate.name}</button></>}</p> : null}
                  {!usesExisting && <section className="space-y-3 border-t border-border pt-5">
                        <div><h3 className="pesaa-card-title">Does the customer have insurance?</h3><p className="mt-0.5 text-sm text-muted">Pick the insurer, then record the card on the next step.</p></div>
                        {insurers.isError ? <p role="alert" className="text-sm text-red-600">{apiErrorMessage(insurers.error, "The insurers could not be loaded.")} <button type="button" className="font-semibold underline" onClick={() => void insurers.refetch()}>Try again</button></p>
                          : insurers.isLoading ? <p role="status" className="text-sm text-muted">Loading insurers…</p>
                          : <div role="group" aria-label="Insurer" className="grid grid-cols-3 gap-2 sm:grid-cols-4 xl:grid-cols-7">
                              {(insurers.data ?? []).map((p) => <InsurerTile key={p.id} id={p.id} name={p.name} selected={insurer?.id === p.id} onSelect={() => pickInsurer(p)} />)}
                              <InsurerTile id={null} name="None" selected={!insurer} onSelect={() => pickInsurer(null)} />
                            </div>}
                      </section>}
                </> : <div className="grid gap-4 sm:grid-cols-2"><CardFields prefix="insurance." lockInsurer card={card} problems={shown} onChange={(patch) => setCard((c) => ({ ...c, ...patch }))} /></div>}
              </fieldset>
            </FieldErrors>
          </div>
          <div className="sticky bottom-0 flex flex-wrap items-center justify-between gap-2 rounded-b-2xl border-t border-border bg-card p-3 sm:px-6 sm:py-4">
            {step === "card" ? <Button type="button" variant="outline" disabled={save.busy} onClick={() => go("details")}>Back</Button>
              : insurer && !usesExisting ? <Button type="button" variant="outline" disabled={save.busy} onClick={saveWithoutCard}>Save without card</Button>
              : <Button type="button" variant="outline" disabled={save.busy} onClick={onClose}>Cancel</Button>}
            <Button type="submit" disabled={save.busy} aria-busy={save.busy} className="min-w-40 sm:min-w-64">{primary}</Button>
          </div>
        </form>

        <aside aria-label={sale ? "Current sale" : "Summary"} className="flex min-w-0 flex-col gap-4 rounded-2xl border border-border bg-card p-4">
          {sale ? <>
          <div><h3 className="pesaa-card-title">Current sale</h3><p className="mt-0.5 text-xs text-muted">Your sale stays open here</p></div>
          {sale.lines.length === 0 ? <p className="text-sm text-muted">No products yet.</p> : <ul className="divide-y divide-border">
            {sale.lines.map((l) => <li key={l.id} className="flex items-start justify-between gap-3 py-2"><span className="min-w-0"><span className="block break-words text-sm font-medium text-foreground">{l.name}</span><span className="block text-xs text-muted">{l.note}</span></span><span className="shrink-0 text-sm font-semibold tabular-nums">{sale.money(l.total)}</span></li>)}
          </ul>}
          <div className="flex items-baseline justify-between gap-3 border-t border-border pt-3"><span className="text-sm font-semibold">Total</span><span className="text-lg font-extrabold tracking-tight tabular-nums sm:text-xl">{sale.money(sale.total)}</span></div>
          </> : <h3 className="pesaa-card-title">Summary</h3>}
          <dl className="space-y-2">
            {([["Customer", who.name.trim() ? `${who.name.trim()} (new)` : "Not named yet"], ["Insurance", insurer ? [insurer.name, card.member.trim()].filter(Boolean).join(" · ") : "None: pays all"]] as const).map(([k, v]) => <div key={k} className="rounded-xl border border-border bg-surface px-3 py-2"><dt className="text-xs text-muted">{k}</dt><dd className="break-words text-sm font-semibold text-foreground">{v}</dd></div>)}
          </dl>
          <Button type="button" variant="outline" className="mt-auto w-full" disabled={save.busy} onClick={onClose}>{sale ? "Back to sale" : "Back to customers"}</Button>
        </aside>
      </div>
    </Drawer>
  );
}
