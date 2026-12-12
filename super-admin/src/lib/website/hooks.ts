// TanStack Query hooks for Website. Any change refreshes every website query (small data; keeps statuses and the overview in step).
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { websiteApi as api } from "@/lib/api";

export const WEBSITE_KEY = ["website"] as const;
const key = (...parts: unknown[]) => [...WEBSITE_KEY, ...parts];

export const useWebsiteOverview = () => useQuery({ queryKey: key("overview"), queryFn: () => api.overview().then((x) => x.data) });
export const useWebsiteHistory = (page: number) => useQuery({ queryKey: key("history", page), queryFn: () => api.history(page).then((x) => x.data), placeholderData: keepPreviousData });
export const useSectionTypes = () => useQuery({ queryKey: key("section-types"), queryFn: () => api.sectionTypes().then((x) => x.data), staleTime: Infinity });
export const useWebPages = (q: { status?: string; group?: string; search?: string }) => useQuery({ queryKey: key("pages", q), queryFn: () => api.pages(q).then((x) => x.data), placeholderData: keepPreviousData });
export const useWebPage = (id: string) => useQuery({ queryKey: key("page", id), queryFn: () => api.page(id).then((x) => x.data) });
export const usePageRevisions = (id: string | null) => useQuery({ queryKey: key("revisions", id), queryFn: () => api.revisions(id!).then((x) => x.data), enabled: !!id });
export const useWebMenus = () => useQuery({ queryKey: key("menus"), queryFn: () => api.menus().then((x) => x.data) });
export const useWebSettings = () => useQuery({ queryKey: key("settings"), queryFn: () => api.settings().then((x) => x.data) });
export const useSiteRevisions = (kind: "menus" | "settings" | null) => useQuery({ queryKey: key("site-revisions", kind), queryFn: () => api.siteRevisions(kind!).then((x) => x.data), enabled: !!kind });
export const useWebMedia = (q: { page?: number; page_size?: number; search?: string }) => useQuery({ queryKey: key("media", q), queryFn: () => api.media(q).then((x) => x.data), placeholderData: keepPreviousData });

/** Runs a change and refreshes all website data. */
export function useWebsiteMutation<V, R>(fn: (v: V) => Promise<R>) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: fn, onSuccess: () => qc.invalidateQueries({ queryKey: WEBSITE_KEY }) });
}

export function errorText(e: unknown, fallback = "Something went wrong. Please try again."): string {
  const d = (e as { detail?: unknown })?.detail;
  if (typeof d === "string" && d) return d;
  if (Array.isArray(d) && d[0]?.msg) return String(d[0].msg);
  return fallback;
}
