"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { businessDay, fromBusinessInput } from "@/lib/date";
import { qs, request } from "./client";
import type { SingleResponse } from "./types";

/** Hospitality (backend modules/hospitality): tables, kitchen and bar stations, choices, open orders and the kitchen display.
 *  A paid bill becomes an ordinary sale: stock, recipes, payments and accounting move there, once, when it is paid. */

export type Channel = "dine_in" | "takeaway" | "counter" | "bar_tab" | "delivery";
export type ItemStatus = "new" | "sent" | "preparing" | "ready" | "served" | "cancelled";
export type TableStatus = "available" | "occupied" | "cleaning" | "unavailable";

export interface Area { id: string; name: string; branch_id: string; sort_order: number; is_active: boolean }
export interface DiningTable {
  id: string; name: string; branch_id: string; area_id: string | null; seats: number; shape: "square" | "round" | "long";
  sort_order: number; hold: "cleaning" | "unavailable" | null; is_active: boolean;
}
export interface Station { id: string; name: string; kind: "kitchen" | "bar"; category_ids: string[]; late_after_minutes: number; sort_order: number; is_active: boolean }
export interface ModifierOption { id: string; name: string; price: number; product_id: string | null; is_active: boolean }
export interface ModifierGroup {
  id: string; name: string; min_choices: number; max_choices: number; product_ids: string[]; category_ids: string[]; is_active: boolean;
  options: ModifierOption[];
}
export interface Setup { areas: Area[]; tables: DiningTable[]; stations: Station[]; modifier_groups: ModifierGroup[] }

export interface MenuItem {
  id: string; name: string; description: string | null; image_url: string | null; category_id: string | null; category: string | null;
  price: number | null; available: boolean; station_id: string | null; station: string | null; station_kind: "kitchen" | "bar" | null;
  sizes: { id: string; name: string; price: number | null }[]; variants: { id: string; name: string; price: number | null }[];
  modifier_group_ids: string[];
}
export interface Menu { items: MenuItem[]; modifier_groups: ModifierGroup[]; stations: Station[]; categories: string[] }

export interface OrderItem {
  id: string; product_id: string | null; name: string; size_name: string | null; quantity: number; paid_quantity: number; unit_price: number;
  modifiers: { option_id: string; group: string; name: string; price: number; product_id: string | null }[]; notes: string | null;
  variant_id?: string | null; packaging_id?: string | null;
  status: ItemStatus; station_id: string | null; station: string | null; line_total: number; sent_at: string | null; ready_at: string | null;
  served_at: string | null; cancel_reason: string | null;
}
export interface Order {
  id: string; number: number; channel: Channel; channel_label: string; status: "open" | "closed" | "cancelled"; branch_id: string;
  table_id: string | null; table: string | null; name: string | null; guests: number | null; waiter_id: string | null; waiter: string | null;
  customer_id: string | null; notes: string | null; opened_at: string; closed_at: string | null; bill_printed_at: string | null;
  total: number; paid: number; due: number; counts: Record<"new" | "sent" | "preparing" | "ready" | "served", number>;
  items: OrderItem[]; payments?: { id: string; sales_order_id: string | null; sale_number: string | null; total: number; created_at: string }[];
}
export type OrderSummary = Omit<Order, "items" | "payments">;
export interface FloorTable extends DiningTable {
  status: TableStatus;
  order: Pick<Order, "id" | "number" | "guests" | "waiter" | "opened_at" | "total" | "due" | "counts"> | null;
  /** The next booking on this table within three hours. */
  reservation: { id: string; name: string; guests: number; starts_at: string } | null;
}
export interface Floor { areas: Area[]; tables: FloorTable[]; orders: OrderSummary[] }
export interface Summary { open_orders: number; tables: number; tables_in_use: number; kitchen_waiting: number; bar_waiting: number; ready_to_serve: number }
export interface Ticket {
  order_id: string; number: number; station_id: string; station: string; kind: "kitchen" | "bar"; channel: Channel; channel_label: string;
  table: string | null; name: string | null; sent_at: string | null; minutes: number; late: boolean; all_ready: boolean; late_after_minutes: number;
  items: { id: string; name: string; size_name: string | null; quantity: number; modifiers: string[]; notes: string | null; status: ItemStatus;
    minutes: number; cancel_reason: string | null }[];
}

export interface OpenInput { channel: Channel; table_id?: string | null; name?: string | null; guests?: number | null; waiter_id?: string | null; customer_id?: string | null; notes?: string | null }
export interface ItemInput { product_id: string; variant_id?: string | null; packaging_id?: string | null; quantity: number; option_ids: string[]; notes?: string | null }
export type PaymentMethod = "cash" | "mobile" | "card" | "bank";
export interface PayInput {
  request_key: string; lines?: { item_id: string; quantity: number }[] | null;
  payments?: { method: PaymentMethod; amount: number; reference?: string | null; tendered?: number | null }[] | null;
  payment_method?: PaymentMethod | null; amount_paid?: number | null; amount_tendered?: number | null; payment_reference?: string | null;
  customer_id?: string | null; due_date?: string | null;
}
export interface PayResult { order: Order; sales_order_id: string; sale_number?: string; sale_status?: string; outstanding?: number; repeated: boolean }

const base = "/tenants/hospitality";
const send = <T,>(path: string, method: string, body?: unknown) =>
  request<SingleResponse<T>>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) }).then((r) => r.data);

export type WasteReason = "spillage" | "preparation_waste" | "returned_food" | "damaged" | "expired";
export const WASTE_REASONS: { value: WasteReason; label: string }[] = [
  { value: "spillage", label: "Spilled or broken" }, { value: "preparation_waste", label: "Preparation waste" },
  { value: "returned_food", label: "Sent back by a guest" }, { value: "damaged", label: "Damaged" }, { value: "expired", label: "Expired" },
];
export interface RecipeLine { product_id: string; name: string; quantity: number; unit: string | null; unit_cost: number; cost: number }
export interface RecipeRow {
  product_id: string; name: string; category_id: string | null; price: number; cost: number; margin: number; margin_percent: number | null;
  made_to_order: boolean; recipe: RecipeLine[]; instructions: string | null;
}
export interface WasteRow {
  id: string; number: string; product: string; quantity: number; unit: string | null; package_quantity: number | null; reason: string; reason_label: string;
  note: string | null; status: string; value: number | null; by: string | null; created_at: string;
}
export type ReservationStatus = "booked" | "waiting" | "seated" | "cancelled" | "no_show";
export interface Reservation {
  id: string; branch_id: string; table_id: string | null; table: string | null; name: string; phone: string | null; guests: number;
  starts_at: string | null; duration_minutes: number; status: ReservationStatus; notes: string | null; order_id: string | null; created_at: string;
}
export interface ReservationInput { name: string; phone: string | null; guests: number; starts_at: string | null; duration_minutes: number; table_id: string | null; notes: string | null }
export interface Report {
  period: { from: string; to: string }; sales: number; bills: number; orders: number; average_bill: number; covers: number; per_cover: number | null;
  average_seated_minutes: number | null; turns_per_table_per_day: number | null;
  by_channel: { name: string; total: number }[]; by_waiter: { name: string; total: number }[]; by_hour: { hour: string; total: number }[];
  best_sellers: { name: string; quantity: number; revenue: number }[];
  prep_times: { station: string; kind: "kitchen" | "bar"; items: number; average_minutes: number; late: number }[];
  cancelled: { count: number; value: number; reasons: { reason: string; count: number }[] }; wastage: { value: number; count: number };
}
export interface Dashboard {
  today: Report; live: Summary; bookings: Reservation[]; low_stock: { id: string; name: string; stock: number; min_stock: number }[];
  tills: { id: string; cashier: string | null; opened_at: string | null; expected: number | null }[] | null;
}
type Period = { date_from: string; date_to: string };

export const hospitalityApi = {
  setup: () => request<SingleResponse<Setup>>(`${base}/setup`).then((r) => r.data),
  saveArea: (body: Partial<Area> & { name: string }, id?: string) => send<Area>(id ? `${base}/areas/${id}` : `${base}/areas`, id ? "PATCH" : "POST", body),
  saveTable: (body: Partial<DiningTable> & { name: string }, id?: string) => send<DiningTable>(id ? `${base}/tables/${id}` : `${base}/tables`, id ? "PATCH" : "POST", body),
  addTables: (body: { area_id: string | null; prefix: string; start: number; end: number; seats: number }) => send<{ added: number; skipped: number }>(`${base}/tables/bulk`, "POST", body),
  hold: (id: string, hold: DiningTable["hold"]) => send<DiningTable>(`${base}/tables/${id}/hold`, "POST", { hold }),
  saveStation: (body: Omit<Station, "id">, id?: string) => send<Station>(id ? `${base}/stations/${id}` : `${base}/stations`, id ? "PATCH" : "POST", body),
  saveGroup: (body: Omit<ModifierGroup, "id" | "options"> & { options: Omit<ModifierOption, "id">[] }, id?: string) =>
    send<ModifierGroup>(id ? `${base}/modifier-groups/${id}` : `${base}/modifier-groups`, id ? "PATCH" : "POST", body),
  deleteGroup: (id: string) => send<null>(`${base}/modifier-groups/${id}`, "DELETE"),
  setMenuItem: (productId: string, body: { station_id: string | null; available: boolean }) => send<unknown>(`${base}/menu-items/${productId}`, "PUT", body),
  menu: () => request<SingleResponse<Menu>>(`${base}/menu`).then((r) => r.data),
  floor: () => request<SingleResponse<Floor>>(`${base}/floor`).then((r) => r.data),
  summary: () => request<SingleResponse<Summary>>(`${base}/summary`).then((r) => r.data),
  kitchen: (f: { station_id?: string; kind?: "kitchen" | "bar" }) =>
    request<SingleResponse<{ tickets: Ticket[]; stations: Station[] }>>(`${base}/kitchen${qs(f)}`).then((r) => r.data),
  setStatus: (itemIds: string[], status: Exclude<ItemStatus, "new" | "cancelled">) => send<{ changed: number }>(`${base}/items/status`, "POST", { item_ids: itemIds, status }),
  open: (body: OpenInput) => send<Order>(`${base}/orders`, "POST", body),
  order: (id: string) => request<SingleResponse<Order>>(`${base}/orders/${id}`).then((r) => r.data),
  updateOrder: (id: string, body: Partial<OpenInput>) => send<Order>(`${base}/orders/${id}`, "PATCH", body),
  addItems: (id: string, items: ItemInput[], sendNow: boolean) => send<Order>(`${base}/orders/${id}/items`, "POST", { items, send: sendNow }),
  sendItems: (id: string) => send<Order>(`${base}/orders/${id}/send`, "POST"),
  updateItem: (itemId: string, body: { quantity?: number; notes?: string | null }) => send<Order>(`${base}/items/${itemId}`, "PATCH", body),
  cancelItem: (itemId: string, reason: string | null, wasteReason: WasteReason | null = null) =>
    send<Order & { waste?: { recorded: boolean; adjustments?: string[]; error?: string } }>(`${base}/items/${itemId}/cancel`, "POST", { reason, waste_reason: wasteReason }),
  move: (id: string, tableId: string) => send<Order>(`${base}/orders/${id}/move`, "POST", { table_id: tableId }),
  merge: (id: string, intoId: string) => send<Order>(`${base}/orders/${id}/merge`, "POST", { into_order_id: intoId }),
  cancel: (id: string, reason: string | null) => send<Order>(`${base}/orders/${id}/cancel`, "POST", { reason }),
  bill: (id: string) => send<Order>(`${base}/orders/${id}/bill`, "POST"),
  pay: (id: string, body: PayInput) => send<PayResult>(`${base}/orders/${id}/pay`, "POST", body),
  recipes: () => request<SingleResponse<{ items: RecipeRow[] }>>(`${base}/recipes`).then((r) => r.data),
  saveRecipe: (productId: string, body: { lines: { product_id: string; quantity: number }[]; instructions: string | null }) =>
    send<RecipeRow>(`${base}/recipes/${productId}`, "PUT", body),
  wastage: (p: Partial<Period>) => request<SingleResponse<{ items: WasteRow[]; total_value: number }>>(`${base}/wastage${qs(p)}`).then((r) => r.data),
  addWaste: (body: { product_id: string; packaging_id?: string | null; quantity: number; reason: WasteReason; note: string | null }) =>
    send<{ product: string; adjustments: { number: string; status: string }[] }>(`${base}/wastage`, "POST", body),
  reservations: (p: Partial<Period>) => request<SingleResponse<{ items: Reservation[] }>>(`${base}/reservations${qs(p)}`).then((r) => r.data),
  saveReservation: (body: ReservationInput, id?: string) => send<Reservation>(id ? `${base}/reservations/${id}` : `${base}/reservations`, id ? "PATCH" : "POST", body),
  reservationStatus: (id: string, status: "cancelled" | "no_show") => send<Reservation>(`${base}/reservations/${id}/status`, "POST", { status }),
  seat: (id: string, tableId: string | null) => send<Order>(`${base}/reservations/${id}/seat`, "POST", { table_id: tableId }),
  starter: () => send<{ stations: string[] }>(`${base}/starter`, "POST"),
  dashboard: (p: Period) => request<SingleResponse<Dashboard>>(`${base}/dashboard${qs(p)}`).then((r) => r.data),
  report: (p: Period) => request<SingleResponse<Report>>(`${base}/reports${qs(p)}`).then((r) => r.data),
};

const KEY = ["hospitality"] as const;
const LIVE = 5_000; // the floor and the kitchen refresh every few seconds, and when the window comes back into view

export const useHospitalitySetup = () => useQuery({ queryKey: [...KEY, "setup"], queryFn: hospitalityApi.setup });
export const useMenu = () => useQuery({ queryKey: [...KEY, "menu"], queryFn: hospitalityApi.menu, staleTime: 30_000 });
export const useFloor = () => useQuery({ queryKey: [...KEY, "floor"], queryFn: hospitalityApi.floor, refetchInterval: LIVE });
export const useHospitalitySummary = () => useQuery({ queryKey: [...KEY, "summary"], queryFn: hospitalityApi.summary, refetchInterval: LIVE });
export const useHospitalityOrder = (id: string | null) =>
  useQuery({ queryKey: [...KEY, "order", id], queryFn: () => hospitalityApi.order(id!), enabled: !!id, refetchInterval: LIVE });
export const useKitchen = (f: { station_id?: string; kind?: "kitchen" | "bar" }) =>
  useQuery({ queryKey: [...KEY, "kitchen", f], queryFn: () => hospitalityApi.kitchen(f), refetchInterval: LIVE });

export const useRecipes = () => useQuery({ queryKey: [...KEY, "recipes"], queryFn: hospitalityApi.recipes });
export const useWastage = (p: Partial<Period>) => useQuery({ queryKey: [...KEY, "wastage", p], queryFn: () => hospitalityApi.wastage(p) });
export const useReservations = (p: Partial<Period>) => useQuery({ queryKey: [...KEY, "reservations", p], queryFn: () => hospitalityApi.reservations(p), refetchInterval: 30_000 });
export const useHospitalityDashboard = (p: Period) => useQuery({ queryKey: [...KEY, "dashboard", p], queryFn: () => hospitalityApi.dashboard(p), refetchInterval: 60_000 });
export const useHospitalityReport = (p: Period, enabled = true) => useQuery({ queryKey: [...KEY, "report", p], queryFn: () => hospitalityApi.report(p), enabled });

/** A day (yyyy-mm-dd) moved by some days, as plain calendar arithmetic. */
export function addDays(day: string, n: number): string {
  const [y, m, d] = day.split("-").map(Number);
  const t = new Date(Date.UTC(y, m - 1, d + n));
  return `${t.getUTCFullYear()}-${String(t.getUTCMonth() + 1).padStart(2, "0")}-${String(t.getUTCDate()).padStart(2, "0")}`;
}
/** Midnight to midnight of a day on the business's clock (as the reports and the books count days), for the server. */
export function dayRange(day: string, days = 1): Period {
  return { date_from: fromBusinessInput(`${day}T00:00`), date_to: fromBusinessInput(`${addDays(day, days)}T00:00`) };
}
/** Today on the business's clock. */
export const todayISO = () => businessDay(new Date()) ?? new Date().toISOString().slice(0, 10);

/** Any hospitality change refreshes the floor, orders and the kitchen together; a paid bill also refreshes sales. */
export function useHospitalityRefresh() {
  const client = useQueryClient();
  return (paid = false) => {
    void client.invalidateQueries({ queryKey: KEY });
    if (paid) {
      void client.invalidateQueries({ queryKey: ["sales"] });
      void client.invalidateQueries({ queryKey: ["products"] });
    }
  };
}

export function useHospitalityMutation<A, R>(fn: (args: A) => Promise<R>) {
  const refresh = useHospitalityRefresh();
  return useMutation({ mutationFn: fn, onSuccess: () => refresh() });
}

export const CHANNELS: { value: Channel; label: string }[] = [
  { value: "dine_in", label: "Dine-in" }, { value: "takeaway", label: "Takeaway" }, { value: "counter", label: "Counter" },
  { value: "bar_tab", label: "Bar tab" }, { value: "delivery", label: "Delivery" },
];

export const ITEM_STATUS: Record<ItemStatus, { label: string; tone: "neutral" | "warning" | "success" | "error" }> = {
  new: { label: "Not sent", tone: "neutral" }, sent: { label: "Sent", tone: "neutral" }, preparing: { label: "Preparing", tone: "warning" },
  ready: { label: "Ready", tone: "success" }, served: { label: "Served", tone: "neutral" }, cancelled: { label: "Cancelled", tone: "error" },
};

export const newKey = () => (typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2)}`);
export const minutesSince = (iso: string | null | undefined, now = Date.now()) => (iso ? Math.max(0, Math.floor((now - new Date(iso).getTime()) / 60_000)) : 0);
