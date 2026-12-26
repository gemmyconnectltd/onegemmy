"use client";
import { apiErrorMessage } from "@/lib/api/errors";
import { useRef, useState } from "react";

import { useCreateRecurringExpense, useExpenseCategories, useExpenseDetail, useExpenseReceipt, useExpenseSettings, useMyBranches, useSaveExpense, useSuppliers } from "@/lib/api/hooks";
import type { ExpenseRecord } from "@/lib/api/expenseWorkspace";
import { useAuth } from "@/lib/auth";
import { Field, Input, Select, Textarea } from "@/components/ui/Form";
import { FileDropzone, FormActions, FormErrorSummary, MoneyField } from "@/components/ui/FormKit";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { PageLoader } from "@/components/ui/PageLoader";
import { FinancialError } from "@/components/accounting/FinancialShared";
import { EXPENSE_METHODS, useExpenseContext } from "./ExpenseShared";
import { useDebouncedValue } from "@/lib/useDebouncedValue";
import { useTaxCodes } from "@/lib/api/taxManagement";

/** The VAT codes every business gets when Tax Management is set up; the rates live in Tax Management. */
const EXPENSE_VAT_CODES = [["VAT-S", "Standard-rated VAT"], ["VAT-Z", "Zero-rated"], ["VAT-E", "Exempt"], ["VAT-O", "Outside the scope of VAT"]] as const;

export function ExpenseEditor({ id, onClose, onSaved }: { id: string | null; onClose: () => void; onSaved: (id: string) => void }) {
  const { scope, can } = useExpenseContext();
  const detail = useExpenseDetail(id, 1, scope, can("read"));
  const [busy, setBusy] = useState(false);
  return <Drawer open side="center" title={id ? "Edit Expense" : "Record Expense"} description={id ? "Change this expense before it is decided." : "Quickly record a business expense."} size="wide" onClose={() => { if (!busy) onClose(); }}>
    {!can(id ? "update" : "create") ? <p role="alert" className="p-5 text-sm text-muted">You don’t have permission to {id ? "edit" : "record"} expenses.</p> : id && detail.isLoading ? <div className="p-5"><PageLoader variant="compact" /></div> : detail.error ? <div className="p-5"><FinancialError error={detail.error} /></div> : id && detail.data?.record.status !== "Pending" ? <p role="alert" className="p-5 text-sm text-muted">Only pending expenses can be edited.</p> : <ExpenseForm key={`${scope}:${id || "new"}`} initial={detail.data?.record} onClose={onClose} onSaved={onSaved} onBusy={setBusy} />}
  </Drawer>;
}
function ExpenseForm({ initial, onClose, onSaved, onBusy }: { initial?: ExpenseRecord; onClose: () => void; onSaved: (id: string) => void; onBusy: (busy: boolean) => void }) {
  const { scope, currency, can, money } = useExpenseContext();
  const { hasPermission, user, activeBranchId } = useAuth();
  const settings = useExpenseSettings();
  const branches = useMyBranches();
  const [branchId, setBranchId] = useState(activeBranchId ?? user?.branchId ?? "");
  const [form, setForm] = useState({title: initial?.title || "", amount: initial ? String(initial.amount) : "", expense_date: initial?.expense_date || new Date().toISOString().slice(0, 10), category: initial?.category || "", payment_method: initial?.payment_method || "Cash", supplier_id: initial?.supplier_id || "", reference_number: initial?.reference_number || "", notes: initial?.notes || "", tax_code: initial?.tax_code || "", vat_recoverable: initial?.vat_recoverable == null ? "" : initial.vat_recoverable ? "yes" : "no", supplier_invoice_number: initial?.supplier_invoice_number || "", withholding_code: initial?.withholding_code || ""});
  const categoryQuery = useExpenseCategories(1, "", scope);
  const [supplierSearch, setSupplierSearch] = useState("");
  const suppliers = useSuppliers(1, 25, useDebouncedValue(supplierSearch), {enabled: hasPermission("vendors:read")});
  const [file, setFile] = useState<File | null>(null);
  const [onCredit, setOnCredit] = useState(!!initial?.on_credit);
  const [repeat, setRepeat] = useState<"none" | "weekly" | "monthly">("none");
  const [allowDuplicate, setAllowDuplicate] = useState(false);
  const createRecurring = useCreateRecurringExpense();
  const [error, setError] = useState<unknown>(null);
  const [savedId, setSavedId] = useState<string | null>(null);
  const retryKey = useRef<string | null>(null), submitting = useRef(false);
  const save = useSaveExpense(), attach = useExpenseReceipt();
  const busy = save.isPending || attach.isPending;
  const frozen = busy || !!savedId;
  const taxCodes = useTaxCodes(hasPermission("tax_rules:read"));
  const withholding = (taxCodes.data ?? []).filter(c => c.tax_type === "withholding" && c.is_active !== false);
  const set = (field: keyof typeof form, value: string) => setForm(previous => ({...previous, [field]: value}));
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (submitting.current) return;
    if (!form.title.trim() || !form.category.trim() || !/^\d+(\.\d{1,2})?$/.test(form.amount) || Number(form.amount) <= 0) {setError({detail: "Enter a description, category and positive amount with up to two decimal places."}); return;}
    if (file && (file.size > 5 * 1024 * 1024 || !["application/pdf", "image/png", "image/jpeg"].includes(file.type))) {setError({detail: "Choose a PDF, PNG or JPEG receipt up to 5 MB."}); return;}
    submitting.current = true; onBusy(true); setError(null);
    try {
      let id = savedId;
      if (!id) {
        retryKey.current ||= crypto.randomUUID();
        const result = await save.mutateAsync({id: initial?.id, data: {...form, title: form.title.trim(), notes: form.notes.trim() || null, supplier_id: form.supplier_id || null, reference_number: form.reference_number.trim() || null, tax_code: form.tax_code || null, vat_recoverable: form.tax_code === "VAT-S" && form.vat_recoverable ? form.vat_recoverable === "yes" : null, supplier_invoice_number: form.supplier_invoice_number.trim() || null, withholding_code: form.withholding_code.trim() || null, ...(initial ? {} : {client_reference: retryKey.current, on_credit: onCredit, allow_duplicate: allowDuplicate, ...(branchId ? {branch_id: branchId} : {})})}});
        id = result.data.id; setSavedId(id);
        if (!initial && repeat !== "none") {
          const next = new Date(`${form.expense_date}T00:00:00`);
          if (repeat === "weekly") next.setDate(next.getDate() + 7); else next.setMonth(next.getMonth() + 1);
          await createRecurring.mutateAsync({ title: form.title.trim(), amount: form.amount, category: form.category, frequency: repeat, next_date: `${next.getFullYear()}-${String(next.getMonth() + 1).padStart(2, "0")}-${String(next.getDate()).padStart(2, "0")}`, payment_method: form.payment_method, supplier_id: form.supplier_id || null, on_credit: onCredit });
        }
      }
      if (file) await attach.mutateAsync({id, file});
      onSaved(id);
    } catch (cause) { setError(cause); }
    finally {submitting.current = false; onBusy(false); }
  }
  const failure = error == null ? null : (apiErrorMessage(error, "The expense could not be saved."));
  const duplicate = failure?.startsWith("Possible duplicate") && !allowDuplicate;
  const code = initial?.currency_code || currency;
  // Approval follows the business's rule (Expenses → Rules): under the limit it is approved at once, otherwise it waits.
  const limit = settings.data?.auto_approve_below != null ? Number(settings.data.auto_approve_below) : null;
  const amount = Number(form.amount) || 0;
  const needsApproval = limit == null || amount > limit;
  const pickBranch = !initial && !user?.branchId && (branches.data?.items.length ?? 0) > 1;
  return <form onSubmit={submit} className="flex min-h-full flex-col">
    <div className="flex-1 space-y-4 p-4 sm:p-5">
      <FormErrorSummary errors={failure} />
      {duplicate && <Button type="button" variant="outline" onClick={() => { setAllowDuplicate(true); setError(null); }}>This is a different expense. Allow it, then save again</Button>}
      {savedId && error != null && <p className="text-xs text-muted">The expense is saved. Save again to attach the receipt; this will not create another expense.</p>}

      <Field label="Description" required><Input aria-label="Expense description" required maxLength={255} autoFocus={!initial} value={form.title} onChange={e => set("title", e.target.value)} placeholder="e.g. Office rent, staff transport, electricity" disabled={frozen} /></Field>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MoneyField aria-label="Expense amount" label={`Amount (${code})`} required currency={code} value={form.amount} onChange={value => set("amount", value)} disabled={frozen} />
        <Field label="Date" required><Input aria-label="Expense date" type="date" required value={form.expense_date} onChange={e => set("expense_date", e.target.value)} disabled={frozen} /></Field>
        <Field label="Category" required><Select aria-label="Expense category" required value={form.category} onChange={e => set("category", e.target.value)} disabled={frozen}>
          <option value="">Choose a category</option>{categoryQuery.data?.items.filter(c => c.is_active || c.name === form.category).map(c => <option key={c.id} value={c.name}>{c.name}</option>)}</Select></Field>
        <Field label="Payment method" required><Select aria-label="Expense payment method" value={onCredit ? "__later" : form.payment_method} disabled={frozen}
          onChange={e => { if (e.target.value === "__later") setOnCredit(true); else { setOnCredit(false); set("payment_method", e.target.value); } }}>
          {EXPENSE_METHODS.map(method => <option key={method}>{method}</option>)}{!initial && <option value="__later">Pay later (owed to the supplier)</option>}</Select></Field>
      </div>
      {pickBranch && <Field label="Branch"><Select aria-label="Expense branch" value={branchId} onChange={e => setBranchId(e.target.value)} disabled={frozen}>
        {branches.data?.items.map(b => <option key={b.id} value={b.id}>{b.name}</option>)}</Select></Field>}

      <div className="grid items-start gap-4 lg:grid-cols-2">
      <FileDropzone label="Receipt or invoice (optional)" files={file ? [file] : []} existing={initial?.receipt_name ? [initial.receipt_name] : undefined} maxFiles={1}
        onChange={files => { setFile(files[0] ?? null); setError(null); }} disabled={busy || !can("update")} hint="PDF, PNG or JPEG, up to 5 MB." />

      <details className="group rounded-xl border border-border" open={!!(initial?.supplier_id || initial?.reference_number || initial?.notes || initial?.tax_code || initial?.withholding_code) || undefined}>
        <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between px-4 text-sm font-semibold text-foreground">Additional details<span className="text-xs font-normal text-muted group-open:hidden">Supplier, reference, tax, notes{!initial ? ", repeat" : ""}</span></summary>
        <div className="space-y-4 border-t border-border p-4">
          {hasPermission("vendors:read") && <Field label="Supplier / payee"><Input aria-label="Search supplier" placeholder="Find supplier…" value={supplierSearch} onChange={e => setSupplierSearch(e.target.value)} disabled={frozen} className="mb-1.5" />
            <Select aria-label="Expense supplier" value={form.supplier_id} onChange={e => set("supplier_id", e.target.value)} disabled={frozen}><option value="">No supplier</option>{suppliers.data?.items.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</Select></Field>}
          <Field label="Reference number"><Input aria-label="Expense reference number" maxLength={100} value={form.reference_number} onChange={e => set("reference_number", e.target.value)} placeholder="Receipt or invoice number" disabled={frozen} /></Field>
          <fieldset className="grid gap-4 sm:grid-cols-2">
            <legend className="mb-1 text-xs font-semibold text-foreground">Tax on the supplier&apos;s invoice</legend>
            <Field label="VAT on the invoice" hint="The amount above includes this VAT; the tax is worked out from the approved rate in force on the expense date.">
              <Select aria-label="VAT on the invoice" value={form.tax_code} onChange={e => set("tax_code", e.target.value)} disabled={frozen}>
                <option value="">No VAT recorded</option>{EXPENSE_VAT_CODES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</Select></Field>
            {form.tax_code === "VAT-S" && <Field label="Claim this VAT back" hint="Leave on the default unless the VAT cannot be reclaimed (e.g. entertainment).">
              <Select aria-label="Claim this VAT back" value={form.vat_recoverable} onChange={e => set("vat_recoverable", e.target.value)} disabled={frozen}>
                <option value="">Default for the code</option><option value="yes">Yes, claim it</option><option value="no">No, it is part of the cost</option></Select></Field>}
            <Field label="Supplier invoice number"><Input aria-label="Supplier invoice number" maxLength={100} value={form.supplier_invoice_number} onChange={e => set("supplier_invoice_number", e.target.value)} placeholder="As printed on the invoice" disabled={frozen} /></Field>
            <Field label="Withholding tax" hint="Withheld from the supplier and owed to the tax authority. Needs an approved withholding rule.">
              {withholding.length ? <Select aria-label="Withholding tax" value={form.withholding_code} onChange={e => set("withholding_code", e.target.value)} disabled={frozen}>
                <option value="">None</option>{withholding.map(c => <option key={c.id} value={c.code}>{c.code} · {c.name}</option>)}</Select>
                : <Input aria-label="Withholding tax code" maxLength={30} value={form.withholding_code} onChange={e => set("withholding_code", e.target.value.toUpperCase())} placeholder="e.g. WHT-15" disabled={frozen} />}</Field>
            {initial?.tax_amount != null && Number(initial.tax_amount) !== 0 && <p className="text-xs text-muted sm:col-span-2">Recorded VAT: {initial.tax_amount}{initial.vat_recoverable === false ? " (not claimed)" : ""}</p>}
            {initial?.withholding_amount != null && Number(initial.withholding_amount) !== 0 && <p className="text-xs text-muted sm:col-span-2">Recorded withholding: {initial.withholding_amount}</p>}
          </fieldset>
          <Field label="Notes"><Textarea aria-label="Expense notes" rows={2} value={form.notes} onChange={e => set("notes", e.target.value)} disabled={frozen} /></Field>
          {!initial && <Field label="Repeat"><Select aria-label="Repeat this expense" value={repeat} onChange={e => setRepeat(e.target.value as "none" | "weekly" | "monthly")} disabled={frozen}><option value="none">Does not repeat</option><option value="weekly">Every week</option><option value="monthly">Every month</option></Select></Field>}
        </div>
      </details>
      </div>

      <p className={`rounded-lg px-3 py-2 text-xs ${needsApproval ? "bg-(--warning)/10 text-foreground" : "bg-accent/5 text-foreground"}`}>
        {needsApproval
          ? <><strong>Needs approval.</strong> {limit != null ? `Expenses over ${money(limit, code)} are reviewed before they are posted.` : "Every expense is reviewed before it is posted."} {onCredit ? "It stays unpaid until you record the payment." : ""}</>
          : <><strong>Approved automatically</strong> (up to {money(limit!, code)}) and posted to the books. {onCredit ? "It stays unpaid until you record the payment." : ""}</>}
      </p>
    </div>
    <FormActions sticky onCancel={onClose} busy={busy} submitLabel={initial ? "Save changes" : needsApproval ? "Submit for approval" : "Save expense"} />
  </form>;
}
