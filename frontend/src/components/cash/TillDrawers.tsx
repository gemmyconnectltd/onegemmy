"use client";

import { useAuth } from "@/lib/auth";
import { useState, type ReactNode } from "react";
import { ArrowDownToLine, ArrowUpFromLine, Check, HelpCircle, Lock, X } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, Input, Select, Textarea } from "@/components/ui/Form";
import { FormActions, FormErrorSummary, FormRow, FormSection, MoneyField } from "@/components/ui/FormKit";
import { LoadError, Skeleton } from "@/components/ui/LoadState";
import { useAppConfig } from "@/lib/appConfig";
import { apiErrorMessage } from "@/lib/api/errors";
import { newClientKey, tillApi, useCashMutation, useCashOptions, useTill, useTillOptions, type CashMove, type TillDetail, type TillFigures } from "@/lib/api/cashControl";
import { cn } from "@/lib/utils";
import { DepositDrawer } from "./DepositDrawer";
import { Badge, DepositBadge, PersonPicker, dateTime, useCashMoney } from "./shared";

// ── Shared pieces ────────────────────────────────────────────────────────────

const REVIEW: Record<string, [string, "warning" | "success" | "error" | "neutral"]> = {
  none: ["No difference", "success"], pending_review: ["Difference: pending review", "warning"], approved: ["Difference approved", "success"],
  rejected: ["Difference rejected", "error"], clarification: ["Clarification required", "warning"],
};
export function TillBadge({ status, review, variance }: { status: "open" | "closed"; review: string; variance?: string | null }) {
  if (status === "open") return <Badge tone="success">Open</Badge>;
  const [label, tone] = REVIEW[review] ?? [review, "neutral"];
  return <span className="inline-flex flex-wrap gap-1.5"><Badge tone="neutral">Closed</Badge>{(Number(variance ?? 0) !== 0 || review !== "none") && <Badge tone={tone}>{label}</Badge>}</span>;
}
export function AckBadge({ status }: { status: CashMove["ack_status"] }) {
  return status === "pending" ? <Badge tone="warning">Waiting for acknowledgement</Badge> : status === "disputed" ? <Badge tone="error">Disputed</Badge> : <Badge tone="success">Acknowledged</Badge>;
}

/** How the expected cash is worked out, line by line, from records that already exist. */
export function ExpectedBreakdown({ f, counted }: { f: Partial<TillFigures>; counted?: number | null }) {
  const money = useCashMoney();
  const rows: [string, string | undefined, "+" | "-" | "", string?][] = [
    ["Opening cash", f.opening_float, ""],
    ["Cash sales", f.cash_sales, "+", f.cash_sales_count ? `${f.cash_sales_count} sales` : undefined],
    ["Cash given to the till", f.cash_in, "+"],
    ["Cash refunds", f.cash_refunds, "-", f.cash_refunds_count ? `${f.cash_refunds_count} returns` : undefined],
    ["Expenses paid in cash", f.cash_expenses, "-", f.cash_expenses_count ? `${f.cash_expenses_count} expenses` : undefined],
    ["Taken to the bank", f.deposits, "-"],
    ["Cash taken out (drops)", f.drops, "-"],
  ];
  const expected = Number(f.expected ?? 0);
  const variance = counted == null ? null : counted - expected;
  return (
    <dl className="overflow-hidden rounded-xl border border-border text-sm">
      {rows.filter(([, v], i) => i === 0 || Number(v ?? 0) !== 0).map(([label, value, sign, note]) => (
        <div key={label} className="flex items-center justify-between gap-3 border-b border-border px-3 py-2">
          <dt className="text-muted">{label}{note && <span className="ml-1 text-xs">· {note}</span>}</dt>
          <dd className="tabular-nums">{sign === "-" ? "−" : sign}{money(value)}</dd>
        </div>))}
      <div className="flex items-center justify-between gap-3 bg-surface px-3 py-2.5 font-semibold"><dt>Expected in the till</dt><dd className="tabular-nums">{money(expected)}</dd></div>
      {Number(f.cash_in_pending ?? 0) > 0 && <p className="border-t border-border px-3 py-2 text-xs text-muted">{money(f.cash_in_pending)} given to the till is not counted until the cashier acknowledges it.</p>}
      {variance !== null && (
        <div className={cn("flex items-center justify-between gap-3 border-t border-border px-3 py-2.5 font-semibold", Math.abs(variance) < 0.005 ? "text-(--success)" : "text-(--error)")}>
          <dt>{Math.abs(variance) < 0.005 ? "Count matches" : variance > 0 ? "Over by" : "Short by"}</dt><dd className="tabular-nums">{Math.abs(variance) < 0.005 ? money(counted) : money(Math.abs(variance))}</dd>
        </div>)}
    </dl>
  );
}

function Recipient({ person, location, onPerson, onLocation, people, exclude }: {
  person: string; location: string; onPerson: (v: string) => void; onLocation: (v: string) => void;
  people: { id: string; name: string; email: string }[]; exclude?: string | null;
}) {
  const [toPlace, setToPlace] = useState(!!location);
  return (
    <>
      <FormRow>
        <div role="radiogroup" aria-label="Receiver" className="inline-flex rounded-lg border border-border bg-surface p-0.5">
          {[["person", "A person"], ["place", "A place (safe)"]].map(([k, label]) => (
            <button key={k} type="button" role="radio" aria-checked={(k === "place") === toPlace} onClick={() => { setToPlace(k === "place"); if (k === "place") onPerson(""); else onLocation(""); }}
              className={cn("rounded-md px-3 py-1.5 text-xs font-semibold", (k === "place") === toPlace ? "bg-card text-foreground shadow-sm" : "text-muted")}>{label}</button>))}
        </div>
      </FormRow>
      <FormRow>{toPlace
        ? <Field label="Where the cash goes" required hint="A manager confirms it arrived"><Input value={location} maxLength={80} placeholder="Safe" onChange={(e) => onLocation(e.target.value)} /></Field>
        : <PersonPicker label="Who receives the cash" required value={person} onChange={onPerson} placeholder="Search people"
            people={people.filter((p) => p.id !== exclude).map((p) => ({ id: p.id, name: p.name, hint: p.email }))} />}</FormRow>
    </>
  );
}

// ── Open a till ──────────────────────────────────────────────────────────────

export function OpenTillDrawer({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone?: (t: TillDetail) => void }) {
  return open ? <OpenTillForm onClose={onClose} onDone={onDone} /> : null;
}

function OpenTillForm({ onClose, onDone }: { onClose: () => void; onDone?: (t: TillDetail) => void }) {
  const myName = useAuth().user?.name || "You";  // the person signed in, by their own name
  const { currency } = useAppConfig();
  const options = useTillOptions();
  const cash = useCashOptions();
  const [key] = useState(newClientKey);
  const [label, setLabel] = useState("");
  const [cashier, setCashier] = useState("");
  const [branch, setBranch] = useState("");
  const [float, setFloat] = useState("");
  const [error, setError] = useState("");
  const save = useCashMutation(tillApi.open);
  const branches = cash.data?.branches ?? [];
  const problem = !label.trim() ? "Name the till (for example \"Till 1\" or the POS terminal)" : null;
  const submit = async () => {
    if (problem || save.isPending) return;
    setError("");
    try {
      const res = await save.mutateAsync({ client_key: key, till_label: label.trim(), cashier_id: cashier || null, branch_id: branch || null, opening_float: float || "0" });
      onDone?.(res.data);
      onClose();
    } catch (e) { setError(apiErrorMessage(e)); }
  };
  return (
    <Drawer open onClose={onClose} size="lg" title="Open a till" description="Start a cashier's shift with the cash in the drawer"
      footer={<form onSubmit={(e) => { e.preventDefault(); void submit(); }} className="space-y-2">{problem && <p className="text-xs text-muted">{problem}</p>}
        <FormActions onCancel={onClose} submitLabel="Open till" busyLabel="Opening…" busy={save.isPending} disabled={!!problem} /></form>}>
      <div className="space-y-4 p-4 sm:p-5">
        <FormErrorSummary errors={error} />
        <FormSection variant="plain" title="Till" columns={1}>
          <Field label="Till or POS terminal" required>
            <Input list="till-labels" value={label} maxLength={80} placeholder="Till 1" onChange={(e) => setLabel(e.target.value)} autoFocus />
          </Field>
          <datalist id="till-labels">{options.data?.till_labels.map((l) => <option key={l} value={l} />)}</datalist>
          {branches.length > 1 && <Field label="Branch" hint="Your own branch when left empty"><Select value={branch} onChange={(e) => setBranch(e.target.value)}>
            <option value="">My branch</option>{branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</Select></Field>}
          {options.data?.can_open_for_others && <PersonPicker label="Cashier" value={cashier} onChange={setCashier} allLabel={myName} placeholder="Search people"
            people={(options.data?.people ?? []).filter((p) => p.id !== options.data?.me).map((p) => ({ id: p.id, name: p.name, hint: p.email }))} />}
          <MoneyField label="Opening cash" currency={currency} value={float} onChange={setFloat} hint="The cash counted in the drawer before the first sale" />
        </FormSection>
      </div>
    </Drawer>
  );
}

// ── Move cash during the shift ───────────────────────────────────────────────

export function MoveCashDrawer({ till, kind, onClose }: { till: TillDetail | null; kind: "float_in" | "drop"; onClose: () => void }) {
  return till ? <MoveCashForm till={till} kind={kind} onClose={onClose} /> : null;
}

function MoveCashForm({ till, kind, onClose }: { till: TillDetail; kind: "float_in" | "drop"; onClose: () => void }) {
  const myName = useAuth().user?.name || "You";  // the person signed in, by their own name
  const { currency } = useAppConfig();
  const money = useCashMoney();
  const options = useTillOptions();
  const [key] = useState(newClientKey);
  const [amount, setAmount] = useState("");
  const [person, setPerson] = useState("");
  const [location, setLocation] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const save = useCashMutation((body: Parameters<typeof tillApi.move>[1]) => tillApi.move(till.id, body));
  const held = Number(till.live.expected);
  const value = Number(amount || 0);
  const problem = !(value > 0) ? "Enter the amount" : kind === "drop" && value > held + 0.004 ? `The till should hold ${money(held)}` : kind === "drop" && !person && !location.trim() ? "Say who receives the cash or where it goes"
    : kind === "float_in" && !person && options.data?.me === till.cashier_id ? "Say who gave the cash" : reason.trim().length < 3 ? "Give a reason" : null;
  const submit = async () => {
    if (problem || save.isPending) return;
    setError("");
    try {
      await save.mutateAsync({ client_key: key, kind, amount, reason: reason.trim(), ...(kind === "drop" ? { to_user_id: person || null, to_location: location.trim() || null } : { from_user_id: person || null }) });
      onClose();
    } catch (e) { setError(apiErrorMessage(e)); }
  };
  return (
    <Drawer open onClose={onClose} size="lg" title={kind === "drop" ? "Take cash out of the till" : "Give cash to the till"} description={`${till.till} · ${till.cashier ?? ""} · ${till.reference}`}
      footer={<form onSubmit={(e) => { e.preventDefault(); void submit(); }} className="space-y-2">{problem && <p className="text-xs text-muted">{problem}</p>}
        <FormActions onCancel={onClose} submitLabel={kind === "drop" ? "Record cash out" : "Record cash in"} busy={save.isPending} disabled={!!problem} /></form>}>
      <div className="space-y-4 p-4 sm:p-5">
        <FormErrorSummary errors={error} />
        <p className="rounded-lg bg-surface px-3 py-2 text-xs text-muted">The till should hold <span className="font-semibold text-foreground">{money(held)}</span> now. This moves cash between people; the books don&apos;t change.</p>
        <FormSection variant="plain" title={kind === "drop" ? "Cash out" : "Cash in"}>
          <MoneyField label="Amount" required currency={currency} value={amount} onChange={setAmount} />
          {kind === "drop"
            ? <Recipient person={person} location={location} onPerson={setPerson} onLocation={setLocation} people={options.data?.people ?? []} exclude={till.cashier_id} />
            : <PersonPicker label="Who gives the cash" value={person} onChange={setPerson} allLabel={options.data?.me === till.cashier_id ? undefined : myName} placeholder="Search people"
                people={(options.data?.people ?? []).filter((p) => p.id !== till.cashier_id).map((p) => ({ id: p.id, name: p.name, hint: p.email }))} />}
          <FormRow><Field label="Reason" required><Textarea rows={2} value={reason} maxLength={1000} placeholder={kind === "drop" ? "Too much cash in the drawer" : "Change for the day"} onChange={(e) => setReason(e.target.value)} /></Field></FormRow>
        </FormSection>
        <p className="text-xs text-muted">{kind === "drop" ? "The receiver confirms what they got; a different amount stays visible in reconciliation." : "The cashier confirms the cash arrived; only then is it counted in the till."}</p>
      </div>
    </Drawer>
  );
}

// ── Close a till ─────────────────────────────────────────────────────────────

export function CloseTillDrawer({ till, onClose }: { till: TillDetail | null; onClose: () => void }) {
  return till ? <CloseTillForm till={till} onClose={onClose} /> : null;
}

function CloseTillForm({ till, onClose }: { till: TillDetail; onClose: () => void }) {
  const { currency } = useAppConfig();
  const money = useCashMoney();
  const options = useTillOptions();
  const [counted, setCounted] = useState("");
  const [reason, setReason] = useState("");
  const [handOver, setHandOver] = useState(true);
  const [handAmount, setHandAmount] = useState<string | null>(null);
  const [person, setPerson] = useState("");
  const [location, setLocation] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const save = useCashMutation((body: Parameters<typeof tillApi.close>[1]) => tillApi.close(till.id, body));
  const count = counted === "" ? null : Number(counted);
  const variance = count === null ? null : count - Number(till.live.expected);
  const differs = variance !== null && Math.abs(variance) > 0.004;
  const amount = handAmount ?? counted;
  const problem = count === null ? "Count the cash and enter the total" : differs && reason.trim().length < 10 ? "Explain the difference (at least 10 characters)"
    : handOver && !(Number(amount || 0) > 0) ? "Enter the amount handed over" : handOver && Number(amount) > (count ?? 0) + 0.004 ? "You can't hand over more than you counted"
    : handOver && !person && !location.trim() ? "Say who receives the cash or where it goes" : null;
  const submit = async () => {
    if (problem || save.isPending) return;
    setError("");
    try {
      await save.mutateAsync({ counted, variance_reason: reason.trim() || null,
        handover: handOver ? { amount: amount || "0", to_user_id: person || null, to_location: location.trim() || null, note: note.trim() || null } : null });
      onClose();
    } catch (e) { setError(apiErrorMessage(e)); }
  };
  return (
    <Drawer open onClose={onClose} side="center" size="wide" title={`Close ${till.till}`} description={`${till.cashier ?? ""} · opened ${dateTime(till.opened_at)} · ${till.reference}`}
      footer={<form onSubmit={(e) => { e.preventDefault(); void submit(); }} className="space-y-2">{problem && <p className="text-xs text-muted">{problem}</p>}
        <FormActions onCancel={onClose} submitLabel="Close till" busyLabel="Closing…" busy={save.isPending} disabled={!!problem} /></form>}>
      <div className="grid gap-5 p-4 sm:p-5 lg:grid-cols-2">
        <div className="space-y-3"><h3 className="text-sm font-semibold">What the till should hold</h3><ExpectedBreakdown f={till.live} counted={count} /></div>
        <div className="space-y-4">
          <FormErrorSummary errors={error} />
          <FormSection variant="plain" title="Count" columns={1}>
            <MoneyField label="Cash counted" required currency={currency} value={counted} onChange={setCounted} hint="Every note and coin in the drawer" />
            {differs && <Field label="Why the count differs" required hint="Recorded with the closing. The difference is never adjusted away; a manager reviews it if the policy says so.">
              <Textarea rows={3} value={reason} maxLength={2000} onChange={(e) => setReason(e.target.value)} /></Field>}
          </FormSection>
          <FormSection variant="plain" title="Hand over the cash">
            <FormRow><label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={handOver} onChange={(e) => setHandOver(e.target.checked)} />Hand the counted cash to someone now</label></FormRow>
            {handOver && <>
              <MoneyField label="Amount handed over" required currency={currency} value={amount} onChange={(v) => setHandAmount(v)} hint={count != null ? `Counted ${money(count)}` : undefined} />
              <Recipient person={person} location={location} onPerson={setPerson} onLocation={setLocation} people={options.data?.people ?? []} exclude={till.cashier_id} />
              <FormRow><Field label="Note"><Input value={note} maxLength={1000} onChange={(e) => setNote(e.target.value)} /></Field></FormRow>
            </>}
          </FormSection>
        </div>
      </div>
    </Drawer>
  );
}

// ── Acknowledge cash received ────────────────────────────────────────────────

export function AcknowledgeDrawer({ move, onClose }: { move: CashMove | null; onClose: () => void }) {
  return move ? <AcknowledgeForm move={move} onClose={onClose} /> : null;
}

function AcknowledgeForm({ move, onClose }: { move: CashMove; onClose: () => void }) {
  const { currency } = useAppConfig();
  const money = useCashMoney();
  const [amount, setAmount] = useState(String(Number(move.amount).toFixed(2)));
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const save = useCashMutation(({ a, n }: { a: string; n?: string }) => tillApi.acknowledge(move.id, a, n));
  const differs = Math.abs(Number(amount || 0) - Number(move.amount)) > 0.004;
  const problem = amount === "" ? "Enter the amount you received" : differs && note.trim().length < 5 ? "Explain the difference" : null;
  const submit = async () => {
    if (problem || save.isPending) return;
    setError("");
    try { await save.mutateAsync({ a: amount, n: note.trim() || undefined }); onClose(); } catch (e) { setError(apiErrorMessage(e)); }
  };
  return (
    <Drawer open onClose={onClose} side="center" size="md" title="Acknowledge cash received" description={`${move.reference} · ${move.kind_label}`}
      footer={<form onSubmit={(e) => { e.preventDefault(); void submit(); }} className="space-y-2">{problem && <p className="text-xs text-muted">{problem}</p>}
        <FormActions onCancel={onClose} submitLabel={differs ? "Record the difference" : "Confirm received"} busy={save.isPending} disabled={!!problem} /></form>}>
      <div className="space-y-4 p-4 sm:p-5">
        <FormErrorSummary errors={error} />
        <dl className="grid grid-cols-2 gap-3 rounded-xl border border-border bg-surface p-3 text-sm">
          <div><dt className="text-xs text-muted">From</dt><dd className="font-medium">{move.from ?? "—"}</dd></div>
          <div><dt className="text-xs text-muted">To</dt><dd className="font-medium">{move.to ?? "—"}</dd></div>
          <div><dt className="text-xs text-muted">Amount sent</dt><dd className="font-bold tabular-nums">{money(move.amount)}</dd></div>
          <div><dt className="text-xs text-muted">Reason</dt><dd>{move.reason ?? "—"}</dd></div>
        </dl>
        <FormSection variant="plain" title="What you received" columns={1}>
          <MoneyField label="Amount received" required currency={currency} value={amount} onChange={setAmount} />
          {differs && <Field label="Why it differs" required hint="Recorded as disputed; the difference stays visible in reconciliation."><Textarea rows={2} value={note} maxLength={1000} onChange={(e) => setNote(e.target.value)} /></Field>}
        </FormSection>
      </div>
    </Drawer>
  );
}

// ── One till session ─────────────────────────────────────────────────────────

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return <div className="min-w-0"><dt className="text-xs text-muted">{label}</dt><dd className="mt-0.5 break-words text-sm font-medium">{children}</dd></div>;
}

export function TillView({ id, onOpenDeposit }: { id: string; onOpenDeposit: (id: string) => void }) {
  const q = useTill(id);
  if (q.isLoading) return <div className="space-y-3"><Skeleton className="h-24" /><Skeleton className="h-48" /></div>;
  if (q.isError || !q.data) return <LoadError error={q.error} onRetry={() => q.refetch()} />;
  return <TillBody t={q.data} onOpenDeposit={onOpenDeposit} />;
}

function TillBody({ t, onOpenDeposit }: { t: TillDetail; onOpenDeposit: (id: string) => void }) {
  const money = useCashMoney();
  const [moving, setMoving] = useState<"float_in" | "drop" | null>(null);
  const [closing, setClosing] = useState(false);
  const [ack, setAck] = useState<CashMove | null>(null);
  const [decision, setDecision] = useState<"reject" | "clarify" | null>(null);
  const [comment, setComment] = useState("");
  const [answer, setAnswer] = useState("");
  const [error, setError] = useState("");
  const [banking, setBanking] = useState<{ handover: CashMove; payments: string[]; available: number } | null>(null);
  const review = useCashMutation(({ action, c }: { action: "approve" | "reject" | "clarify"; c?: string }) => tillApi.review(t.id, action, c));
  const respond = useCashMutation((c: string) => tillApi.respond(t.id, c));
  const figures = (t.status === "open" ? t.live : { ...t.live, ...t.figures }) as TillFigures;
  const act = async (action: "approve" | "reject" | "clarify") => {
    setError("");
    if (action !== "approve" && comment.trim().length < 3) { setError("Add a comment for the cashier"); return; }
    try { await review.mutateAsync({ action, c: comment.trim() || undefined }); setDecision(null); setComment(""); } catch (e) { setError(apiErrorMessage(e)); }
  };
  const bank = async (m: CashMove) => {
    try {
      const r = (await tillApi.handoverPayments(m.id)).data;
      setBanking({ handover: m, payments: r.payment_ids, available: Number(r.available) });
    } catch (e) { setError(apiErrorMessage(e)); }
  };
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div><p className="font-mono text-xs font-semibold text-muted">{t.reference}</p><p className="text-sm font-semibold">{t.till} · {t.cashier ?? "—"} · {t.branch ?? "No branch"}</p></div>
        <TillBadge status={t.status} review={t.review_status} variance={t.variance} />
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="rounded-xl border border-border bg-surface p-4"><p className="text-xs text-muted">{t.status === "open" ? "Expected in the till now" : "Expected at close"}</p>
          <p className="mt-1 text-2xl font-extrabold tracking-tight tabular-nums">{money(t.expected)}</p></div>
        {t.status === "closed" && <>
          <div className="rounded-xl border border-border bg-surface p-4"><p className="text-xs text-muted">Counted</p><p className="mt-1 text-2xl font-extrabold tracking-tight tabular-nums">{money(t.counted)}</p></div>
          <div className="rounded-xl border border-border bg-surface p-4"><p className="text-xs text-muted">Difference</p>
            <p className={cn("mt-1 text-2xl font-extrabold tracking-tight tabular-nums", Number(t.variance) !== 0 ? "text-(--error)" : "text-(--success)")}>{Number(t.variance) === 0 ? "None" : money(t.variance)}</p></div>
        </>}
      </div>
      {t.status === "open" && (t.can.move || t.can.close) && (
        <div className="flex flex-wrap gap-2">
          {t.can.close && <Button onClick={() => setClosing(true)}><Lock aria-hidden />Close till</Button>}
          {t.can.move && <Button variant="secondary" onClick={() => setMoving("drop")}><ArrowUpFromLine aria-hidden />Cash out</Button>}
          {t.can.move && <Button variant="secondary" onClick={() => setMoving("float_in")}><ArrowDownToLine aria-hidden />Cash in</Button>}
        </div>
      )}
      <ExpectedBreakdown f={figures} counted={t.status === "closed" ? Number(t.counted) : null} />
      <dl className="grid grid-cols-2 gap-4 sm:grid-cols-3">
        <Fact label="Opened">{dateTime(t.opened_at)}{t.opened_by && t.opened_by !== t.cashier ? ` by ${t.opened_by}` : ""}</Fact>
        {t.closed_at && <Fact label="Closed">{dateTime(t.closed_at)}{t.closed_by ? ` by ${t.closed_by}` : ""}</Fact>}
        {t.reviewed_by && <Fact label="Reviewed">{t.reviewed_by} · {dateTime(t.reviewed_at)}</Fact>}
        {t.variance_reason && <div className="col-span-full"><Fact label="Why the count differs"><span className="whitespace-pre-line font-normal">{t.variance_reason}</span></Fact></div>}
        {t.review_comment && <div className="col-span-full"><Fact label="Reviewer's comment"><span className="font-normal">{t.review_comment}</span></Fact></div>}
      </dl>

      <FormErrorSummary errors={error} />
      {t.review_blocked && <p role="note" className="rounded-xl border border-border bg-surface px-4 py-3 text-sm text-muted">{t.review_blocked}</p>}
      {t.can.review && (
        <section className="space-y-3 rounded-xl border border-accent/40 bg-accent/5 p-4 sm:p-5" aria-label="Review the difference">
          <h3 className="text-sm font-semibold">Review the closing difference</h3>
          <Field label={decision ? (decision === "reject" ? "Why is it rejected?" : "What should the cashier clarify?") : "Comment (optional)"} required={!!decision}>
            <Textarea rows={2} value={comment} maxLength={2000} onChange={(e) => setComment(e.target.value)} /></Field>
          <div className="flex flex-wrap gap-2">
            {decision ? <>
              <Button variant={decision === "reject" ? "destructive" : "default"} loading={review.isPending} onClick={() => act(decision)}>{decision === "reject" ? "Reject" : "Send request"}</Button>
              <Button variant="ghost" onClick={() => setDecision(null)}>Cancel</Button></> : <>
              <Button onClick={() => act("approve")} loading={review.isPending}><Check aria-hidden />Approve</Button>
              <Button variant="secondary" onClick={() => setDecision("clarify")}><HelpCircle aria-hidden />Request clarification</Button>
              <Button variant="destructive" onClick={() => setDecision("reject")}><X aria-hidden />Reject</Button></>}
          </div>
        </section>
      )}
      {t.can.respond && (
        <form className="space-y-3 rounded-xl border border-border p-4 sm:p-5" onSubmit={(e) => { e.preventDefault(); respond.mutateAsync(answer.trim()).then(() => setAnswer("")).catch((x) => setError(apiErrorMessage(x))); }}>
          <FormSection variant="plain" title="Answer the reviewer" columns={1}><Field label="Your answer" required><Textarea rows={2} value={answer} maxLength={2000} onChange={(e) => setAnswer(e.target.value)} /></Field></FormSection>
          <FormActions submitLabel="Send and resubmit" busy={respond.isPending} disabled={answer.trim().length < 3} />
        </form>
      )}

      <section className="space-y-2">
        <h3 className="text-sm font-semibold">Cash movements</h3>
        {t.movements.length ? <ul className="divide-y divide-border rounded-xl border border-border">{t.movements.map((m) => (
          <li key={m.id} className="space-y-1.5 px-3 py-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2"><span className="text-sm font-semibold">{m.kind_label}<span className="ml-1 font-mono text-xs font-normal text-muted">{m.reference}</span></span><span className="tabular-nums font-semibold">{money(m.amount)}</span></div>
            <p className="text-xs text-muted">{m.from ?? "—"} → {m.to ?? "—"} · {dateTime(m.created_at)}{m.reason ? ` · ${m.reason}` : ""}</p>
            <div className="flex flex-wrap items-center gap-2"><AckBadge status={m.ack_status} />
              {m.ack_status === "pending" && m.waiting_for && <span className="text-xs text-muted">Waiting for {m.waiting_for}</span>}
              {m.difference && Number(m.difference) !== 0 && <span className="text-xs font-semibold text-(--error)">Received {money(m.acknowledged_amount)} ({money(m.difference)}){m.ack_note ? ` · ${m.ack_note}` : ""}</span>}
              {m.can_acknowledge && <Button size="sm" onClick={() => setAck(m)}>Acknowledge</Button>}
              {m.kind === "handover" && m.ack_status !== "pending" && <Button size="sm" variant="secondary" onClick={() => bank(m)}>Deposit this cash</Button>}
            </div>
          </li>))}</ul> : <p className="text-sm text-muted">No cash has moved in or out of this till.</p>}
      </section>
      {t.deposits_from_handover.length > 0 && <section className="space-y-2"><h3 className="text-sm font-semibold">Deposits of the handed-over cash</h3>
        <ul className="divide-y divide-border rounded-xl border border-border">{t.deposits_from_handover.map((d) => (
          <li key={d.id}><button type="button" onClick={() => onOpenDeposit(d.id)} className="flex w-full items-center justify-between gap-3 px-3 py-2.5 text-left hover:bg-surface">
            <span className="font-mono text-xs font-semibold">{d.reference}</span><span className="flex items-center gap-2"><DepositBadge status={d.status} /><span className="tabular-nums font-semibold">{money(d.amount)}</span></span></button></li>))}</ul></section>}
      <section className="space-y-2">
        <h3 className="text-sm font-semibold">Cash sales in this session · {t.sales.length}</h3>
        {t.sales.length ? <ul className="max-h-64 divide-y divide-border overflow-y-auto rounded-xl border border-border">{t.sales.map((s) => (
          <li key={s.id} className="flex items-center justify-between gap-3 px-3 py-2 text-sm"><span><span className="font-mono text-xs font-semibold">{s.sale}</span><span className="block text-xs text-muted">{s.receipt} · {dateTime(s.at)}</span></span><span className="tabular-nums">{money(s.amount)}</span></li>))}</ul>
          : <p className="text-sm text-muted">No cash sales yet.</p>}
      </section>

      <MoveCashDrawer till={moving ? t : null} kind={moving ?? "drop"} onClose={() => setMoving(null)} />
      <CloseTillDrawer till={closing ? t : null} onClose={() => setClosing(false)} />
      <AcknowledgeDrawer move={ack} onClose={() => setAck(null)} />
      <DepositDrawer open={!!banking} onClose={() => setBanking(null)} handover={banking ? { id: banking.handover.id, reference: banking.handover.reference, paymentIds: banking.payments, available: banking.available, branchId: t.branch_id } : undefined}
        onDone={(d) => onOpenDeposit(d.id)} />
    </div>
  );
}
