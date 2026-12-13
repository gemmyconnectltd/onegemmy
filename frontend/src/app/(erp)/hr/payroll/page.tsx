"use client";
import { TableScroll } from "@/components/ui/TableScroll";

import { useState } from "react";
import { DollarSign, Trash2, Check } from "lucide-react";
import type { ApiPayroll } from "@/lib/api/hr";
import { usePayroll, useEmployees, useCreatePayroll, useMarkPaid, useDeletePayroll } from "@/lib/api/hooks";
import { fmtMoney } from "@/lib/config";
import { useAppConfig } from "@/lib/appConfig";
import { Drawer } from "@/components/ui/Drawer";
import { Field, Input, Select, FormFooter } from "@/components/ui/Form";
import { EmptyState, ErrorState, StatusBadge } from "@/components/hr/State";
import { BulkActionBar } from "@/components/ui/BulkActionBar";
import { useBulkSelection } from "@/lib/useBulkSelection";
import { useConfirmDialog } from "@/components/ui/ConfirmDialog";
import { BusyIcon } from "@/components/ui/BusyIcon";
import { isPendingFor } from "@/lib/loadState";
import { TableState } from "@/components/ui/TableState";

export default function PayrollPage() {
  const { currencySymbol, brandColor } = useAppConfig();
  const fmt = (v: number) => fmtMoney(v, currencySymbol);
  const currentPeriod = new Date().toISOString().slice(0, 7);

  const [period, setPeriod] = useState(currentPeriod);
  const [showForm, setShowForm] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [form, setForm] = useState({
    employee_id: "",
    base_salary: "",
    bonus: "0",
    deductions: "0",
  });

  const { data: payData, isLoading: payLoading, isError, refetch } = usePayroll(period);
  const { data: empData, isLoading: empLoading } = useEmployees();
  const entries = payData?.items ?? [];
  const employees = empData?.items ?? [];
  const loading = payLoading || empLoading;
  const error = isError ? "Could not load payroll." : null;

  const createPayroll = useCreatePayroll();
  const markPaid = useMarkPaid();
  const deletePayroll = useDeletePayroll();

  const submit = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!form.employee_id) return;
    createPayroll.mutate({
      employee_id: form.employee_id,
      period,
      base_salary: Number(form.base_salary) || 0,
      bonus: Number(form.bonus) || 0,
      deductions: Number(form.deductions) || 0,
    }, {
      onSuccess: () => {
        setShowForm(false);
        setForm({ employee_id: "", base_salary: "", bonus: "0", deductions: "0" });
      },
      onError: () => setNotice("Could not add the payroll entry (it may already exist for this period)."),
    });
  };

  const handleMarkPaid = (p: ApiPayroll) => {
    if (markPaid.isPending) return;  // one payment at a time: a second click must never record it twice
    markPaid.mutate(p.id, { onError: () => setNotice("Could not mark as paid.") });
  };

  const { confirm, dialog: confirmDialog } = useConfirmDialog();
  const bulk = useBulkSelection(entries.map((p) => p.id));
  const [bulkDeleting, setBulkDeleting] = useState(false);

  const remove = (p: ApiPayroll) => {
    confirm({
      title: "Delete Payroll Entry",
      message: "Delete this payroll entry? This cannot be undone.",
      confirmLabel: "Delete",
      danger: true,
      onConfirm: () => deletePayroll.mutateAsync(p.id, { onError: () => setNotice("Could not delete the entry.") }),
    });
  };

  function confirmBulkDelete() {
    confirm({
      title: "Delete Payroll Entries",
      message: `Delete ${bulk.count} selected entr${bulk.count === 1 ? "y" : "ies"}? This cannot be undone.`,
      confirmLabel: "Delete",
      danger: true,
      onConfirm: async () => {
        setBulkDeleting(true);
        await Promise.allSettled(Array.from(bulk.selected).map((id) => deletePayroll.mutateAsync(id)));
        setBulkDeleting(false);
        bulk.clear();
      },
    });
  }

  const totalNet = entries.reduce((s, p) => s + p.net_pay, 0);
  const totalPayable = entries.filter((p) => p.status === "Pending").reduce((s, p) => s + p.net_pay, 0);

  return (
    <div className="space-y-6">
      {confirmDialog}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="pesaa-page-title text-foreground">Payroll</h1>
          <p className="text-sm text-muted mt-0.5">Total net for {period}: <span className="font-bold text-accent">{fmt(totalNet)}</span></p>
        </div>
        <button
          onClick={() => setShowForm(true)}
          className="flex items-center gap-2 text-white px-4 py-2.5 text-sm font-semibold transition-colors rounded-lg"
          style={{ backgroundColor: brandColor }}
        >
          <DollarSign size={15} /> Add Entry
        </button>
      </div>

      {notice && <p className="text-sm text-red-500 bg-red-50 border border-red-100 rounded-lg px-4 py-2.5">{notice}</p>}

      <div className="flex flex-wrap items-end gap-3">
        <Field label="Period">
          <Input type="month" value={period} onChange={(e) => setPeriod(e.target.value)} />
        </Field>
        <div className="flex-1" />
        <div className="bg-card border border-border rounded-lg px-4 py-2">
          <p className="text-[11px] text-muted font-medium">Pending net</p>
          <p className="text-sm font-bold text-foreground">{fmt(totalPayable)}</p>
        </div>
      </div>

      {loading ? (
        <TableState loading />
      ) : error ? (
        <ErrorState message={error} onRetry={refetch} />
      ) : entries.length === 0 ? (
        <div className="bg-card border border-border rounded-xl">
          <EmptyState message="No payroll entries for this period yet." />
        </div>
      ) : (
        <div className="bg-card border border-border rounded-xl overflow-hidden shadow-sm">
          {bulk.count > 0 && (
            <div className="p-4 border-b border-border">
              <BulkActionBar count={bulk.count} label="entry" pluralLabel="entries" onDelete={confirmBulkDelete} onClear={bulk.clear} deleting={bulkDeleting} />
            </div>
          )}
          <TableScroll><table className="w-full min-w-[640px]">
            <thead>
              <tr className="border-b border-border text-left text-xs text-muted">
                <th className="p-4 w-10">
                  <input type="checkbox" checked={bulk.allSelected} ref={(el) => { if (el) el.indeterminate = bulk.someSelected; }} onChange={bulk.toggleAll} className="w-4 h-4 rounded" disabled={entries.length === 0} />
                </th>
                <th className="p-4 font-semibold">Employee</th>
                <th className="p-4 font-semibold text-right">Base Salary</th>
                <th className="p-4 font-semibold text-right">Bonus</th>
                <th className="p-4 font-semibold text-right">Deductions</th>
                <th className="p-4 font-semibold text-right">PAYE</th>
                <th className="p-4 font-semibold text-right">RSSB (employee / employer)</th>
                <th className="p-4 font-semibold text-right">Net Pay</th>
                <th className="p-4 font-semibold">Status</th>
                <th className="p-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {entries.map((p) => (
                <tr key={p.id} className="hover:bg-surface/50 transition-colors">
                  <td className="p-4">
                    <input type="checkbox" checked={bulk.selected.has(p.id)} onChange={() => bulk.toggle(p.id)} className="w-4 h-4 rounded" />
                  </td>
                  <td className="p-4">
                    <p className="text-sm font-medium text-foreground">{p.employee?.full_name ?? "—"}</p>
                    {p.employee?.job_title && <p className="text-xs text-muted">{p.employee.job_title}</p>}
                  </td>
                  <td className="p-4 text-right text-sm text-foreground">{fmt(p.base_salary)}</td>
                  <td className="p-4 text-right text-sm text-emerald-600">{p.bonus ? fmt(p.bonus) : "—"}</td>
                  <td className="p-4 text-right text-sm text-red-500">{fmt(p.deductions)}
                    {p.statutory_status === "calculated" && <p className="text-xs text-muted">Other: {fmt(p.other_deductions ?? 0)}</p>}</td>
                  {p.statutory_status === "calculated" ? <>
                    <td className="p-4 text-right text-sm text-foreground">{fmt(p.paye ?? 0)}</td>
                    <td className="p-4 text-right text-sm text-foreground">{fmt(p.rssb_employee ?? 0)} / {fmt(p.rssb_employer ?? 0)}</td>
                  </> : <td colSpan={2} className="p-4 text-right text-xs text-muted" title="PAYE and RSSB are worked out only once their rules are approved in Tax Management">Not configured</td>}
                  <td className="p-4 text-right text-sm font-bold text-foreground">{fmt(p.net_pay)}</td>
                  <td className="p-4"><StatusBadge status={p.status} /></td>
                  <td className="p-4">
                    <div className="flex items-center justify-end gap-1.5">
                      {p.status === "Pending" && (
                        <button
                          type="button"
                          onClick={() => handleMarkPaid(p)}
                          disabled={isPendingFor(markPaid, p.id)}
                          aria-busy={isPendingFor(markPaid, p.id) || undefined}
                          className="w-7 h-7 rounded-md flex items-center justify-center bg-emerald-50 text-emerald-600 hover:bg-emerald-100 transition-colors disabled:opacity-50 disabled:pointer-events-none"
                          aria-label="Mark paid"
                        >
                          <BusyIcon busy={isPendingFor(markPaid, p.id)} icon={Check} />
                        </button>
                      )}
                      <button type="button" onClick={() => remove(p)} className="w-7 h-7 rounded-md flex items-center justify-center text-muted hover:text-red-500 hover:bg-red-50 transition-colors" aria-label="Delete">
                        <Trash2 size={14} />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table></TableScroll>
        </div>
      )}

      <Drawer open={showForm} onClose={() => setShowForm(false)} title="Add Payroll Entry" description={`New payroll entry for ${period}`}>
        <form onSubmit={submit} className="space-y-4 p-5">
          <Field label="Employee" required>
            <Select required value={form.employee_id} onChange={(e) => {
              const emp = employees.find((x) => x.id === e.target.value);
              setForm({ ...form, employee_id: e.target.value, base_salary: emp ? String(emp.salary || 0) : "" });
            }}>
              <option value="">Select employee</option>
              {employees.map((e) => (
                <option key={e.id} value={e.id}>{e.full_name}</option>
              ))}
            </Select>
          </Field>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <Field label="Base salary" required>
              <Input type="number" required value={form.base_salary} onChange={(e) => setForm({ ...form, base_salary: e.target.value })} placeholder="0" />
            </Field>
            <Field label="Bonus">
              <Input type="number" value={form.bonus} onChange={(e) => setForm({ ...form, bonus: e.target.value })} placeholder="0" />
            </Field>
            <Field label="Other deductions" hint="PAYE and RSSB are added automatically once approved in Tax Management">
              <Input type="number" value={form.deductions} onChange={(e) => setForm({ ...form, deductions: e.target.value })} placeholder="0" />
            </Field>
          </div>
          <p className="text-xs text-muted">
            Net pay before statutory deductions: <span className="font-bold text-foreground">{fmt((Number(form.base_salary) || 0) + (Number(form.bonus) || 0) - (Number(form.deductions) || 0))}</span>
          </p>
          <FormFooter submitLabel={"Add Entry"} busy={createPayroll.isPending} busyLabel="Saving…" onCancel={() => setShowForm(false)} disabled={createPayroll.isPending} />
        </form>
      </Drawer>
    </div>
  );
}
