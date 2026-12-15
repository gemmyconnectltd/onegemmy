"use client";
import { useMemo, useState } from "react";
import { AlertCircle, ChevronLeft, ChevronRight, Plus, Wrench } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FormFooter, Input, Select } from "@/components/ui/Form";
import { TableScroll } from "@/components/ui/TableScroll";
import { TableState } from "@/components/ui/TableState";
import { useAuth } from "@/lib/auth";
import { useAddDowntime, useRemoveDowntime, useSaveWorkCentre, useSchedule, useScheduleOrder, useUnscheduleOrder, useWorkCentres } from "@/lib/api/hooks";
import type { ApiScheduleCard, ApiWorkCentre } from "@/lib/api/manufacturing";
import { toast } from "@/lib/feedback";
import { WorkflowOff, errorText, qty, useMfgFlags } from "@/components/manufacturing/workflow";

const DAY = 86_400_000;
const WEEKDAYS = [["1", "Mon"], ["2", "Tue"], ["3", "Wed"], ["4", "Thu"], ["5", "Fri"], ["6", "Sat"], ["7", "Sun"]];
const mondayOf = (d: Date) => { const x = new Date(d); x.setHours(0, 0, 0, 0); x.setDate(x.getDate() - ((x.getDay() + 6) % 7)); return x; };
const time = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
const local = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
const EMPTY_CENTRE = { code: "", name: "", kind: "line", capacity_per_hour: "", max_parallel: "1", hours_per_day: "8", working_days: "1,2,3,4,5,6", cost_rate_per_hour: "" };

/** Work orders planned on lines, machines and teams, a week at a time, with maintenance windows. The server refuses overlaps beyond a
 *  work centre's capacity and anything during its downtime. */
export default function SchedulePage() {
  const { on, loading } = useMfgFlags();
  const { hasPermission } = useAuth();
  const enabled = on("scheduling");
  const [weekStart, setWeekStart] = useState(() => mondayOf(new Date()));
  const start = weekStart.toISOString();
  const end = new Date(weekStart.getTime() + 7 * DAY).toISOString();
  const q = useSchedule(start, end, { enabled });
  const centresQ = useWorkCentres(false, { enabled });
  const schedule = useScheduleOrder();
  const unschedule = useUnscheduleOrder();
  const saveCentre = useSaveWorkCentre();
  const addDowntime = useAddDowntime();
  const removeDowntime = useRemoveDowntime();
  const [placing, setPlacing] = useState<ApiScheduleCard | null>(null);
  const [placeForm, setPlaceForm] = useState({ work_centre_id: "", start: "", end: "", crew: "" });
  const [centreEdit, setCentreEdit] = useState<ApiWorkCentre | "new" | null>(null);
  const [centreForm, setCentreForm] = useState(EMPTY_CENTRE);
  const [downtimeFor, setDowntimeFor] = useState<ApiWorkCentre | null>(null);
  const [downForm, setDownForm] = useState({ start: "", end: "", kind: "maintenance", reason: "" });
  const [error, setError] = useState<string | null>(null);
  const days = useMemo(() => Array.from({ length: 7 }, (_, i) => new Date(weekStart.getTime() + i * DAY)), [weekStart]);

  if (!loading && !enabled) {
    return <WorkflowOff name="Scheduling and work centres" help="Plan work orders on lines, machines and teams with capacity, shifts and conflict checks." />;
  }
  const canPlan = hasPermission("work_orders:update");
  const canSetUp = hasPermission("routing:create") || hasPermission("routing:update");
  const board = q.data;

  const openPlace = (o: ApiScheduleCard) => {
    setError(null);
    const first = board?.centres[0]?.id ?? "";
    const startAt = o.planned_start_at ? new Date(o.planned_start_at) : new Date(weekStart.getTime() + 8 * 3_600_000);
    setPlaceForm({ work_centre_id: first, start: local(startAt), end: o.planned_end_at ? local(new Date(o.planned_end_at)) : "", crew: o.crew_size ? String(o.crew_size) : "" });
    setPlacing(o);
  };
  const submitPlace = (e: React.FormEvent) => {
    e.preventDefault();
    if (!placing) return;
    setError(null);
    schedule.mutate({ id: placing.id, data: { work_centre_id: placeForm.work_centre_id, planned_start_at: new Date(placeForm.start).toISOString(),
      planned_end_at: placeForm.end ? new Date(placeForm.end).toISOString() : null, crew_size: placeForm.crew ? Number(placeForm.crew) : null } }, {
      onSuccess: () => { toast(`${placing.order_number} scheduled`, "success"); setPlacing(null); },
      onError: (err) => setError(errorText(err, "Couldn't schedule the work order")),
    });
  };
  const openCentre = (c: ApiWorkCentre | "new") => {
    setError(null);
    setCentreForm(c === "new" ? EMPTY_CENTRE : { code: c.code, name: c.name, kind: c.kind, capacity_per_hour: c.capacity_per_hour ? String(Number(c.capacity_per_hour)) : "",
      max_parallel: String(c.max_parallel), hours_per_day: String(Number(c.hours_per_day)), working_days: c.working_days,
      cost_rate_per_hour: c.cost_rate_per_hour ? String(Number(c.cost_rate_per_hour)) : "" });
    setCentreEdit(c);
  };
  const submitCentre = (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const f = centreForm;
    saveCentre.mutate({ id: centreEdit === "new" ? undefined : centreEdit?.id, data: { code: f.code.trim(), name: f.name.trim(), kind: f.kind,
      capacity_per_hour: f.capacity_per_hour ? Number(f.capacity_per_hour) : null, max_parallel: Number(f.max_parallel) || 1,
      hours_per_day: Number(f.hours_per_day) || 8, working_days: f.working_days, cost_rate_per_hour: f.cost_rate_per_hour ? Number(f.cost_rate_per_hour) : null } }, {
      onSuccess: () => { toast("Work centre saved", "success"); setCentreEdit(null); },
      onError: (err) => setError(errorText(err, "Couldn't save the work centre")),
    });
  };
  const submitDowntime = (e: React.FormEvent) => {
    e.preventDefault();
    if (!downtimeFor) return;
    setError(null);
    addDowntime.mutate({ centreId: downtimeFor.id, data: { starts_at: new Date(downForm.start).toISOString(), ends_at: new Date(downForm.end).toISOString(),
      kind: downForm.kind, reason: downForm.reason.trim() || null } }, {
      onSuccess: () => { toast("Downtime added", "success"); setDowntimeFor(null); },
      onError: (err) => setError(errorText(err, "Couldn't add the downtime")),
    });
  };
  const toggleDay = (d: string) => setCentreForm((f) => {
    const set = new Set(f.working_days.split(",").filter(Boolean));
    if (set.has(d)) set.delete(d); else set.add(d);
    return { ...f, working_days: [...set].sort().join(",") };
  });
  const errorBox = error && <p role="alert" className="flex items-center gap-2 text-sm text-red-600"><AlertCircle size={14} aria-hidden /> {error}</p>;

  return (
    <div className="space-y-6">
      <div className="pesaa-responsive-toolbar flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="pesaa-page-title text-foreground">Production schedule</h1>
          <p className="mt-0.5 text-sm text-muted">Week of {weekStart.toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" })}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="secondary" size="sm" aria-label="Previous week" onClick={() => setWeekStart(new Date(weekStart.getTime() - 7 * DAY))}><ChevronLeft size={15} aria-hidden /></Button>
          <Button variant="secondary" size="sm" onClick={() => setWeekStart(mondayOf(new Date()))}>This week</Button>
          <Button variant="secondary" size="sm" aria-label="Next week" onClick={() => setWeekStart(new Date(weekStart.getTime() + 7 * DAY))}><ChevronRight size={15} aria-hidden /></Button>
          {canSetUp && <Button size="sm" onClick={() => openCentre("new")}><Plus size={14} aria-hidden /> Work centre</Button>}
        </div>
      </div>

      <div className="overflow-hidden rounded-xl border border-border bg-card">
        {q.isLoading || (q.isError && !board) ? (
          <TableState loading={q.isLoading} error={q.isError ? q.error : undefined} onRetry={() => void q.refetch()} />
        ) : !board?.centres.length ? (
          <TableState empty title="No work centres yet" hint="Add your lines, machines or teams to plan work orders on them." />
        ) : (
          <TableScroll label="Schedule"><table className="w-full min-w-[960px] table-fixed">
            <thead><tr className="text-left">
              <th className="w-44 px-3 py-3">Work centre</th>
              {days.map((d) => <th key={d.toISOString()} className="px-2 py-3">{d.toLocaleDateString(undefined, { weekday: "short", day: "numeric" })}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-border">
              {board.centres.map((c) => (
                <tr key={c.id} className="align-top">
                  <td className="px-3 py-3 text-sm">
                    <p className="font-semibold text-foreground">{c.name}</p>
                    <p className="text-xs text-muted">{c.capacity_per_hour ? `${qty(c.capacity_per_hour)}/h · ` : ""}{c.max_parallel} at once</p>
                    {canSetUp && (
                      <div className="mt-1 flex flex-wrap gap-1">
                        <Button size="sm" variant="ghost" onClick={() => openCentre(centresQ.data?.find((x) => x.id === c.id) ?? c)}>Edit</Button>
                        <Button size="sm" variant="ghost" onClick={() => { setError(null); setDownForm({ start: "", end: "", kind: "maintenance", reason: "" }); setDowntimeFor(c); }}>
                          <Wrench size={12} aria-hidden /> Downtime
                        </Button>
                      </div>
                    )}
                  </td>
                  {days.map((d) => {
                    const dayEnd = d.getTime() + DAY;
                    const cards = c.orders.filter((o) => o.planned_start_at && o.planned_end_at && new Date(o.planned_start_at).getTime() < dayEnd && new Date(o.planned_end_at).getTime() > d.getTime());
                    const downs = c.downtimes.filter((x) => new Date(x.starts_at).getTime() < dayEnd && new Date(x.ends_at).getTime() > d.getTime());
                    return (
                      <td key={d.toISOString()} className="space-y-1 px-2 py-2">
                        {downs.map((x) => (
                          <div key={x.id} className="rounded-lg border border-border bg-surface px-2 py-1 text-xs text-muted">
                            {x.kind} {time(x.starts_at)}–{time(x.ends_at)}
                            {canSetUp && <button className="ml-1 underline" onClick={() => removeDowntime.mutate(x.id)}>remove</button>}
                          </div>
                        ))}
                        {cards.map((o) => (
                          <button key={o.id} onClick={() => canPlan && openPlace(o)}
                            className={`block w-full rounded-lg border px-2 py-1 text-left text-xs ${o.late ? "border-red-300 bg-red-50" : "border-border bg-surface"} hover:border-accent`}>
                            <span className="font-mono font-semibold text-foreground">{o.order_number}</span>
                            <span className="block truncate text-muted">{o.product_name} · {qty(o.quantity)}</span>
                            <span className="block text-muted">{time(o.planned_start_at!)}–{time(o.planned_end_at!)}</span>
                          </button>
                        ))}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table></TableScroll>
        )}
      </div>

      {board && board.unscheduled.length > 0 && (
        <section className="rounded-xl border border-border bg-card">
          <h2 className="pesaa-card-title border-b border-border px-4 py-3 text-foreground">Not scheduled yet</h2>
          <ul className="divide-y divide-border">
            {board.unscheduled.map((o) => (
              <li key={o.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-sm">
                <span><span className="font-mono font-semibold">{o.order_number}</span> · {o.product_name} · {qty(o.quantity)}{o.scheduled_date ? ` · due ${o.scheduled_date}` : ""}</span>
                {canPlan && <Button size="sm" variant="secondary" onClick={() => openPlace(o)}>Schedule</Button>}
              </li>
            ))}
          </ul>
        </section>
      )}

      <Drawer open={!!placing} onClose={() => setPlacing(null)} side="center" size="lg" title={placing ? `Schedule ${placing.order_number}` : "Schedule"}
        description="Leave the end empty to work it out from the work centre's capacity.">
        {placing && (
          <form onSubmit={submitPlace} className="space-y-4 p-5">
            <Field label="Work centre" required>
              <Select required value={placeForm.work_centre_id} onChange={(e) => setPlaceForm((f) => ({ ...f, work_centre_id: e.target.value }))}>
                {(board?.centres ?? []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </Select>
            </Field>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field label="Start" required><Input type="datetime-local" required value={placeForm.start} onChange={(e) => setPlaceForm((f) => ({ ...f, start: e.target.value }))} /></Field>
              <Field label="End"><Input type="datetime-local" value={placeForm.end} onChange={(e) => setPlaceForm((f) => ({ ...f, end: e.target.value }))} /></Field>
              <Field label="Crew (people)"><Input type="number" min={1} value={placeForm.crew} onChange={(e) => setPlaceForm((f) => ({ ...f, crew: e.target.value }))} /></Field>
            </div>
            {errorBox}
            <div className="flex flex-wrap items-center justify-between gap-2">
              {placing.planned_start_at && (
                <Button type="button" variant="ghost" onClick={() => unschedule.mutate(placing.id, { onSuccess: () => setPlacing(null) })}>Take off the schedule</Button>
              )}
              <div className="ml-auto min-w-56 flex-1"><FormFooter submitLabel="Schedule" busy={schedule.isPending} onCancel={() => setPlacing(null)} disabled={!placeForm.start || !placeForm.work_centre_id} /></div>
            </div>
          </form>
        )}
      </Drawer>

      <Drawer open={!!centreEdit} onClose={() => setCentreEdit(null)} side="center" size="lg" title={centreEdit === "new" ? "New work centre" : "Edit work centre"}>
        <form onSubmit={submitCentre} className="space-y-4 p-5">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field label="Code" required><Input required maxLength={30} value={centreForm.code} onChange={(e) => setCentreForm((f) => ({ ...f, code: e.target.value }))} /></Field>
            <Field label="Name" required><Input required maxLength={120} value={centreForm.name} onChange={(e) => setCentreForm((f) => ({ ...f, name: e.target.value }))} /></Field>
            <Field label="Kind">
              <Select value={centreForm.kind} onChange={(e) => setCentreForm((f) => ({ ...f, kind: e.target.value }))}>
                <option value="line">Production line</option><option value="machine">Machine</option><option value="workstation">Workstation</option><option value="team">Team</option>
              </Select>
            </Field>
            <Field label="Capacity (units an hour)" hint="Empty: give each work order's end yourself"><Input type="number" min={0} step="any" value={centreForm.capacity_per_hour}
              onChange={(e) => setCentreForm((f) => ({ ...f, capacity_per_hour: e.target.value }))} /></Field>
            <Field label="Work orders at once"><Input type="number" min={1} value={centreForm.max_parallel} onChange={(e) => setCentreForm((f) => ({ ...f, max_parallel: e.target.value }))} /></Field>
            <Field label="Hours a day"><Input type="number" min={1} max={24} step="any" value={centreForm.hours_per_day} onChange={(e) => setCentreForm((f) => ({ ...f, hours_per_day: e.target.value }))} /></Field>
            <Field label="Cost per hour" hint="For machine costing reports (optional)"><Input type="number" min={0} step="any" value={centreForm.cost_rate_per_hour}
              onChange={(e) => setCentreForm((f) => ({ ...f, cost_rate_per_hour: e.target.value }))} /></Field>
          </div>
          <fieldset>
            <legend className="mb-2 text-[13px] font-medium text-foreground">Working days</legend>
            <div className="flex flex-wrap gap-2">
              {WEEKDAYS.map(([d, label]) => (
                <label key={d} className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={centreForm.working_days.split(",").includes(d)} onChange={() => toggleDay(d)} /> {label}</label>
              ))}
            </div>
          </fieldset>
          {errorBox}
          <FormFooter submitLabel="Save work centre" busy={saveCentre.isPending} onCancel={() => setCentreEdit(null)} disabled={!centreForm.code.trim() || !centreForm.name.trim()} />
        </form>
      </Drawer>

      <Drawer open={!!downtimeFor} onClose={() => setDowntimeFor(null)} side="center" size="md" title={downtimeFor ? `Downtime on ${downtimeFor.name}` : "Downtime"}
        description="Nothing can be scheduled on the work centre during it.">
        <form onSubmit={submitDowntime} className="space-y-4 p-5">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field label="From" required><Input type="datetime-local" required value={downForm.start} onChange={(e) => setDownForm((f) => ({ ...f, start: e.target.value }))} /></Field>
            <Field label="To" required><Input type="datetime-local" required value={downForm.end} onChange={(e) => setDownForm((f) => ({ ...f, end: e.target.value }))} /></Field>
            <Field label="Kind">
              <Select value={downForm.kind} onChange={(e) => setDownForm((f) => ({ ...f, kind: e.target.value }))}>
                <option value="maintenance">Maintenance</option><option value="breakdown">Breakdown</option><option value="holiday">Holiday</option>
              </Select>
            </Field>
            <Field label="Reason"><Input maxLength={500} value={downForm.reason} onChange={(e) => setDownForm((f) => ({ ...f, reason: e.target.value }))} /></Field>
          </div>
          {errorBox}
          <FormFooter submitLabel="Add downtime" busy={addDowntime.isPending} onCancel={() => setDowntimeFor(null)} disabled={!downForm.start || !downForm.end} />
        </form>
      </Drawer>
    </div>
  );
}
