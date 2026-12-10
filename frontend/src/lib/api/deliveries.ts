import { request } from "./client";
import type { PaginatedResponse, SingleResponse } from "./types";

export interface ApiDeliveryLine {
  id: string; order_item_id: string | null; product_id: string | null; product_name: string; batch_id: string | null; batch_number: string | null;
  quantity: string; delivered_qty: string | null; containers: number;
}
export interface ApiDelivery {
  id: string; delivery_number: string; branch_id: string | null; order_id: string; customer_id: string | null;
  status: "planned" | "loaded" | "dispatched" | "delivered" | "exception" | "closed" | "cancelled";
  vehicle: string | null; driver_id: string | null; route: string | null; delivery_note: string | null;
  pod_received_by: string | null; pod_signature_url: string | null; pod_photo_url: string | null;
  exception_type: string | null; exception_reason: string | null; exception_approved_by: string | null;
  empties_collected: number; payment_collected: string; lines: ApiDeliveryLine[];
}
export interface ApiContainerBalance {
  customer_id: string | null; asset_type: string; opening: number; supplied: number; empties_accepted: number; empties_pending: number;
  adjustments: number; deposits: string; outstanding: number;
}
export interface ApiContainerPool {
  asset_type: string; awaiting_inspection: number; ready_for_filling: number; damaged: number; rejected: number;
  issued: number; returned: number; outstanding: number; deposits: string;
}
export interface ApiContainerEntry {
  id: string; customer_id: string | null; asset_type: string; kind: string; quantity: number; amount: string; status: string;
  grade: string | null; order_id: string | null; reason: string | null; created_by: string | null; created_at: string;
}

const D = "/tenants/sales/deliveries";
const C = "/tenants/sales/containers";
const post = <T,>(url: string, body?: object) => request<SingleResponse<T>>(url, { method: "POST", ...(body ? { body: JSON.stringify(body) } : {}) });

export const deliveriesApi = {
  list: (status?: string) => request<PaginatedResponse<ApiDelivery>>(`${D}?page=1&page_size=200${status ? `&status=${status}` : ""}`),
  create: (data: object) => post<ApiDelivery>(D, data),
  action: (id: string, action: "load" | "dispatch" | "delivered" | "authorise" | "close" | "cancel", data?: object) =>
    post<ApiDelivery>(`${D}/${id}/${action}`, data),
  balances: () => request<SingleResponse<ApiContainerBalance[]>>(`${C}/balances`),
  pool: () => request<SingleResponse<ApiContainerPool[]>>(`${C}/pool`),
  entries: (status?: string) => request<PaginatedResponse<ApiContainerEntry>>(`${C}/entries?page=1&page_size=200${status ? `&status=${status}` : ""}`),
  record: (data: object) => post<ApiContainerEntry>(`${C}/entries`, data),
  inspect: (id: string, grades: object) => post<ApiContainerEntry[]>(`${C}/entries/${id}/inspect`, grades),
  decide: (id: string, approve: boolean, note?: string) => post<ApiContainerEntry>(`${C}/entries/${id}/decide`, { approve, note }),
};
