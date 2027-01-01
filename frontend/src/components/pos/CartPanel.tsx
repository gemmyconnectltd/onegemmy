"use client";

import { useAuth } from "@/lib/auth";
import { VAT_LABELS, type TaxPreviewLine } from "@/lib/api/sales";
import { Pencil } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown, FileText, Minus, Pause, Plus, ShoppingCart, Trash2, UserRound } from "lucide-react";

import { Drawer } from "@/components/ui/Drawer";
import { QtyInput } from "./QtyInput";
import { IconBadge, getProductIcon, productAccent } from "./icons";
import { resolveUploadUrl } from "@/lib/api/client";
import type { CartItem } from "./types";
import type { BatchTake } from "@/lib/pos/cartBatches";
import { fmtDate } from "@/lib/date";
import { type ApiCustomer } from "@/lib/api";
import { useCreateCustomer, useUpdateCustomer, useCustomerDebtSnapshot } from "@/lib/api/hooks";
import { useCan } from "@/lib/can";
import { Input } from "@/components/ui/Form";
import { FormErrorSummary } from "@/components/ui/FormKit";
import { useCardSearch } from "@/lib/api/insurance";
import { matchesCustomer } from "@/lib/pos/customerSearch";
import { useDebouncedValue } from "@/lib/useDebouncedValue";
import { EditCustomerPage } from "@/components/insurance/EditCustomerPage";
import { NewCustomerPage } from "@/components/insurance/NewCustomerPage";
import { useInsuranceOn } from "@/lib/insurance";
import { SaleDate } from "./SaleDate";
import { useBackdating } from "@/lib/backdating";
import { usePosPartsOff } from "@/lib/useFeatureActions";

interface CartPanelProps {
  cart: CartItem[];
  customers: ApiCustomer[];
  customerId: string | null;
  customerName: string;
  notes: string;
  currencySymbol: string;
  fmt: (v: number) => string;
  onCustomerChange: (id: string, name: string) => void;
  /** The card of a customer just added here with insurance, to use for this sale. */
  onInsuranceCard?: (cardId: string) => void;
  /** Pharmacies: the batches each line takes, in the cart's order. */
  batches?: BatchTake[][];
  /** The whole sale, shown next to the new customer form. */
  saleTotal?: number;
  saleAt: string | null;
  onSaleAtChange: (value: string | null) => void;
  /** The people a sale can be credited to. With one person there is nothing to choose, so the picker is hidden. */
  team?: { id: string; name: string }[];
  salespersonId?: string;
  onSalespersonChange?: (id: string) => void;
  onNotesChange: (v: string) => void;
  onUpdateQty: (id: string, delta: number) => void;
  onUpdateDiscount: (id: string, discount: number) => void;
  onUpdatePrice?: (id: string, price: number) => void;
  /** Switch a line between loose units ("") and one of the product's packages. */
  onChangeUnit?: (id: string, packagingId: string) => void;
  priceEditingDisabled?: boolean;
  linePricing?: { ref: string; discount: string; net: string; rules: { name: string; amount: string; kind: string }[] }[];
  /** Each line's VAT treatment from the server's tax engine (shown only when it is not the standard rate). */
  lineVat?: TaxPreviewLine[];
  onRemoveItem: (id: string) => void;
  onClear: () => void;
  onHold: () => void;
  /** Save the cart as a quotation to share with the customer before they buy. */
  onQuote?: () => void;
  quoting?: boolean;
  /** Show a per-line "Received" input so cash can be recorded item-by-item. */
}

export function CartPanel({
  cart, customers, customerId, customerName, notes, currencySymbol, fmt,
  onCustomerChange, onInsuranceCard, batches, saleTotal = 0, saleAt, onSaleAtChange, team = [], salespersonId = "", onSalespersonChange, onNotesChange, onUpdateQty, onRemoveItem, onClear, onHold, onQuote, quoting = false,
  onUpdatePrice, onChangeUnit, priceEditingDisabled, linePricing, lineVat,
}: CartPanelProps) {
  const totalItems = cart.reduce((s, i) => s + i.qty, 0);

  // ── customer picker ────────────────────────────────────────────────────────
  const [custOpen, setCustOpen] = useState(false);
  const [custQ, setCustQ] = useState("");
  const custRef = useRef<HTMLDivElement>(null);
  // Recording a new customer without leaving the till
  const can = useCan();
  const { user } = useAuth();
  const backdating = useBackdating();
  const partsOff = usePosPartsOff();  // parts of the till switched off for this business
  const createCustomer = useCreateCustomer();
  const [adding, setAdding] = useState(false);
  const owes = Number(useCustomerDebtSnapshot(customerId, true).data?.summary.outstanding ?? 0);
  const [notesOpen, setNotesOpen] = useState(false);
  const [newCust, setNewCust] = useState({ type: "individual", name: "", phone: "", email: "", address: "", tin: "" });
  const [editingId, setEditingId] = useState<string | null>(null);
  const updateCustomer = useUpdateCustomer();
  const [custError, setCustError] = useState<unknown>(null);
  // A business that works with insurers adds and edits a customer in a full window, with their insurance; everyone else in the short form below.
  const insuranceOn = useInsuranceOn();
  const [editPage, setEditPage] = useState<ApiCustomer | null>(null);
  const [newPage, setNewPage] = useState<{ name: string } | null>(null);
  const [savingCust, setSavingCust] = useState(false);

  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (custRef.current && !custRef.current.contains(e.target as Node)) setCustOpen(false);
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, []);

  // With insurers, a patient is also found by their card number. Cards name customers the list may not have loaded (it holds 500).
  const cardQ = useDebouncedValue(custQ.trim());
  const cardHits = useCardSearch(cardQ, insuranceOn && custOpen).data?.filter(() => cardQ === custQ.trim() && cardQ.length >= 3) ?? [];
  const cardNote = (id: string) => { const card = cardHits.find((c) => c.customer_id === id && c.member_number.toLowerCase().includes(cardQ.toLowerCase())); return card ? `${card.provider_name} · ${card.member_number}` : null; };
  const byCard = cardHits.filter((c, i) => cardHits.findIndex((x) => x.customer_id === c.customer_id) === i && (customers.length >= 500 || customers.some((x) => x.id === c.customer_id)))
    .map((c) => customers.find((x) => x.id === c.customer_id) ?? { id: c.customer_id, name: c.customer_name ?? "Customer", phone: null, email: null });
  const filteredCustomers = [...byCard, ...customers.filter((c) => matchesCustomer(c, custQ) && !byCard.some((x) => x.id === c.id))].slice(0, 30);

  const pickCustomer = (id: string, name: string) => {
    onCustomerChange(id, name);
    setCustOpen(false);
    setCustQ("");
    setAdding(false);
    setEditingId(null);
  };

  // The same phone or email is the same person: offer them instead of creating a second record.
  const phoneKey = newCust.phone.replace(/\s+/g, ""), emailKey = newCust.email.trim().toLowerCase();
  const duplicate = adding && !editingId ? customers.find((c) => (phoneKey && (c.phone ?? "").replace(/\s+/g, "") === phoneKey) || (emailKey && (c.email ?? "").toLowerCase() === emailKey)) : undefined;
  const startAdding = (name = "") => {
    setCustOpen(false);
    if (insuranceOn) { setNewPage({ name }); return; }
    setEditingId(null); setNewCust({ type: "individual", name, phone: "", email: "", address: "", tin: "" }); setCustError(null); setAdding(true);
  };
  const startEditing = () => {
    const current = customers.find((c) => c.id === customerId);
    if (!current) return;
    if (insuranceOn) { setCustOpen(false); setEditPage(current); return; }
    setNewCust({ type: current.customer_type === "business" ? "business" : "individual", name: current.name, phone: current.phone ?? "", email: current.email ?? "", address: current.address ?? "", tin: current.tin ?? "" });
    setEditingId(current.id); setCustError(null); setAdding(true); setCustOpen(false);
  };
  const saveCustomer = async (e: React.FormEvent) => {
    e.preventDefault();
    if (savingCust) return;
    setCustError(null);
    setSavingCust(true);
    try {
      if (editingId) {
        await updateCustomer.mutateAsync({ id: editingId, data: { name: newCust.name.trim(), phone: newCust.phone.trim() || null, email: newCust.email.trim() || null, address: newCust.address.trim() || null, customer_type: newCust.type, ...(newCust.tin.trim() ? { tin: newCust.tin.trim() } : {}) } });
        pickCustomer(editingId, newCust.name.trim());
        return;
      }
      if (duplicate) { pickCustomer(duplicate.id, duplicate.name); return; }
      const res = await createCustomer.mutateAsync({ name: newCust.name.trim(), phone: newCust.phone.trim() || null, email: newCust.email.trim() || null, customer_type: newCust.type, address: newCust.address.trim() || null, tin: newCust.tin.trim() || null, source: "pos", is_active: true });
      pickCustomer(res.data.id, res.data.name);
    } catch (err) {
      setCustError(err);
    } finally {
      setSavingCust(false);
    }
  };

  return (
    <div className="flex flex-col h-full min-h-0">

      {/* Header: compact, one row */}
      <div className="flex shrink-0 items-center gap-2 border-b border-border px-3 py-1.5">
        <ShoppingCart size={15} className="shrink-0 text-accent xl:hidden 2xl:block" aria-hidden />
        <span className="whitespace-nowrap text-[14px] font-bold text-foreground">Current sale</span>
        {totalItems > 0 && <span className="rounded-full bg-accent px-2 py-0.5 text-[11px] font-bold tabular-nums text-white">{totalItems}</span>}
        <div className="ml-auto flex items-center gap-1">
          {!partsOff.has("pos.hold") && <button type="button" onClick={onHold} disabled={cart.length === 0} aria-keyshortcuts="F8" title="Park this sale and serve someone else (F8)" className="flex items-center gap-1 rounded-md px-2 py-1 text-[12px] font-semibold text-muted transition-colors hover:bg-surface hover:text-foreground disabled:opacity-40"><Pause size={12} aria-hidden /> Hold<kbd className="hidden rounded border border-border px-1 font-mono text-[10px] font-normal 2xl:inline">F8</kbd></button>}
          {onQuote && !partsOff.has("pos.quotes") && <button type="button" onClick={onQuote} disabled={cart.length === 0 || quoting} title="Save these products as a quotation to share with the customer" className="flex items-center gap-1 rounded-md px-2 py-1 text-[12px] font-semibold text-muted transition-colors hover:bg-surface hover:text-foreground disabled:opacity-40"><FileText size={12} aria-hidden /> {quoting ? "Saving…" : "Quote"}</button>}
          <button type="button" onClick={onClear} disabled={cart.length === 0} className="rounded-md px-2 py-1 text-[12px] font-semibold text-muted transition-colors hover:bg-red-500/10 hover:text-red-600 disabled:opacity-40">Clear</button>
        </div>
      </div>

      {/* Customer + Notes — always visible, compact */}
      <div className="shrink-0 space-y-2 border-b border-border px-3 py-2.5">
        <div ref={custRef} className="relative">
          <div className="flex items-stretch gap-2">
            <button id="pos-customer" type="button" aria-haspopup="listbox" aria-expanded={custOpen} aria-keyshortcuts="F4" onClick={() => { setAdding(false); setCustOpen((v) => !v); }}
              title={customerName || undefined} className="flex min-h-10 lg:min-h-11 min-w-0 flex-1 items-center gap-2.5 py-1 rounded-xl border border-border bg-surface px-3 text-left transition-colors hover:border-accent/60 focus-visible:outline-2 focus-visible:outline-accent">
              <span className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full ${customerName ? "bg-accent/15 text-accent" : "bg-card text-muted"}`}><UserRound size={14} aria-hidden /></span>
              <span className="min-w-0 flex-1">
                <span className="block text-[10px] font-semibold uppercase leading-none tracking-wider text-muted">Customer</span>
                <span className={`mt-0.5 line-clamp-2 break-words text-[13px] font-semibold leading-tight ${customerName ? "text-foreground" : "text-foreground/80"}`}>{customerName || "Walk-in customer"}{owes > 0 && <span className="ml-1.5 text-[11px] font-medium text-amber-700 dark:text-amber-300">Owes {currencySymbol} {fmt(owes)}</span>}</span>
              </span>
              {!customerId && <kbd className="hidden shrink-0 rounded border border-border px-1 font-mono text-[10px] text-muted xl:inline">F4</kbd>}
              <ChevronDown size={14} className="shrink-0 text-muted" aria-hidden />
            </button>
            {can("contacts", "create") && !partsOff.has("pos.new_customer") && <button type="button" onClick={() => startAdding()} className="flex h-11 shrink-0 items-center justify-center gap-1.5 rounded-xl bg-accent px-3.5 text-[13px] font-semibold text-white transition-colors hover:bg-accent/90 focus-visible:outline-2 focus-visible:outline-accent"><Plus size={15} aria-hidden />{customerId ? <span className="sr-only">New customer</span> : "New"}</button>}
            {customerId && can("contacts", "update") && <button type="button" onClick={startEditing} aria-label="Edit this customer" title="Edit this customer" className="flex h-10 lg:h-11 w-10 lg:w-11 shrink-0 items-center justify-center rounded-xl border border-border bg-surface text-muted transition-colors hover:text-accent focus-visible:outline-2 focus-visible:outline-accent"><Pencil size={15} aria-hidden /></button>}
          </div>
          {custOpen && !adding && (
            <div className="absolute z-50 top-full mt-1 left-0 right-0 bg-card border border-border rounded-xl shadow-xl overflow-hidden">
              {<>
              <input
                autoFocus
                value={custQ}
                onChange={(e) => setCustQ(e.target.value)}
                aria-label="Search customers"
                placeholder={insuranceOn ? "Name, phone or card number" : "Name or phone"}
                className="w-full text-[12px] px-3 py-2 border-b border-border outline-none bg-transparent placeholder:text-muted/60"
              />
              <div className="max-h-48 overflow-y-auto">
                <button
                  type="button"
                  onClick={() => pickCustomer("", "")}
                  className="w-full flex items-center gap-2 px-3 py-2 hover:bg-surface transition-colors text-left"
                >
                  <UserRound size={12} className="text-muted flex-shrink-0" />
                  <span className="text-[12px] font-medium text-foreground">Walk-in</span>
                  {!customerId && <Check size={12} className="ml-auto text-accent flex-shrink-0" />}
                </button>
                {filteredCustomers.length === 0 && (
                  <p className="px-3 py-3 text-[11px] text-muted text-center">No customers found</p>
                )}
                {can("contacts", "create") && !partsOff.has("pos.new_customer") && (
                  <button type="button" onClick={() => startAdding(custQ.trim())} className="flex w-full items-center gap-2 border-b border-border px-3 py-2 text-left text-[12px] font-semibold text-accent hover:bg-surface">
                    <Plus size={12} className="flex-shrink-0" />{custQ.trim() ? `Add "${custQ.trim()}" as a new customer` : "New customer"}
                  </button>
                )}
                {filteredCustomers.map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    onClick={() => pickCustomer(c.id, c.name)}
                    className="w-full flex items-center gap-2 px-3 py-2 hover:bg-surface transition-colors text-left"
                  >
                    <UserRound size={12} className="text-muted flex-shrink-0" />
                    <span className="min-w-0">
                      <span className="block text-[12px] font-medium text-foreground truncate">{c.name}</span>
                      {(cardNote(c.id) || c.phone || c.email) && (
                        <span className="block text-xs text-muted truncate">{cardNote(c.id) ?? c.phone ?? c.email}</span>
                      )}
                    </span>
                    {customerId === c.id && <Check size={12} className="ml-auto text-accent flex-shrink-0" />}
                  </button>
                ))}
              </div>
              </>}
            </div>
          )}
        </div>
        {onSalespersonChange && (
          <label className="flex h-9 items-center gap-2 rounded-xl border border-border bg-surface pl-3 pr-1.5 text-[12.5px] font-semibold">
            <span className="shrink-0 text-muted">Salesperson</span>
            <select aria-label="Salesperson" value={salespersonId} onChange={(e) => onSalespersonChange(e.target.value)} className="min-w-0 flex-1 truncate bg-transparent py-1 text-foreground focus-visible:outline-2 focus-visible:outline-accent">
              {/* The person ringing it up, by their own name (the default), then everyone else in the business */}
              <option value="">{user?.name || "Choose a salesperson"}</option>
              {team.filter((m) => m.id !== user?.id).map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
            </select>
          </label>
        )}
        <div className="flex items-stretch gap-2">
          {backdating.allowed && !partsOff.has("pos.backdate") && <div className="min-w-0 flex-1"><SaleDate value={saleAt} onChange={onSaleAtChange} /></div>}
          {!partsOff.has("pos.notes") && <button type="button" aria-expanded={notesOpen || !!notes} onClick={() => setNotesOpen((v) => !v)} className={`flex h-9 shrink-0 items-center gap-1.5 rounded-xl border px-3 text-[12.5px] font-semibold transition-colors ${notes ? "border-accent/40 bg-accent/10 text-accent" : "border-border bg-surface text-muted hover:border-accent/50 hover:text-foreground"} ${can("orders", "approve") ? "" : "flex-1 justify-start"}`}><FileText size={13} aria-hidden />{notes ? "Note added" : "Add note"}</button>}
        </div>
        {(notesOpen || !!notes) && !partsOff.has("pos.notes") && (
          <input value={notes} onChange={(e) => onNotesChange(e.target.value)} placeholder="Note for this sale" aria-label="Sale notes" autoFocus={notesOpen && !notes}
            className="w-full rounded-lg border border-border bg-surface px-3 py-1.5 text-[12px] font-medium text-foreground outline-none placeholder:font-normal placeholder:text-muted focus:border-accent" />
        )}
      </div>

      {/* Items — scrollable */}
      <div className="min-h-[9rem] flex-1 overflow-y-auto overscroll-contain">
        {cart.length === 0 ? (
          <div className="flex h-full min-h-[9rem] flex-col items-center justify-center gap-3 px-4 text-muted">
            <div className="w-14 h-14 rounded-2xl bg-surface flex items-center justify-center">
              <ShoppingCart size={24} strokeWidth={1.5} className="text-muted/60" />
            </div>
            <div className="text-center">
              <p className="text-[13px] font-semibold text-foreground/70">Your cart is empty</p>
              <p className="mt-0.5 max-w-[16rem] text-[11px] text-muted">Choose products from the catalogue, or scan a barcode, and they will appear here.</p>
            </div>
          </div>
        ) : (
          <div className="divide-y divide-border">
            {cart.map((item, index) => {
              const accent = productAccent(item.id);
              const priced = linePricing?.find(line => line.ref === String(index));
              const appliedDiscount = priced ? Number(priced.discount) : item.discount;
              const lineTotal = priced ? Number(priced.net) : item.price * item.qty - item.discount;
              const vatLine = lineVat?.find(line => line.ref === String(index));
              const vatNote = vatLine && vatLine.treatment !== "standard" && vatLine.treatment !== "not_registered" ? VAT_LABELS[vatLine.treatment] : null;
              const variant = item.variant_attributes && Object.keys(item.variant_attributes).length > 0 ? Object.entries(item.variant_attributes).map(([k, v]) => `${k}: ${v}`).join(" · ") : "";
              return (
                <div key={item.id} className="flex items-center gap-2.5 px-3 py-2 transition-colors hover:bg-surface/50">
                  {item.image_url ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img src={resolveUploadUrl(item.image_url) ?? undefined} alt={item.name} className="h-9 w-9 flex-shrink-0 rounded-lg object-cover ring-1 ring-border" />
                  ) : (
                    <IconBadge Icon={getProductIcon({ emoji: item.emoji })} size={16} color={accent} className="h-9 w-9 flex-shrink-0" rounded="rounded-lg" />
                  )}
                  <div className="min-w-0 flex-1">
                    {/* Line 1: what it is and what it comes to */}
                    <div className="flex items-baseline justify-between gap-2">
                      <p className="min-w-0 line-clamp-2 break-words text-[12.5px] font-semibold leading-tight text-foreground" title={item.name}>{item.name}{vatNote && <span className="ml-1.5 inline-flex rounded-md bg-surface px-1.5 py-px align-middle text-[10px] font-semibold text-muted ring-1 ring-border" title={`VAT: ${vatNote}`}>{vatNote}</span>}{item.price_source === "branch" && item.manual_price == null && <span className="ml-1.5 inline-flex rounded-md bg-accent/10 px-1.5 py-px align-middle text-[10px] font-semibold text-accent ring-1 ring-accent/30" title="This branch's own price">Branch price</span>}</p>
                      <span className="shrink-0 font-mono text-[12.5px] font-bold tabular-nums text-foreground">{currencySymbol} {fmt(lineTotal)}</span>
                    </div>
                    {(item.details || variant || (item.sku && !/^PRD-[0-9A-F]{32}$/i.test(item.sku))) && (
                      <p className="truncate text-[10.5px] text-muted" title={[item.details, variant, item.sku].filter(Boolean).join(" · ")}>
                        {[item.details, variant].filter(Boolean).join(" · ")}{item.sku && !/^PRD-[0-9A-F]{32}$/i.test(item.sku) ? <span className="font-mono">{item.details || variant ? " · " : ""}{item.sku}</span> : null}
                      </p>
                    )}
                    {appliedDiscount > 0 && <div className="flex flex-wrap items-center gap-2 text-xs"><s className="text-muted">{currencySymbol} {fmt(item.price * item.qty)}</s><span className="text-accent">{priced?.rules.map(rule => rule.name).join(" · ") || "Manual discount"}</span></div>}
                    {/* Sold by the unit or by one of the product's packages */}
                    {onChangeUnit && item.unitOptions && (
                      <div className="mt-1 flex items-center gap-1.5 text-[11px]">
                        <label htmlFor={`unit-${item.id}`} className="shrink-0 text-muted">Sell by</label>
                        <select id={`unit-${item.id}`} value={item.packaging_id ?? ""} onChange={(e) => onChangeUnit(item.id, e.target.value)}
                          className="h-6 min-w-0 max-w-[11rem] truncate rounded-md border border-border bg-card px-1.5 text-[11px] font-semibold text-foreground outline-none focus:border-accent focus-visible:outline-2 focus-visible:outline-accent">
                          {item.unitOptions.map(option => <option key={option.id} value={option.id}>{option.label}</option>)}
                        </select>
                        {item.units_per_package ? <span className="truncate text-muted">= {Number((item.qty * item.units_per_package).toFixed(3))} units</span> : null}
                      </div>
                    )}
                    {/* Line 2: unit price, the stepper and remove */}
                    <div className="mt-1 flex items-center justify-between gap-2">
                      {onUpdatePrice && !partsOff.has("pos.price_change") ? <UnitPriceEditor key={`${item.id}:${item.price}:${item.cost ?? 0}`} item={item} currencySymbol={currencySymbol} fmt={fmt} disabled={priceEditingDisabled} onCommit={price => onUpdatePrice(item.id, price)} /> : <p className="min-w-0 truncate font-mono text-[10.5px] text-muted">{currencySymbol} {fmt(item.price)}</p>}
                      <div className="flex shrink-0 items-center gap-1">
                        <div className="inline-flex h-7 items-center overflow-hidden rounded-lg border border-border bg-card">
                          <button aria-label={`Decrease quantity of ${item.name}`} onClick={() => onUpdateQty(item.id, -1)} className="flex h-7 w-7 items-center justify-center text-foreground/70 transition-colors hover:bg-surface hover:text-foreground focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent"><Minus size={12} /></button>
                          <QtyInput value={item.qty} onCommit={(n) => onUpdateQty(item.id, n - item.qty)} className="h-7 w-9 border-x border-border text-[13px] font-semibold" />
                          <button aria-label={`Increase quantity of ${item.name}`} onClick={() => onUpdateQty(item.id, 1)} className="flex h-7 w-7 items-center justify-center text-foreground/70 transition-colors hover:bg-surface hover:text-foreground focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent"><Plus size={12} /></button>
                        </div>
                        <button aria-label={`Remove ${item.name}`} onClick={() => onRemoveItem(item.id)} className="flex h-7 w-7 items-center justify-center rounded-lg text-muted transition-colors hover:bg-red-500/10 hover:text-red-600 focus-visible:outline-2 focus-visible:outline-accent"><Trash2 size={13} /></button>
                      </div>
                    </div>
                    {!!batches?.[index]?.length && <p className="mt-1 text-xs text-muted">{batches[index].map((b, i) => <span key={b.number + i} className="block break-words">
                      Take {batches[index].length > 1 && `${b.take.toLocaleString()} `}from <span className="font-mono font-semibold text-foreground">{b.number}</span>{b.expires && <> · <span className={b.daysLeft !== null && b.daysLeft <= 30 ? "font-semibold text-(--error)" : b.daysLeft !== null && b.daysLeft <= 90 ? "font-semibold text-(--warning)" : ""}>expires {fmtDate(b.expires)}</span></>}</span>)}</p>}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>


      {editPage && <EditCustomerPage customer={editPage} onClose={() => setEditPage(null)} onSaved={(id, name) => { setEditPage(null); pickCustomer(id, name); }} />}
      {newPage && <NewCustomerPage initialName={newPage.name} customers={customers} sale={{ total: saleTotal, money: (v) => `${currencySymbol} ${fmt(v)}`,
        lines: cart.map((item, index) => { const priced = linePricing?.find((line) => line.ref === String(index)); return { id: item.id, name: item.name, note: `${item.qty} × ${currencySymbol} ${fmt(item.price)}`, total: priced ? Number(priced.net) : item.price * item.qty - item.discount }; }) }}
        onClose={() => setNewPage(null)} onPicked={(id, name, cardId) => { setNewPage(null); pickCustomer(id, name); if (cardId) onInsuranceCard?.(cardId); }} />}
      <Drawer open={adding} onClose={() => { if (!savingCust) { setAdding(false); setEditingId(null); } }} side="center" size="md" title={editingId ? "Edit customer" : "New customer"} description={editingId ? "Changes are saved to Customers. Your cart stays as it is." : "Saved to Customers and selected for this sale. Your cart stays as it is."}>
        <form onSubmit={saveCustomer} className="space-y-3 p-5">
                  <div role="group" aria-label="Customer type" className="grid grid-cols-2 gap-1 rounded-lg border border-border p-1 text-[12px] font-semibold">
                    {([["individual", "Individual"], ["business", "Business"]] as const).map(([k, l]) => <button key={k} type="button" aria-pressed={newCust.type === k} onClick={() => setNewCust({ ...newCust, type: k })} className={`rounded-md py-1.5 ${newCust.type === k ? "bg-accent text-white" : "text-muted hover:text-foreground"}`}>{l}</button>)}
                  </div>
                  <Input autoFocus required value={newCust.name} onChange={(e) => setNewCust({ ...newCust, name: e.target.value })} placeholder={newCust.type === "business" ? "Business name" : "Name"} aria-label="Customer name" />
                  <Input type="tel" value={newCust.phone} onChange={(e) => setNewCust({ ...newCust, phone: e.target.value })} placeholder="Phone" aria-label="Customer phone" />
                  <Input value={newCust.address} onChange={(e) => setNewCust({ ...newCust, address: e.target.value })} placeholder="Address (optional)" aria-label="Customer address" />
                  <Input type="email" value={newCust.email} onChange={(e) => setNewCust({ ...newCust, email: e.target.value })} placeholder="Email (optional)" aria-label="Customer email" />
                  <Input value={newCust.tin} onChange={(e) => setNewCust({ ...newCust, tin: e.target.value })} placeholder={newCust.type === "business" ? "Business TIN (optional)" : "TIN (optional)"} aria-label="TIN" inputMode="numeric" />
                  {duplicate && <p role="status" className="rounded-lg bg-amber-500/10 px-2.5 py-2 text-[11.5px] font-medium text-amber-800 dark:text-amber-300">{duplicate.name} already has this {phoneKey && (duplicate.phone ?? "").replace(/\s+/g, "") === phoneKey ? "phone number" : "email"}. Saving will select them instead of creating a duplicate.</p>}
                  <FormErrorSummary error={custError} />
                  <div className="flex gap-2">
                    <button type="button" onClick={() => { setAdding(false); setEditingId(null); }} className="flex-1 rounded-lg border border-border px-3 py-2.5 text-[13px] font-semibold text-foreground hover:bg-surface">Cancel</button>
                    <button type="submit" disabled={!newCust.name.trim() || savingCust} className="flex-1 rounded-lg bg-accent px-3 py-2.5 text-[13px] font-semibold text-white hover:bg-accent/90 disabled:opacity-50">{savingCust ? "Saving…" : editingId ? "Save changes" : duplicate ? "Use existing" : "Save & select"}</button>
                  </div>
                </form>
      </Drawer>
    </div>
  );
}


function UnitPriceEditor({ item, currencySymbol, fmt, disabled, onCommit }: {
  item: CartItem; currencySymbol: string; fmt: (value: number) => string;
  disabled?: boolean; onCommit: (price: number) => void;
}) {
  const [error, setError] = useState("");
  const minimum = item.cost ?? 0;
  return <div className="min-w-0 space-y-1">
    <label className="block text-xs text-muted">
      Unit price ({currencySymbol})
      <Input type="number" inputMode="decimal" step="0.01" min={minimum} defaultValue={item.price}
        aria-label={`Unit selling price for ${item.name}`} disabled={disabled} className="w-28"
        onFocus={event => event.currentTarget.select()}
        onKeyDown={event => {
          if (event.key === "Escape") { event.currentTarget.value = String(item.price); setError(""); event.currentTarget.blur(); }
          if (event.key === "Enter") { event.preventDefault(); event.currentTarget.blur(); }
        }}
        onBlur={event => {
          const price = event.currentTarget.valueAsNumber;
          if (!Number.isFinite(price) || price < minimum || !event.currentTarget.validity.valid) {
            event.currentTarget.value = String(item.price);
            setError(`Enter a valid price of at least ${currencySymbol} ${fmt(minimum)}.`);
            return;
          }
          setError("");
          if (price !== item.price) onCommit(price);
        }} />
    </label>
    {item.variant_attributes && <p className="text-xs text-muted">{Object.entries(item.variant_attributes).map(([key, value]) => `${key}: ${value}`).join(" · ")}</p>}
    {error && <p role="alert" className="text-xs text-muted">{error}</p>}
  </div>;
}
