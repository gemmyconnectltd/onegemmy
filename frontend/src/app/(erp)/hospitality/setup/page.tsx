"use client";

import { useState } from "react";
import { Pencil, Plus, Sparkles, Trash2 } from "lucide-react";
import { Badge, HospitalityHeader, money } from "@/components/hospitality/shared";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FieldErrors, Input, Select } from "@/components/ui/Form";
import { FormActions, FormErrorSummary } from "@/components/ui/FormKit";
import { TableWrap } from "@/components/ui/Table";
import { TableState } from "@/components/ui/TableState";
import { Toggle } from "@/components/ui/Toggle";
import { useCategories } from "@/lib/api/hooks";
import {
  hospitalityApi, useHospitalityRefresh, useHospitalitySetup, useMenu,
  type Area, type DiningTable, type ModifierGroup, type Station,
} from "@/lib/api/hospitality";
import { useAuth } from "@/lib/auth";
import { askConfirm } from "@/lib/feedback";
import { useSubmit } from "@/lib/useSubmit";
import { cn } from "@/lib/utils";

type Tab = "tables" | "stations" | "choices" | "menu";
const TABS: { key: Tab; label: string }[] = [
  { key: "tables", label: "Tables" }, { key: "stations", label: "Kitchen & bar stations" }, { key: "choices", label: "Choices & extras" }, { key: "menu", label: "Menu" },
];

/** Set up the floor (areas, tables), where items are prepared (stations), the choices guests make, and which items are sold out. */
export default function SetupPage() {
  const [tab, setTab] = useState<Tab>("tables");
  const { hasPermission } = useAuth();
  const can = hasPermission("hospitality:approve");
  return (
    <>
      <HospitalityHeader title="Setup" description="Your tables, the stations that prepare orders, the choices guests make and what is on the menu today." />
      <div role="tablist" aria-label="Setup" className="mb-4 flex gap-1 overflow-x-auto border-b border-border">
        {TABS.map((t) => (
          <button key={t.key} role="tab" type="button" aria-selected={tab === t.key} onClick={() => setTab(t.key)}
            className={cn("-mb-px shrink-0 border-b-2 px-3 py-2 text-[13.5px] font-semibold", tab === t.key ? "border-[var(--primary)] text-[var(--primary)]" : "border-transparent text-muted hover:text-foreground")}>{t.label}</button>
        ))}
      </div>
      {!can && <p className="mb-4 rounded-lg bg-surface px-3 py-2 text-[13px] text-muted">You can look but not change setup. Ask a manager for the hospitality approve permission.</p>}
      {tab === "tables" && <TablesTab can={can} />}
      {tab === "stations" && <StationsTab can={can} />}
      {tab === "choices" && <ChoicesTab can={can} />}
      {tab === "menu" && <MenuTab can={can} />}
    </>
  );
}

function TablesTab({ can }: { can: boolean }) {
  const setup = useHospitalitySetup();
  const [area, setArea] = useState<Area | "new" | null>(null);
  const [table, setTable] = useState<DiningTable | "new" | null>(null);
  const [bulk, setBulk] = useState(false);
  const areas = setup.data?.areas ?? [];
  const tables = setup.data?.tables ?? [];
  const areaName = (id: string | null) => areas.find((a) => a.id === id)?.name ?? "—";
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap gap-2">
        {can && <Button onClick={() => setBulk(true)}><Plus aria-hidden />Add tables</Button>}
        {can && <Button variant="outline" onClick={() => setTable("new")}>Add one table</Button>}
        {can && <Button variant="outline" onClick={() => setArea("new")}>Add a dining area</Button>}
      </div>
      {areas.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {areas.map((a) => (
            <span key={a.id} className="inline-flex items-center gap-2 rounded-full border border-border px-3 py-1 text-[13px]">
              {a.name} <span className="text-muted">{tables.filter((t) => t.area_id === a.id).length}</span>
              {!a.is_active && <Badge tone="neutral">Hidden</Badge>}
              {can && <button type="button" aria-label={`Edit ${a.name}`} onClick={() => setArea(a)} className="text-muted hover:text-foreground"><Pencil size={12} /></button>}
            </span>
          ))}
        </div>
      )}
      <TableState loading={setup.isLoading} error={setup.error} onRetry={() => void setup.refetch()} empty={!setup.isLoading && tables.length === 0}
        title="No tables yet" hint="Add tables in one go, e.g. T1 to T12. Group them into areas (Inside, Terrace) if you like." />
      {tables.length > 0 && (
        <TableWrap>
          <table>
            <thead><tr><th>Table</th><th>Area</th><th className="text-right">Seats</th><th>Status</th>{can && <th className="text-right"><span className="sr-only">Actions</span></th>}</tr></thead>
            <tbody>
              {tables.map((t) => (
                <tr key={t.id}>
                  <td className="font-semibold">{t.name}</td><td>{areaName(t.area_id)}</td><td className="text-right">{t.seats}</td>
                  <td>{!t.is_active ? <Badge tone="neutral">Not used</Badge> : t.hold ? <Badge tone="warning">{t.hold}</Badge> : <Badge tone="success">Active</Badge>}</td>
                  {can && <td className="text-right"><Button size="sm" variant="ghost" aria-label={`Edit table ${t.name}`} onClick={() => setTable(t)}><Pencil aria-hidden /></Button></td>}
                </tr>
              ))}
            </tbody>
          </table>
        </TableWrap>
      )}
      {area && <AreaForm area={area === "new" ? null : area} onClose={() => setArea(null)} />}
      {table && <TableForm table={table === "new" ? null : table} areas={areas} onClose={() => setTable(null)} />}
      {bulk && <BulkTablesForm areas={areas} onClose={() => setBulk(false)} />}
    </div>
  );
}

function AreaForm({ area, onClose }: { area: Area | null; onClose: () => void }) {
  const refresh = useHospitalityRefresh();
  const [name, setName] = useState(area?.name ?? "");
  const [active, setActive] = useState(area?.is_active ?? true);
  const [tried, setTried] = useState(false);
  const save = useSubmit(() => hospitalityApi.saveArea({ name: name.trim(), is_active: active, sort_order: area?.sort_order ?? 0 }, area?.id), {
    success: area ? "Area saved." : "Area added.", onSuccess: () => { refresh(); onClose(); },
  });
  const problem = !name.trim() ? "Enter the area's name." : null;
  return (
    <Drawer open side="center" size="md" onClose={() => !save.busy && onClose()} title={area ? "Edit dining area" : "Add a dining area"} description="For example Inside, Terrace or VIP.">
      <form noValidate className="space-y-4 p-4 sm:p-5" onSubmit={(e) => { e.preventDefault(); setTried(true); if (!problem) void save.submit(); }}>
        <FormErrorSummary errors={tried && problem ? [problem] : []} error={save.error} />
        <FieldErrors errors={save.fieldErrors}>
          <fieldset disabled={save.busy} className="space-y-3">
            <Field label="Name" name="name" required error={tried ? problem : null}><Input autoFocus maxLength={80} value={name} onChange={(e) => setName(e.target.value)} /></Field>
            <div className="flex items-center justify-between rounded-lg border border-border px-3 py-2.5"><span className="text-sm font-medium">Shown on the floor</span><Toggle checked={active} onChange={setActive} label="Shown on the floor" /></div>
          </fieldset>
        </FieldErrors>
        <FormActions onCancel={onClose} busy={save.busy} submitLabel={area ? "Save" : "Add area"} />
      </form>
    </Drawer>
  );
}

function TableForm({ table, areas, onClose }: { table: DiningTable | null; areas: Area[]; onClose: () => void }) {
  const refresh = useHospitalityRefresh();
  const [v, setV] = useState({ name: table?.name ?? "", area: table?.area_id ?? "", seats: String(table?.seats ?? 4), shape: table?.shape ?? "square", active: table?.is_active ?? true });
  const [tried, setTried] = useState(false);
  const save = useSubmit(() => hospitalityApi.saveTable({ name: v.name.trim(), area_id: v.area || null, seats: Number(v.seats), shape: v.shape, is_active: v.active, sort_order: table?.sort_order ?? 0 }, table?.id), {
    success: table ? "Table saved." : "Table added.", onSuccess: () => { refresh(); onClose(); },
  });
  const seats = Number(v.seats);
  const problems = { name: !v.name.trim() ? "Enter the table's name or number." : null, seats: !(Number.isInteger(seats) && seats >= 1 && seats <= 100) ? "Enter 1 to 100 seats." : null };
  const list = tried ? Object.values(problems).filter((p): p is string => !!p) : [];
  return (
    <Drawer open side="center" size="md" onClose={() => !save.busy && onClose()} title={table ? `Edit table ${table.name}` : "Add a table"}>
      <form noValidate className="space-y-4 p-4 sm:p-5" onSubmit={(e) => { e.preventDefault(); setTried(true); if (!Object.values(problems).some(Boolean)) void save.submit(); }}>
        <FormErrorSummary errors={list} error={save.error} />
        <FieldErrors errors={save.fieldErrors}>
          <fieldset disabled={save.busy} className="grid gap-3 sm:grid-cols-2">
            <Field label="Name or number" name="name" required error={tried ? problems.name : null}><Input autoFocus maxLength={30} value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} /></Field>
            <Field label="Seats" name="seats" required error={tried ? problems.seats : null}><Input inputMode="numeric" value={v.seats} onChange={(e) => setV({ ...v, seats: e.target.value })} /></Field>
            <Field label="Area" name="area_id">
              <Select value={v.area} onChange={(e) => setV({ ...v, area: e.target.value })}><option value="">No area</option>{areas.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</Select>
            </Field>
            <Field label="Shape" name="shape">
              <Select value={v.shape} onChange={(e) => setV({ ...v, shape: e.target.value as DiningTable["shape"] })}><option value="square">Square</option><option value="round">Round</option><option value="long">Long</option></Select>
            </Field>
            <div className="flex items-center justify-between rounded-lg border border-border px-3 py-2.5 sm:col-span-2"><span className="text-sm font-medium">In use</span><Toggle checked={v.active} onChange={(active) => setV({ ...v, active })} label="In use" /></div>
          </fieldset>
        </FieldErrors>
        <FormActions onCancel={onClose} busy={save.busy} submitLabel={table ? "Save" : "Add table"} />
      </form>
    </Drawer>
  );
}

function BulkTablesForm({ areas, onClose }: { areas: Area[]; onClose: () => void }) {
  const refresh = useHospitalityRefresh();
  const [v, setV] = useState({ prefix: "T", start: "1", end: "10", seats: "4", area: "" });
  const [tried, setTried] = useState(false);
  const save = useSubmit(() => hospitalityApi.addTables({ prefix: v.prefix.trim(), start: Number(v.start), end: Number(v.end), seats: Number(v.seats), area_id: v.area || null }), {
    success: (r) => `${r.added} tables added${r.skipped ? ` (${r.skipped} already existed)` : ""}.`, onSuccess: () => { refresh(); onClose(); },
  });
  const [a, b, s] = [Number(v.start), Number(v.end), Number(v.seats)];
  const problems = {
    end: !(Number.isInteger(a) && Number.isInteger(b) && a >= 0 && b >= a && b - a < 100) ? "Choose numbers from low to high, at most 100 tables." : null,
    seats: !(Number.isInteger(s) && s >= 1 && s <= 100) ? "Enter 1 to 100 seats." : null,
  };
  const list = tried ? Object.values(problems).filter((p): p is string => !!p) : [];
  return (
    <Drawer open side="center" size="lg" onClose={() => !save.busy && onClose()} title="Add tables" description={`Adds ${v.prefix}${v.start} to ${v.prefix}${v.end}. Names that already exist are skipped.`}>
      <form noValidate className="space-y-4 p-4 sm:p-5" onSubmit={(e) => { e.preventDefault(); setTried(true); if (!Object.values(problems).some(Boolean)) void save.submit(); }}>
        <FormErrorSummary errors={list} error={save.error} />
        <FieldErrors errors={save.fieldErrors}>
          <fieldset disabled={save.busy} className="grid gap-3 sm:grid-cols-3">
            <Field label="Name starts with" name="prefix" hint="Optional, e.g. T or Terrace "><Input maxLength={10} value={v.prefix} onChange={(e) => setV({ ...v, prefix: e.target.value })} /></Field>
            <Field label="From number" name="start"><Input inputMode="numeric" value={v.start} onChange={(e) => setV({ ...v, start: e.target.value })} /></Field>
            <Field label="To number" name="end" error={tried ? problems.end : null}><Input inputMode="numeric" value={v.end} onChange={(e) => setV({ ...v, end: e.target.value })} /></Field>
            <Field label="Seats each" name="seats" error={tried ? problems.seats : null}><Input inputMode="numeric" value={v.seats} onChange={(e) => setV({ ...v, seats: e.target.value })} /></Field>
            <Field label="Area" name="area_id" className="sm:col-span-2">
              <Select value={v.area} onChange={(e) => setV({ ...v, area: e.target.value })}><option value="">No area</option>{areas.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</Select>
            </Field>
          </fieldset>
        </FieldErrors>
        <FormActions onCancel={onClose} busy={save.busy} submitLabel="Add tables" />
      </form>
    </Drawer>
  );
}

function CategoryPicker({ value, onChange }: { value: string[]; onChange: (ids: string[]) => void }) {
  const categories = useCategories();
  const rows = (categories.data as { items?: { id: string; name: string }[] } | undefined)?.items ?? [];
  if (!rows.length) return <p className="text-[13px] text-muted">{categories.isLoading ? "Loading categories…" : "No categories yet. Add them in Products."}</p>;
  return (
    <div className="flex flex-wrap gap-1.5">
      {rows.map((c) => {
        const on = value.includes(c.id);
        return <button key={c.id} type="button" aria-pressed={on} onClick={() => onChange(on ? value.filter((x) => x !== c.id) : [...value, c.id])}
          className={cn("min-h-8 rounded-full border px-3 text-[12.5px] font-semibold", on ? "border-transparent bg-[var(--primary)] text-white" : "border-border text-muted hover:text-foreground")}>{c.name}</button>;
      })}
    </div>
  );
}

function StationsTab({ can }: { can: boolean }) {
  const setup = useHospitalitySetup();
  const [editing, setEditing] = useState<Station | "new" | null>(null);
  const rows = setup.data?.stations ?? [];
  const refresh = useHospitalityRefresh();
  const starter = useSubmit(() => hospitalityApi.starter(), {
    success: (r) => `Added ${r.stations.join(" and ")}: drink categories go to the bar, the rest to the kitchen. Check them below.`, onSuccess: () => refresh(),
  });
  const categories = useCategories();
  const catName = new Map(((categories.data as { items?: { id: string; name: string }[] } | undefined)?.items ?? []).map((c) => [c.id, c.name]));
  return (
    <div className="space-y-4">
      {can && <Button onClick={() => setEditing("new")}><Plus aria-hidden />Add a station</Button>}
      <FormErrorSummary error={starter.error} />
      <TableState loading={setup.isLoading} error={setup.error} onRetry={() => void setup.refetch()} empty={!setup.isLoading && rows.length === 0}
        title="No stations yet" hint="Add a Kitchen and a Bar, and choose which categories each prepares. Items with no station are handed over straight away."
        action={can ? <Button variant="outline" disabled={starter.busy} onClick={() => void starter.submit()}><Sparkles aria-hidden />Start with a Kitchen and a Bar</Button> : undefined} />
      {rows.length > 0 && (
        <TableWrap>
          <table>
            <thead><tr><th>Station</th><th>Type</th><th>Categories</th><th className="text-right">Late after</th><th>Status</th>{can && <th className="text-right"><span className="sr-only">Actions</span></th>}</tr></thead>
            <tbody>{rows.map((s) => (
              <tr key={s.id}>
                <td className="font-semibold">{s.name}</td><td>{s.kind === "bar" ? "Bar" : "Kitchen"}</td><td className="max-w-[320px] truncate">{s.category_ids.map((id) => catName.get(id) ?? "—").join(", ") || "—"}</td>
                <td className="text-right">{s.late_after_minutes} min</td><td>{s.is_active ? <Badge tone="success">On</Badge> : <Badge tone="neutral">Off</Badge>}</td>
                {can && <td className="text-right"><Button size="sm" variant="ghost" aria-label={`Edit ${s.name}`} onClick={() => setEditing(s)}><Pencil aria-hidden /></Button></td>}
              </tr>
            ))}</tbody>
          </table>
        </TableWrap>
      )}
      {editing && <StationForm station={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </div>
  );
}

function StationForm({ station, onClose }: { station: Station | null; onClose: () => void }) {
  const refresh = useHospitalityRefresh();
  const [v, setV] = useState({ name: station?.name ?? "", kind: station?.kind ?? "kitchen", cats: station?.category_ids ?? [], late: String(station?.late_after_minutes ?? 15), active: station?.is_active ?? true });
  const [tried, setTried] = useState(false);
  const save = useSubmit(() => hospitalityApi.saveStation({ name: v.name.trim(), kind: v.kind as Station["kind"], category_ids: v.cats, late_after_minutes: Number(v.late), sort_order: station?.sort_order ?? 0, is_active: v.active }, station?.id), {
    success: station ? "Station saved." : "Station added.", onSuccess: () => { refresh(); onClose(); },
  });
  const late = Number(v.late);
  const problems = { name: !v.name.trim() ? "Enter the station's name." : null, late: !(Number.isInteger(late) && late >= 1 && late <= 240) ? "Enter 1 to 240 minutes." : null };
  const list = tried ? Object.values(problems).filter((p): p is string => !!p) : [];
  return (
    <Drawer open side="center" size="lg" onClose={() => !save.busy && onClose()} title={station ? `Edit ${station.name}` : "Add a station"} description="Orders for the categories chosen here appear on this station's screen.">
      <form noValidate className="space-y-4 p-4 sm:p-5" onSubmit={(e) => { e.preventDefault(); setTried(true); if (!Object.values(problems).some(Boolean)) void save.submit(); }}>
        <FormErrorSummary errors={list} error={save.error} />
        <FieldErrors errors={save.fieldErrors}>
          <fieldset disabled={save.busy} className="grid gap-3 sm:grid-cols-3">
            <Field label="Name" name="name" required error={tried ? problems.name : null}><Input autoFocus maxLength={60} value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} /></Field>
            <Field label="Type" name="kind"><Select value={v.kind} onChange={(e) => setV({ ...v, kind: e.target.value as Station["kind"] })}><option value="kitchen">Kitchen</option><option value="bar">Bar</option></Select></Field>
            <Field label="Late after (minutes)" name="late_after_minutes" error={tried ? problems.late : null}><Input inputMode="numeric" value={v.late} onChange={(e) => setV({ ...v, late: e.target.value })} /></Field>
            <Field label="Categories it prepares" name="category_ids" className="sm:col-span-3" hint="A single item can also be sent to another station in the Menu tab.">
              <CategoryPicker value={v.cats} onChange={(cats) => setV({ ...v, cats })} />
            </Field>
            <div className="flex items-center justify-between rounded-lg border border-border px-3 py-2.5 sm:col-span-3"><span className="text-sm font-medium">Station in use</span><Toggle checked={v.active} onChange={(active) => setV({ ...v, active })} label="Station in use" /></div>
          </fieldset>
        </FieldErrors>
        <FormActions onCancel={onClose} busy={save.busy} submitLabel={station ? "Save" : "Add station"} />
      </form>
    </Drawer>
  );
}

function ChoicesTab({ can }: { can: boolean }) {
  const setup = useHospitalitySetup();
  const refresh = useHospitalityRefresh();
  const [editing, setEditing] = useState<ModifierGroup | "new" | null>(null);
  const remove = useSubmit((g: ModifierGroup) => hospitalityApi.deleteGroup(g.id), { success: "Choices removed.", onSuccess: () => refresh() });
  const rows = setup.data?.modifier_groups ?? [];
  return (
    <div className="space-y-4">
      {can && <Button onClick={() => setEditing("new")}><Plus aria-hidden />Add choices</Button>}
      <FormErrorSummary error={remove.error} />
      <TableState loading={setup.isLoading} error={setup.error} onRetry={() => void setup.refetch()} empty={!setup.isLoading && rows.length === 0}
        title="No choices yet" hint="For example Cooking (rare, medium, well done; pick 1) or Extras (cheese +500, egg +300; pick up to 3)." />
      {rows.length > 0 && (
        <ul className="grid gap-3 md:grid-cols-2">
          {rows.map((g) => (
            <li key={g.id} className="rounded-xl border border-border bg-card p-4">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="text-[14px] font-bold">{g.name} {!g.is_active && <Badge tone="neutral">Off</Badge>}</p>
                  <p className="text-[12px] text-muted">{g.min_choices ? "Required" : "Optional"} · up to {g.max_choices} · {g.product_ids.length} items, {g.category_ids.length} categories</p>
                </div>
                {can && <span className="flex gap-1">
                  <Button size="sm" variant="ghost" aria-label={`Edit ${g.name}`} onClick={() => setEditing(g)}><Pencil aria-hidden /></Button>
                  <Button size="sm" variant="ghost" aria-label={`Remove ${g.name}`} disabled={remove.busy} onClick={async () => {
                    if (await askConfirm({ title: `Remove ${g.name}?`, message: "Orders already taken keep the choices made.", confirmLabel: "Remove", danger: true })) void remove.submit(g);
                  }}><Trash2 aria-hidden /></Button>
                </span>}
              </div>
              <p className="mt-2 flex flex-wrap gap-1.5">{g.options.map((o) => <Badge key={o.id} tone="neutral">{o.name}{o.price > 0 ? ` +${money(o.price)}` : ""}</Badge>)}</p>
            </li>
          ))}
        </ul>
      )}
      {editing && <GroupForm group={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </div>
  );
}

function GroupForm({ group, onClose }: { group: ModifierGroup | null; onClose: () => void }) {
  const refresh = useHospitalityRefresh();
  const menu = useMenu();
  const [v, setV] = useState({ name: group?.name ?? "", min: String(group?.min_choices ?? 0), max: String(group?.max_choices ?? 1), cats: group?.category_ids ?? [], products: group?.product_ids ?? [], active: group?.is_active ?? true });
  const [options, setOptions] = useState(group?.options.map((o) => ({ name: o.name, price: String(o.price || ""), product_id: o.product_id, is_active: o.is_active })) ?? [{ name: "", price: "", product_id: null as string | null, is_active: true }]);
  const [tried, setTried] = useState(false);
  const save = useSubmit(() => hospitalityApi.saveGroup({
    name: v.name.trim(), min_choices: Number(v.min), max_choices: Number(v.max), category_ids: v.cats, product_ids: v.products, is_active: v.active,
    options: options.filter((o) => o.name.trim()).map((o) => ({ name: o.name.trim(), price: Number(o.price || 0), product_id: o.product_id, is_active: o.is_active })),
  }, group?.id), { success: group ? "Choices saved." : "Choices added.", onSuccess: () => { refresh(); onClose(); } });
  const [min, max] = [Number(v.min), Number(v.max)];
  const named = options.filter((o) => o.name.trim());
  const problems = {
    name: !v.name.trim() ? "Enter a name, e.g. Cooking or Extras." : null,
    max: !(Number.isInteger(min) && Number.isInteger(max) && min >= 0 && max >= 1 && min <= max) ? "The most must be at least 1 and not less than the least." : null,
    options: !named.length ? "Add at least one choice." : named.some((o) => !(Number(o.price || 0) >= 0)) ? "Prices must be 0 or more." : null,
    applies: !v.cats.length && !v.products.length ? "Choose the categories or items these choices are for." : null,
  };
  const list = tried ? Object.values(problems).filter((p): p is string => !!p) : [];
  const items = menu.data?.items ?? [];
  return (
    <Drawer open side="center" size="wide" onClose={() => !save.busy && onClose()} title={group ? `Edit ${group.name}` : "Add choices"} description="What guests choose for an item. A choice can cost extra, and can use a stocked product (extra cheese) so its stock moves when the bill is paid.">
      <form noValidate className="space-y-4 p-4 sm:p-5" onSubmit={(e) => { e.preventDefault(); setTried(true); if (!Object.values(problems).some(Boolean)) void save.submit(); }}>
        <FormErrorSummary errors={list} error={save.error} />
        <FieldErrors errors={save.fieldErrors}>
          <fieldset disabled={save.busy} className="grid gap-3 sm:grid-cols-3">
            <Field label="Name" name="name" required error={tried ? problems.name : null}><Input autoFocus maxLength={60} value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} /></Field>
            <Field label="Least to choose" name="min_choices" hint="0 = optional"><Input inputMode="numeric" value={v.min} onChange={(e) => setV({ ...v, min: e.target.value })} /></Field>
            <Field label="Most to choose" name="max_choices" error={tried ? problems.max : null}><Input inputMode="numeric" value={v.max} onChange={(e) => setV({ ...v, max: e.target.value })} /></Field>
            <Field label="Choices" name="options" className="sm:col-span-3" error={tried ? problems.options : null}>
              <ul className="space-y-2">
                {options.map((o, n) => (
                  <li key={n} className="grid grid-cols-[1fr_110px_1fr_auto] gap-2">
                    <Input aria-label={`Choice ${n + 1} name`} placeholder="e.g. Extra cheese" maxLength={60} value={o.name} onChange={(e) => setOptions(options.map((x, i) => (i === n ? { ...x, name: e.target.value } : x)))} />
                    <Input aria-label={`Choice ${n + 1} extra price`} placeholder="+ price" inputMode="decimal" value={o.price} onChange={(e) => setOptions(options.map((x, i) => (i === n ? { ...x, price: e.target.value } : x)))} />
                    <Select aria-label={`Choice ${n + 1} stocked product`} value={o.product_id ?? ""} onChange={(e) => setOptions(options.map((x, i) => (i === n ? { ...x, product_id: e.target.value || null } : x)))}>
                      <option value="">No stock used</option>{items.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                    </Select>
                    <Button type="button" variant="ghost" size="sm" aria-label={`Remove choice ${n + 1}`} disabled={options.length === 1} onClick={() => setOptions(options.filter((_, i) => i !== n))}><Trash2 aria-hidden /></Button>
                  </li>
                ))}
              </ul>
              <Button type="button" variant="outline" size="sm" className="mt-2" onClick={() => setOptions([...options, { name: "", price: "", product_id: null, is_active: true }])}><Plus aria-hidden />Add a choice</Button>
            </Field>
            <Field label="For these categories" name="category_ids" className="sm:col-span-3" error={tried ? problems.applies : null}>
              <CategoryPicker value={v.cats} onChange={(cats) => setV({ ...v, cats })} />
            </Field>
            <Field label="And these items" name="product_ids" className="sm:col-span-3">
              <div className="flex max-h-40 flex-wrap gap-1.5 overflow-y-auto">
                {items.map((p) => {
                  const on = v.products.includes(p.id);
                  return <button key={p.id} type="button" aria-pressed={on} onClick={() => setV({ ...v, products: on ? v.products.filter((x) => x !== p.id) : [...v.products, p.id] })}
                    className={cn("min-h-8 rounded-full border px-3 text-[12.5px] font-semibold", on ? "border-transparent bg-[var(--primary)] text-white" : "border-border text-muted hover:text-foreground")}>{p.name}</button>;
                })}
              </div>
            </Field>
            <div className="flex items-center justify-between rounded-lg border border-border px-3 py-2.5 sm:col-span-3"><span className="text-sm font-medium">Offered</span><Toggle checked={v.active} onChange={(active) => setV({ ...v, active })} label="Offered" /></div>
          </fieldset>
        </FieldErrors>
        <FormActions onCancel={onClose} busy={save.busy} submitLabel={group ? "Save" : "Add choices"} />
      </form>
    </Drawer>
  );
}

function MenuTab({ can }: { can: boolean }) {
  const menu = useMenu();
  const setup = useHospitalitySetup();
  const refresh = useHospitalityRefresh();
  const [search, setSearch] = useState("");
  const set = useSubmit(({ id, station, available }: { id: string; station: string | null; available: boolean }) => hospitalityApi.setMenuItem(id, { station_id: station, available }), {
    onSuccess: () => refresh(),
  });
  const term = search.trim().toLowerCase();
  const rows = (menu.data?.items ?? []).filter((i) => !term || i.name.toLowerCase().includes(term));
  const stations = setup.data?.stations ?? [];
  return (
    <div className="space-y-4">
      <p className="text-[13px] text-muted">Dishes and drinks come from Products (name, price, serving sizes, recipe). Here you choose where each is prepared and mark what is sold out today.</p>
      <Input aria-label="Search the menu" placeholder="Search the menu" className="max-w-xs" value={search} onChange={(e) => setSearch(e.target.value)} />
      <FormErrorSummary error={set.error} />
      <TableState loading={menu.isLoading} error={menu.error} onRetry={() => void menu.refetch()} empty={!menu.isLoading && rows.length === 0}
        title="No menu items" hint="Add products you sell in Products." />
      {rows.length > 0 && (
        <TableWrap>
          <table>
            <thead><tr><th>Item</th><th>Category</th><th className="text-right">Price</th><th>Prepared at</th><th>Available today</th></tr></thead>
            <tbody>{rows.map((i) => (
              <tr key={i.id}>
                <td className="font-semibold">{i.name}{i.sizes.length > 0 && <span className="block text-[12px] font-normal text-muted">{i.sizes.map((s) => s.name).join(", ")}</span>}</td>
                <td>{i.category ?? "—"}</td>
                <td className="text-right">{i.price != null ? money(i.price) : "—"}</td>
                <td>
                  <Select aria-label={`Station for ${i.name}`} className="w-auto" disabled={!can || set.busy} value={i.station_id ?? ""}
                    onChange={(e) => void set.submit({ id: i.id, station: e.target.value || null, available: i.available })}>
                    <option value="">{i.station_id ? "By its category" : "Handed over at once"}</option>
                    {stations.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                  </Select>
                </td>
                <td><Toggle checked={i.available} disabled={!can || set.busy} onChange={(available) => void set.submit({ id: i.id, station: i.station_id, available })} label={`${i.name} available`} /></td>
              </tr>
            ))}</tbody>
          </table>
        </TableWrap>
      )}
    </div>
  );
}
