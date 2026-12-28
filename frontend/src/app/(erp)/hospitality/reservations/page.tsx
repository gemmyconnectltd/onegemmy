"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Armchair, CalendarPlus, ChevronLeft, ChevronRight, Hourglass, Pencil, UserPlus } from "lucide-react";
import { Badge, HospitalityHeader } from "@/components/hospitality/shared";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { Field, FieldErrors, Input, Select } from "@/components/ui/Form";
import { FormActions, FormErrorSummary } from "@/components/ui/FormKit";
import { TableWrap } from "@/components/ui/Table";
import { TableState } from "@/components/ui/TableState";
import { fmtDate, fmtTime, fromBusinessInput, toBusinessInput } from "@/lib/date";
import {
  addDays, dayRange, hospitalityApi, todayISO, useFloor, useHospitalityRefresh, useHospitalitySetup, useReservations,
  type Reservation, type ReservationStatus,
} from "@/lib/api/hospitality";
import { askConfirm } from "@/lib/feedback";
import { useSubmit } from "@/lib/useSubmit";

const STATUS: Record<ReservationStatus, { label: string; tone: "neutral" | "warning" | "success" | "error" }> = {
  booked: { label: "Booked", tone: "neutral" }, waiting: { label: "Waiting", tone: "warning" }, seated: { label: "Seated", tone: "success" },
  cancelled: { label: "Cancelled", tone: "neutral" }, no_show: { label: "No-show", tone: "error" },
};


/** Table bookings for a day and the walk-in waiting list. Seating a party opens their order on the table. */
export default function ReservationsPage() {
  const [day, setDay] = useState(todayISO());
  const list = useReservations(dayRange(day));
  const [editing, setEditing] = useState<Reservation | "booking" | "waiting" | null>(null);
  const [seating, setSeating] = useState<Reservation | null>(null);
  const refresh = useHospitalityRefresh();
  const finish = useSubmit(({ r, status }: { r: Reservation; status: "cancelled" | "no_show" }) => hospitalityApi.reservationStatus(r.id, status), {
    success: (r) => (r.status === "cancelled" ? `Booking for ${r.name} cancelled.` : `${r.name} marked as a no-show.`), onSuccess: () => refresh(),
  });
  const rows = list.data?.items ?? [];
  const waiting = rows.filter((r) => r.status === "waiting");
  const bookings = rows.filter((r) => r.status !== "waiting");
  const close = async (r: Reservation, status: "cancelled" | "no_show") => {
    const ok = await askConfirm(status === "cancelled"
      ? { title: `Cancel the booking for ${r.name}?`, message: "The table is free again for that time.", confirmLabel: "Cancel booking", danger: true }
      : { title: `Mark ${r.name} as a no-show?`, message: "The table is free again for that time.", confirmLabel: "No-show", danger: true });
    if (ok) void finish.submit({ r, status });
  };
  const actions = (r: Reservation) => (r.status === "booked" || r.status === "waiting") && (
    <div className="flex flex-wrap justify-end gap-1.5">
      <Button size="sm" onClick={() => setSeating(r)}><Armchair aria-hidden />Seat</Button>
      <Button size="sm" variant="ghost" aria-label={`Edit the booking for ${r.name}`} onClick={() => setEditing(r)}><Pencil aria-hidden /></Button>
      {r.status === "booked" && <Button size="sm" variant="ghost" disabled={finish.busy} onClick={() => void close(r, "no_show")}>No-show</Button>}
      <Button size="sm" variant="ghost" disabled={finish.busy} onClick={() => void close(r, "cancelled")}>Cancel</Button>
    </div>
  );
  return (
    <>
      <HospitalityHeader title="Reservations" description="Book tables ahead and keep a waiting list for walk-ins. Seating a party opens their order on the table.">
        <Button variant="outline" onClick={() => setEditing("waiting")}><UserPlus aria-hidden />Add to waiting list</Button>
        <Button onClick={() => setEditing("booking")}><CalendarPlus aria-hidden />New booking</Button>
      </HospitalityHeader>
      <FormErrorSummary error={finish.error} />

      <section aria-labelledby="waiting-heading" className="mb-6">
        <h2 id="waiting-heading" className="mb-2 flex items-center gap-2 text-[14px] font-bold"><Hourglass size={15} aria-hidden />Waiting list ({waiting.length})</h2>
        {waiting.length === 0 ? <p className="rounded-xl border border-dashed border-border px-4 py-4 text-center text-[13px] text-muted">Nobody is waiting.</p> : (
          <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {waiting.map((r) => (
              <li key={r.id} className="flex items-center justify-between gap-3 rounded-xl border border-border bg-card px-3 py-2.5">
                <div className="min-w-0">
                  <p className="truncate text-[14px] font-semibold">{r.name} <span className="font-normal text-muted">· {r.guests} guests</span></p>
                  <p className="text-[12px] text-muted">Waiting since {fmtTime(r.created_at)}{r.phone ? ` · ${r.phone}` : ""}</p>
                </div>
                {actions(r)}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="bookings-heading">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h2 id="bookings-heading" className="text-[14px] font-bold">Bookings</h2>
          <div className="flex items-center gap-1.5">
            <Button size="sm" variant="ghost" aria-label="Previous day" onClick={() => setDay(addDays(day, -1))}><ChevronLeft aria-hidden /></Button>
            <Input type="date" aria-label="Day" className="w-auto" value={day} onChange={(e) => e.target.value && setDay(e.target.value)} />
            <Button size="sm" variant="ghost" aria-label="Next day" onClick={() => setDay(addDays(day, 1))}><ChevronRight aria-hidden /></Button>
            {day !== todayISO() && <Button size="sm" variant="ghost" onClick={() => setDay(todayISO())}>Today</Button>}
          </div>
        </div>
        <TableState loading={list.isLoading} error={list.error} onRetry={() => void list.refetch()} empty={!list.isLoading && bookings.length === 0}
          title={`No bookings for ${fmtDate(day)}`} hint="Use New booking when a guest calls or writes." />
        {bookings.length > 0 && (
          <TableWrap>
            <table>
              <thead><tr><th>Time</th><th>Name</th><th className="text-right">Guests</th><th>Table</th><th>Phone</th><th>Status</th><th className="text-right"><span className="sr-only">Actions</span></th></tr></thead>
              <tbody>{bookings.map((r) => (
                <tr key={r.id}>
                  <td className="whitespace-nowrap font-semibold tabular-nums">{fmtTime(r.starts_at)}</td>
                  <td><span className="font-semibold">{r.name}</span>{r.notes && <span className="block text-[12px] text-muted">{r.notes}</span>}</td>
                  <td className="text-right tabular-nums">{r.guests}</td>
                  <td>{r.table ?? <span className="text-muted">Any</span>}</td>
                  <td className="text-[13px]">{r.phone ?? "—"}</td>
                  <td><Badge tone={STATUS[r.status].tone}>{STATUS[r.status].label}</Badge></td>
                  <td className="text-right">{actions(r)}</td>
                </tr>
              ))}</tbody>
            </table>
          </TableWrap>
        )}
      </section>

      {editing && <ReservationForm day={day} reservation={typeof editing === "string" ? null : editing} waitingList={editing === "waiting" || (typeof editing !== "string" && editing.status === "waiting")} onClose={() => setEditing(null)} />}
      {seating && <SeatDialog reservation={seating} onClose={() => setSeating(null)} />}
    </>
  );
}

/** A booking's moment as the day and time on the business's clock. */
const localTime = (iso: string | null) => {
  const v = toBusinessInput(iso);
  return { date: v.slice(0, 10), time: v.slice(11, 16) };
};

function ReservationForm({ reservation, day, waitingList, onClose }: { reservation: Reservation | null; day: string; waitingList: boolean; onClose: () => void }) {
  const refresh = useHospitalityRefresh();
  const setup = useHospitalitySetup();
  const at = localTime(reservation?.starts_at ?? null);
  const [v, setV] = useState({
    name: reservation?.name ?? "", phone: reservation?.phone ?? "", guests: String(reservation?.guests ?? 2), date: at.date || day, time: at.time || "19:00",
    duration: String(reservation?.duration_minutes ?? 90), table: reservation?.table_id ?? "", notes: reservation?.notes ?? "",
  });
  const [tried, setTried] = useState(false);
  const save = useSubmit(() => hospitalityApi.saveReservation({
    name: v.name.trim(), phone: v.phone.trim() || null, guests: Number(v.guests), duration_minutes: Number(v.duration), table_id: v.table || null, notes: v.notes.trim() || null,
    starts_at: waitingList ? null : fromBusinessInput(`${v.date}T${v.time}`),
  }, reservation?.id), {
    success: (r) => (r.status === "waiting" ? `${r.name} added to the waiting list.` : reservation ? "Booking saved." : `Booked for ${r.name} at ${fmtTime(r.starts_at)}.`),
    onSuccess: () => { refresh(); onClose(); },
  });
  const guests = Number(v.guests);
  const problems = {
    name: !v.name.trim() ? "Enter the guest's name." : null,
    guests: !(Number.isInteger(guests) && guests >= 1 && guests <= 500) ? "Enter 1 to 500 guests." : null,
    date: !waitingList && !v.date ? "Choose the day." : null,
    time: !waitingList && !/^\d{2}:\d{2}$/.test(v.time) ? "Choose the time." : null,
  };
  const list = tried ? Object.values(problems).filter((p): p is string => !!p) : [];
  const tables = (setup.data?.tables ?? []).filter((t) => t.is_active);
  return (
    <Drawer open side="center" size="md" onClose={() => !save.busy && onClose()}
      title={reservation ? `Edit: ${reservation.name}` : waitingList ? "Add to the waiting list" : "New booking"}
      description={waitingList ? "A walk-in waiting for a table. Seat them when one is free." : "Two bookings can't overlap on the same table."}>
      <form noValidate className="space-y-4 p-4 sm:p-5" onSubmit={(e) => { e.preventDefault(); setTried(true); if (!Object.values(problems).some(Boolean)) void save.submit(); }}>
        <FormErrorSummary errors={list} error={save.error} />
        <FieldErrors errors={save.fieldErrors}>
          <fieldset disabled={save.busy} className="grid gap-3 sm:grid-cols-2">
            <Field label="Name" name="name" required error={tried ? problems.name : null}><Input autoFocus maxLength={80} value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} /></Field>
            <Field label="Phone" name="phone" hint="Optional"><Input type="tel" maxLength={30} value={v.phone} onChange={(e) => setV({ ...v, phone: e.target.value })} /></Field>
            <Field label="Guests" name="guests" required error={tried ? problems.guests : null}><Input inputMode="numeric" value={v.guests} onChange={(e) => setV({ ...v, guests: e.target.value })} /></Field>
            <Field label="Table" name="table_id" hint={waitingList ? "Optional" : "Optional: leave as Any to choose when they arrive"}>
              <Select value={v.table} onChange={(e) => setV({ ...v, table: e.target.value })}>
                <option value="">Any</option>{tables.map((t) => <option key={t.id} value={t.id}>{t.name} ({t.seats} seats)</option>)}
              </Select>
            </Field>
            {!waitingList && <>
              <Field label="Day" name="starts_at" required error={tried ? problems.date : null}><Input type="date" value={v.date} onChange={(e) => setV({ ...v, date: e.target.value })} /></Field>
              <Field label="Time" name="time" required error={tried ? problems.time : null}><Input type="time" step={900} value={v.time} onChange={(e) => setV({ ...v, time: e.target.value })} /></Field>
              <Field label="Stays about" name="duration_minutes">
                <Select value={v.duration} onChange={(e) => setV({ ...v, duration: e.target.value })}>
                  {([[60, "1 hour"], [90, "1½ hours"], [120, "2 hours"], [150, "2½ hours"], [180, "3 hours"], [240, "4 hours"]] as const).map(([m, label]) => <option key={m} value={m}>{label}</option>)}
                </Select>
              </Field>
            </>}
            <Field label="Notes" name="notes" hint="Optional, e.g. birthday, high chair" className={waitingList ? "sm:col-span-2" : ""}>
              <Input maxLength={500} value={v.notes} onChange={(e) => setV({ ...v, notes: e.target.value })} />
            </Field>
          </fieldset>
        </FieldErrors>
        <FormActions onCancel={onClose} busy={save.busy} submitLabel={reservation ? "Save" : waitingList ? "Add to the list" : "Book"} />
      </form>
    </Drawer>
  );
}

function SeatDialog({ reservation, onClose }: { reservation: Reservation; onClose: () => void }) {
  const router = useRouter();
  const refresh = useHospitalityRefresh();
  const floor = useFloor();
  const free = (floor.data?.tables ?? []).filter((t) => t.status === "available" || t.id === reservation.table_id);
  const [table, setTable] = useState(reservation.table_id ?? "");
  const [tried, setTried] = useState(false);
  const seat = useSubmit(() => hospitalityApi.seat(reservation.id, table || null), {
    success: (o) => `${reservation.name} seated at ${o.table}.`, onSuccess: (o) => { refresh(); router.push(`/hospitality/orders/${o.id}`); },
  });
  const problem = !table ? "Choose a table." : null;
  return (
    <Drawer open side="center" size="sm" onClose={() => !seat.busy && onClose()} title={`Seat ${reservation.name}`} description={`${reservation.guests} guests. Their order opens on the table.`}>
      <form noValidate className="space-y-4 p-4 sm:p-5" onSubmit={(e) => { e.preventDefault(); setTried(true); if (!problem) void seat.submit(); }}>
        <FormErrorSummary errors={tried && problem ? [problem] : []} error={seat.error} />
        <FieldErrors errors={seat.fieldErrors}>
          <Field label="Table" name="table_id" required error={tried ? problem : null}>
            <Select value={table} disabled={seat.busy} onChange={(e) => setTable(e.target.value)}>
              <option value="">{floor.isLoading ? "Loading tables…" : free.length ? "Choose a free table" : "No table is free"}</option>
              {free.map((t) => <option key={t.id} value={t.id}>{t.name} ({t.seats} seats){t.seats < reservation.guests ? " · too small" : ""}</option>)}
            </Select>
          </Field>
        </FieldErrors>
        <FormActions onCancel={onClose} busy={seat.busy} submitLabel="Seat and open order" />
      </form>
    </Drawer>
  );
}
