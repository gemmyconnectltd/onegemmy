"use client";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { request, qs } from "./client";
import type { SingleResponse } from "./types";

/** Platform Usage › business activity and transactions (backend app/modules/admin/transactions.py). A qualifying transaction is a
 *  completed sale or a received purchase; values stay in each document's own currency and are never added across currencies. */
export type TxPeriod = "today" | "yesterday" | "7d" | "30d" | "90d" | "custom";
export type TxGranularity = "auto" | "hour" | "day" | "week";
export type TxActivity = "all" | "sales" | "purchases";

export interface TxFilters {
  period: TxPeriod; from?: string; to?: string; granularity: TxGranularity;
  industry?: string; tenant_id?: string; module?: string; activity: TxActivity; tz: string;
}
export interface TxWindow { from: string; to: string; start: string; end: string; previous_start: string; previous_end: string; granularity: "hour" | "day" | "week"; timezone: string }
export interface TxPoint { bucket: string; transactions: number; active_businesses: number }
export interface TxCompared { value: number; previous: number }
export interface TxCurrencyValue { currency: string; value: number; transactions: number; previous: number }
export type TxDefinitions = Record<"sales" | "purchases" | "active" | "value", string>;
export interface TxOverview {
  window: TxWindow; has_previous: boolean; series: TxPoint[]; definitions: TxDefinitions;
  kpis: { total_businesses: TxCompared; total_users: TxCompared; transactions: TxCompared; active_businesses: TxCompared; value_by_currency: TxCurrencyValue[] };
}
export interface TxBusinessRow {
  id: string; name: string; slug: string; industry: string | null; plan: string; plan_name: string; status: string; currency: string;
  orders: number; value: number; last_transaction: string | null; previous_orders: number; previous_value: number; modules: { key: string; label: string }[];
}
export interface TxBusinessPage {
  data: { items: TxBusinessRow[]; total: number; page: number; page_size: number; summary: { window: TxWindow; range: { start: string; end: string }; bucket: string | null; currencies: string[] } };
}
export interface TxTableQuery { bucket?: string; q?: string; currency?: string; sort: "orders" | "value" | "last" | "name"; dir: "asc" | "desc"; page: number }
export interface TxOptions {
  industries: string[]; businesses: { id: string; name: string }[]; modules: { key: string; label: string }[];
  activities: { key: TxActivity; label: string }[]; definitions: TxDefinitions;
}
export interface TxBusinessDetail {
  window: TxWindow; definitions: TxDefinitions; series: TxPoint[];
  business: { id: string; name: string; slug: string; industry: string | null; plan: string; plan_name: string; status: string; currency: string; timezone: string; created_at: string | null };
  kpis: { transactions: TxCompared; value_by_currency: TxCurrencyValue[]; users: number; users_signed_in: number; users_transacting: number; last_transaction: string | null; last_login: string | null };
  modules: { key: string; label: string; records: number; last_activity: string | null }[];
  recent: { id: string; kind: "sale" | "purchase"; reference: string; at: string; amount: number; currency: string }[];
}

const B = "/admin/usage/transactions";
const params = (f: TxFilters) => ({
  period: f.period, from: f.period === "custom" ? f.from : undefined, to: f.period === "custom" ? f.to : undefined, tz: f.tz,
  granularity: f.granularity, industry: f.industry, tenant_id: f.tenant_id, module: f.module, activity: f.activity,
});

export const txApi = {
  options: () => request<SingleResponse<TxOptions>>(`${B}/options`),
  overview: (f: TxFilters) => request<SingleResponse<TxOverview>>(`${B}/overview${qs(params(f))}`),
  businesses: (f: TxFilters, t: TxTableQuery, pageSize = 25, exportAll = false) => request<TxBusinessPage>(`${B}/businesses${qs({
    ...params(f), bucket: t.bucket, q: t.q || undefined, currency: t.currency, sort: t.sort, dir: t.dir, page: t.page, page_size: pageSize,
    export: exportAll ? "true" : undefined,
  })}`),
  business: (id: string, f: TxFilters) => request<SingleResponse<TxBusinessDetail>>(`${B}/businesses/${encodeURIComponent(id)}${qs({
    period: f.period, from: f.period === "custom" ? f.from : undefined, to: f.period === "custom" ? f.to : undefined, tz: f.tz,
    granularity: f.granularity, activity: f.activity,
  })}`),
};

/** A custom range needs both dates before anything is asked for. */
const ready = (f: TxFilters) => f.period !== "custom" || (!!f.from && !!f.to);

export const useTxOptions = () => useQuery({ queryKey: ["admin", "usage-tx", "options"], queryFn: txApi.options, select: (r) => r.data, staleTime: 300_000 });
export const useTxOverview = (f: TxFilters) => useQuery({
  queryKey: ["admin", "usage-tx", "overview", f], queryFn: () => txApi.overview(f), select: (r) => r.data, placeholderData: keepPreviousData,
  enabled: ready(f), staleTime: 30_000,
});
export const useTxBusinesses = (f: TxFilters, t: TxTableQuery) => useQuery({
  queryKey: ["admin", "usage-tx", "businesses", f, t], queryFn: () => txApi.businesses(f, t), select: (r) => r.data, placeholderData: keepPreviousData,
  enabled: ready(f), staleTime: 30_000,
});
export const useTxBusiness = (id: string, f: TxFilters) => useQuery({
  queryKey: ["admin", "usage-tx", "business", id, f], queryFn: () => txApi.business(id, f), select: (r) => r.data, placeholderData: keepPreviousData,
  enabled: ready(f), staleTime: 30_000,
});
