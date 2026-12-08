import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { request, qs } from "./client";
import type { PaginatedResponse, SingleResponse } from "./types";

export type NotificationCategory = "approvals" | "pos" | "inventory" | "pricing" | "finance" | "purchasing" | "sales" | "system";
export interface AppNotification {
  id: string; kind: string; title: string; body: string | null; link: string | null; read: boolean; created_at: string;
  category: NotificationCategory; severity: "info" | "warning" | "critical"; reference: string | null; branch_id: string | null;
}
export interface NotificationEventRule {
  event: string; category: NotificationCategory; label: string; note: string | null;
  in_app: boolean; email: boolean; roles: string[]; branch_scope: "branch" | "all"; severity: "info" | "warning" | "critical";
}
export interface NotificationAdmin {
  settings: { enabled: boolean; in_app: boolean; email: boolean; email_from_hour: number | null; email_to_hour: number | null };
  categories: NotificationCategory[]; events: NotificationEventRule[]; roles: string[];
  people: { id: string; name: string; email: string }[];
  recipients: { id: string; user_id: string; event: string | null; branch_id: string | null }[];
}
export interface NotificationDeliveryRow { id: string; event: string; email: string; subject: string; status: "queued" | "sent" | "failed"; attempts: number; error: string | null; created_at: string; sent_at: string | null }
export interface NotificationFilters { category?: string; unread?: boolean; search?: string; from_date?: string; to_date?: string }
/** Pending items this person can act on, per sidebar link (e.g. "/approvals", "/inventory"). */
export type ModuleBadges = Record<string, { count: number; urgent: boolean }>;

const B = "/tenants/notifications";
export const notificationsApi = {
  recent: () => request<SingleResponse<{ unread: number; items: AppNotification[] }>>(B),
  page: (page: number, f: NotificationFilters) =>
    request<PaginatedResponse<AppNotification> & { summary?: { unread: number; unread_by_category: Record<string, number> } }>(`${B}/all${qs({ page, page_size: 20, ...f, unread: f.unread ? "true" : undefined })}`),
  readAll: () => request<SingleResponse<unknown>>(`${B}/read`, { method: "POST" }),
  readOne: (id: string) => request<SingleResponse<unknown>>(`${B}/${id}/read`, { method: "POST" }),
  admin: () => request<SingleResponse<NotificationAdmin>>(`${B}/admin`),
  saveSettings: (d: Partial<NotificationAdmin["settings"]>) => request<SingleResponse<NotificationAdmin>>(`${B}/admin/settings`, { method: "PUT", body: JSON.stringify(d) }),
  saveRule: (event: string, d: Omit<NotificationEventRule, "event" | "category" | "label" | "note">) =>
    request<SingleResponse<NotificationAdmin>>(`${B}/admin/rules/${event}`, { method: "PUT", body: JSON.stringify(d) }),
  addRecipient: (d: { user_id: string; event: string | null; branch_id: string | null }) => request<SingleResponse<NotificationAdmin>>(`${B}/admin/recipients`, { method: "POST", body: JSON.stringify(d) }),
  removeRecipient: (id: string) => request<SingleResponse<NotificationAdmin>>(`${B}/admin/recipients/${id}`, { method: "DELETE" }),
  deliveries: (page: number, status?: string) => request<PaginatedResponse<NotificationDeliveryRow>>(`${B}/admin/deliveries${qs({ page, page_size: 20, status })}`),
  retry: (id: string) => request<SingleResponse<null>>(`${B}/admin/deliveries/${id}/retry`, { method: "POST" }),
  testEmail: () => request<SingleResponse<null>>(`${B}/admin/test-email`, { method: "POST" }),
  badges: () => request<SingleResponse<ModuleBadges>>("/tenants/approvals/badges"),
};

const KEY = ["notifications"] as const;
export const useRecentNotifications = (enabled = true) =>
  useQuery({ queryKey: [...KEY, "recent"], queryFn: () => notificationsApi.recent().then((r) => r.data), refetchInterval: 60000, enabled });
export const useNotificationPage = (page: number, f: NotificationFilters) =>
  useQuery({ queryKey: [...KEY, "page", page, f], queryFn: () => notificationsApi.page(page, f) });
export const useNotificationAdmin = () => useQuery({ queryKey: [...KEY, "admin"], queryFn: () => notificationsApi.admin().then((r) => r.data) });
export const useNotificationDeliveries = (page: number, status?: string) =>
  useQuery({ queryKey: [...KEY, "deliveries", page, status ?? ""], queryFn: () => notificationsApi.deliveries(page, status), refetchInterval: 30000 });
/** Sidebar badges: refreshed every 45 seconds and right after any approval decision (the approvals keys are invalidated too). */
export const useModuleBadges = (enabled = true) =>
  useQuery({ queryKey: ["approvals", "badges"], queryFn: () => notificationsApi.badges().then((r) => r.data), refetchInterval: 45000, refetchOnWindowFocus: true, enabled });

export function useNotificationAction<T>(fn: (v: T) => Promise<unknown>) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: fn, onSuccess: () => qc.invalidateQueries({ queryKey: KEY }) });
}
