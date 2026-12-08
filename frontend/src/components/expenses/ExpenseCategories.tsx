"use client";
import { TableScroll } from "@/components/ui/TableScroll";
import { useState } from "react";
import { ListPlus, Plus } from "lucide-react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { expenseWorkspaceApi } from "@/lib/api/expenseWorkspace";
import { toast } from "@/lib/feedback";
import { useExpenseCategories, useSaveExpenseCategory } from "@/lib/api/hooks";
import type { ExpenseCategory } from "@/lib/api/expenseWorkspace";
import { Input, Textarea } from "@/components/ui/Form";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { AccountPicker, FinancialError, FinancialPagination } from "@/components/accounting/FinancialShared";
import { ExpenseDenied, ExpenseHeader, useExpenseContext } from "./ExpenseShared";
import { TableState } from "@/components/ui/TableState";
import { useDebouncedValue } from "@/lib/useDebouncedValue";
export function ExpenseCategories() {
  const { scope } = useExpenseContext();
  return <Categories key={scope} />;
}
function Categories() {
  const { scope, can } = useExpenseContext();
  const [page, setPage] = useState(1), [search, setSearch] = useState("");
  const deferred = useDebouncedValue(search);
  const query = useExpenseCategories(page, deferred, scope, can("read"));
  const [editing, setEditing] = useState<ExpenseCategory | "new" | null>(null);
  const save = useSaveExpenseCategory();
  const [common, setCommon] = useState(false);
  return <div className="space-y-5"><ExpenseHeader title="Categories" description="Organize expense categories independently of product categories." />
    <div className="flex flex-wrap justify-between gap-3"><div className="w-64 max-w-full"><Input aria-label="Search expense categories" placeholder="Search categories…" value={search} onChange={e => {setSearch(e.target.value); setPage(1);}} /></div>{can("create") && <div className="flex flex-wrap gap-2"><Button variant="outline" onClick={() => setCommon(true)}><ListPlus size={14} />Add common categories</Button><Button onClick={() => setEditing("new")}><Plus size={14} />Add Category</Button></div>}</div>
    {!can("read") ? <ExpenseDenied /> : query.isLoading ? <TableState loading /> : query.error ? <FinancialError error={query.error} /> : <section className="overflow-hidden rounded-xl border border-border bg-card"><div className="overflow-x-auto"><TableScroll label="Expense categories" mobileLayout="cards"><table className="w-full min-w-[640px] text-left text-sm"><thead className="text-xs text-muted"><tr>{["Category", "Description", "Posts to", "Status", "Actions"].map(label => <th key={label} className="px-4 py-2.5 font-medium">{label}</th>)}</tr></thead><tbody className="divide-y divide-border">{query.data?.items.map(category => <tr key={category.id}><td className="px-4 py-3 font-semibold">{category.name}</td><td className="px-4 py-3 text-muted">{category.description || "—"}</td><td className="px-4 py-3 text-muted">{category.account_name || "Default expense account"}</td><td className="px-4 py-3"><span className={`rounded-md px-2 py-1 text-[10px] ${category.is_active ? "bg-accent/10 text-accent" : "bg-surface text-muted"}`}>{category.is_active ? "Active" : "Archived"}</span></td><td className="px-4 py-3">{can("update") && <Button size="sm" variant="ghost" onClick={() => setEditing(category)}>Edit</Button>}</td></tr>)}</tbody></table></TableScroll></div>{!query.data?.items.length && <p className="p-10 text-center text-xs text-muted">No expense categories. Add a category to get started.</p>}<div className="px-4 pb-2"><FinancialPagination page={page} size={25} total={query.data?.total || 0} onPage={setPage} /></div></section>}
    {common && <CommonCategories onClose={() => setCommon(false)} />}
    {editing && <CategoryForm key={editing === "new" ? "new" : editing.id} category={editing === "new" ? undefined : editing} saving={save.isPending} error={save.error} onClose={() => setEditing(null)} onSave={data => save.mutate({id: editing === "new" ? undefined : editing.id, data}, {onSuccess: () => setEditing(null)})} />}
  </div>;
}
/** Categories most businesses use: all ticked except those already added; add the ticked ones in one go. */
function CommonCategories({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["expense-workspace", "common-categories"], queryFn: () => expenseWorkspaceApi.commonCategories().then(r => r.data) });
  const [picked, setPicked] = useState<Set<string> | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const items = q.data ?? [];
  const chosen = picked ?? new Set(items.filter(c => !c.exists).map(c => c.name));
  const add = async () => {
    setBusy(true); setError(null);
    try {
      const r = await expenseWorkspaceApi.addCommonCategories([...chosen]);
      toast(r.data.added.length ? `Added ${r.data.added.length} ${r.data.added.length === 1 ? "category" : "categories"}` : "Those categories were already there");
      await qc.invalidateQueries({ queryKey: ["expense-workspace"] });
      onClose();
    } catch (e) { setError(e); } finally { setBusy(false); }
  };
  return <Drawer open side="center" size="wide" title="Add common categories" description="Categories most businesses use. Untick any you don't need; existing ones are left as they are." onClose={() => { if (!busy) onClose(); }}
    footer={<div className="flex items-center justify-end gap-2"><span className="mr-auto text-xs text-muted">{chosen.size} selected</span><Button variant="outline" onClick={onClose} disabled={busy}>Cancel</Button><Button onClick={() => void add()} loading={busy} disabled={!chosen.size}>Add {chosen.size || ""} {chosen.size === 1 ? "category" : "categories"}</Button></div>}>
    <div className="space-y-3 p-5">
      {error != null && <FinancialError error={error} />}
      {q.isLoading || q.error ? <TableState loading={q.isLoading} error={q.error} onRetry={() => void q.refetch()} /> : <>
        <div className="flex gap-3 text-xs"><button type="button" className="font-semibold text-accent hover:underline" onClick={() => setPicked(new Set(items.filter(c => !c.exists).map(c => c.name)))}>Select all</button>
          <button type="button" className="font-semibold text-muted hover:underline" onClick={() => setPicked(new Set())}>Select none</button></div>
        <ul className="divide-y divide-border rounded-xl border border-border">{items.map(c => (
          <li key={c.name}><label className={`flex min-h-11 items-start gap-3 px-3 py-2 ${c.exists ? "opacity-60" : "cursor-pointer hover:bg-surface"}`}>
            <input type="checkbox" className="mt-1" disabled={c.exists} checked={c.exists || chosen.has(c.name)}
              onChange={e => setPicked(() => { const next = new Set(chosen); if (e.target.checked) next.add(c.name); else next.delete(c.name); return next; })} />
            <span className="min-w-0"><span className="block text-sm font-medium text-foreground">{c.name}{c.exists && <span className="ml-2 text-xs font-normal text-muted">Already added</span>}</span>
              <span className="block text-xs text-muted">{c.description}</span></span>
          </label></li>))}</ul>
      </>}
    </div>
  </Drawer>;
}

function CategoryForm({ category, saving, error, onClose, onSave }: { category?: ExpenseCategory; saving: boolean; error: unknown; onClose: () => void; onSave: (data: Omit<ExpenseCategory, "id" | "account_name">) => void }) {
  const [name, setName] = useState(category?.name || ""), [description, setDescription] = useState(category?.description || ""), [active, setActive] = useState(category?.is_active ?? true), [account, setAccount] = useState(category?.account_id || "");
  return <Drawer open side="center" size="wide" title={category ? "Edit Expense Category" : "Add Expense Category"} onClose={() => {if (!saving) onClose();}}><form className="space-y-4 p-5" onSubmit={event => {event.preventDefault(); if (!saving) onSave({name: name.trim(), description: description.trim() || null, is_active: active, account_id: account || null});}}><label className="block text-xs font-medium">Name<Input autoFocus required maxLength={50} value={name} onChange={e => setName(e.target.value)} disabled={saving} /></label><label className="block text-xs font-medium">Description<Textarea rows={3} maxLength={255} value={description} onChange={e => setDescription(e.target.value)} disabled={saving} /></label><div className="block text-xs font-medium">Expense account<p className="mb-1.5 mt-0.5 text-[11px] font-normal text-muted">Approved expenses in this category post to this account. Leave it on the default to use the standard account (General Expenses for custom categories).</p><AccountPicker label="Expense account" type="Expense" emptyLabel="Default expense account" value={account} onChange={setAccount} /></div><label className="flex items-center gap-2 text-xs"><input type="checkbox" checked={active} onChange={e => setActive(e.target.checked)} disabled={saving} />Active</label>{category && <p className="text-[11px] leading-relaxed text-muted">Renaming updates this category on existing expenses. Archive to stop new use while keeping expense history.</p>}<FinancialError error={error} /><div className="flex justify-end gap-2 border-t border-border pt-4"><Button variant="outline" disabled={saving} onClick={onClose}>Cancel</Button><Button type="submit" disabled={saving || !name.trim()}>{saving ? "Saving…" : "Save Category"}</Button></div></form></Drawer>;
}
