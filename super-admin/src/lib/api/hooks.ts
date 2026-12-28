// TanStack Query hooks for the Super Admin portal. Same conventions as the customer app: pages read data through
// these hooks (no hand-rolled useEffect + fetch), keyed per resource so mutations invalidate only what they touch.

import { useQuery, useMutation, useQueryClient, keepPreviousData, type UseMutationOptions } from "@tanstack/react-query";
import { adminApi, currencyApi, aiApi, dmApi, emailProblemsApi } from "@/lib/api";
import type { DmBusinessQuery, DmFilters, DmHistoryFilters, DmOperation, DmRequestQuery, DmSelection, EmailProblemFilters } from "@/lib/api";
import type {
  AdminUserFilters, EngagementCategory, EngagementQuery, TenantRecordFilters, TenantRecordSection, UsagePeriod,
} from "@/lib/api";

const CURRENCY_KEY = ["currency"] as const;
const AI_KEY = ["ai"] as const;

// ── helpers ──────────────────────────────────────────────────────────────────

type QueryOpts = { placeholderData?: undefined; enabled?: boolean; refetchInterval?: number; staleTime?: number; retry?: boolean | number };

function useQ<TResponse, TSelected, TKey extends unknown[]>(
  key: TKey,
  queryFn: () => Promise<TResponse>,
  select: (res: TResponse) => TSelected,
  opts?: QueryOpts,
) {
  return useQuery({
    queryKey: key,
    queryFn,
    select,
    // Keeps the previous page's data on screen (instead of flashing to a
    // loading state) while a new query key — e.g. the next page, a search
    // term, a filter — is in flight. `isFetching` still flips true/false so
    // callers can show a subtle "updating" affordance if they want one.
    placeholderData: keepPreviousData,
    ...opts,
  });
}

function mutation<TVariables, TResponse>(
  fn: (variables: TVariables) => Promise<TResponse>,
  invalidateKeys: (unknown[])[],
) {
  return function useApiMutation(options?: UseMutationOptions<TResponse, Error, TVariables>) {
    const qc = useQueryClient();
    return useMutation<TResponse, Error, TVariables>({
      ...options,
      mutationFn: fn,
      onSuccess: async (data, variables, context, mutationContext) => {
        await Promise.all(invalidateKeys.map((key) => qc.invalidateQueries({ queryKey: key })));
        options?.onSuccess?.(data, variables, context, mutationContext);
      },
    });
  };
}

// ── Admin ────────────────────────────────────────────────────────────────────

const ADMIN_STATS = ["admin", "stats"] as const;
const ADMIN_ANALYTICS = ["admin", "analytics"] as const;
const TENANTS = ["admin", "tenants"] as const;

export const useAdminStats = (opts?: QueryOpts) =>
  useQ([...ADMIN_STATS], () => adminApi.stats(), (r) => r.data, opts);

export const useAdminTenantAnalytics = (opts?: QueryOpts) =>
  useQ(["admin", "tenant-analytics"], () => adminApi.tenantAnalytics(), (r) => r.data, opts);

export const useAdminFeatureUsage = (filters: Record<string, string> = {}, opts?: QueryOpts) =>
  useQ(["admin", "feature-usage", filters], () => adminApi.featureUsage(filters), (r) => r.data, opts);
export const useTenantSummary = (filters: Record<string, string> = {}, opts?: QueryOpts) =>
  useQ(["admin", "tenant-summary", filters], () => adminApi.tenantSummary(filters), (r) => r.data, opts);
export const useTenantFilterOptions = (opts?: QueryOpts) =>
  useQ(["admin", "tenant-filter-options"], () => adminApi.tenantFilterOptions(), (r) => r.data, opts);

export const useAdminUsageBreakdown = (opts?: QueryOpts) =>
  useQ(["admin", "usage-breakdown"], () => adminApi.usageBreakdown(), (r) => r.data, opts);

// Platform Overview analytics. The backend caches these for a short window, so
// the client also treats them as fresh for 60s — changing the period or a
// filter only refetches the queries whose key actually changed.
const analyticsKey = (name: string, ...rest: unknown[]) => [...ADMIN_ANALYTICS, name, ...rest];
const ANALYTICS_OPTS = { staleTime: 60_000 } as const;

export const useAnalyticsOverview = (q: Parameters<typeof adminApi.analyticsOverview>[0], opts?: QueryOpts) =>
  useQ(analyticsKey("overview", q), () => adminApi.analyticsOverview(q), (r) => r.data, { ...ANALYTICS_OPTS, ...opts });

export const useAnalyticsGrowth = (q: Parameters<typeof adminApi.analyticsGrowth>[0], opts?: QueryOpts) =>
  useQ(analyticsKey("growth", q), () => adminApi.analyticsGrowth(q), (r) => r.data, { ...ANALYTICS_OPTS, ...opts });

export const useAnalyticsPlatformStatus = (q: Parameters<typeof adminApi.analyticsPlatformStatus>[0], opts?: QueryOpts) =>
  useQ(analyticsKey("platform-status", q), () => adminApi.analyticsPlatformStatus(q), (r) => r.data, { ...ANALYTICS_OPTS, ...opts });

export const useAnalyticsSignupInsights = (q: Parameters<typeof adminApi.analyticsSignupInsights>[0], opts?: QueryOpts) =>
  useQ(analyticsKey("signup-insights", q), () => adminApi.analyticsSignupInsights(q), (r) => r.data, { ...ANALYTICS_OPTS, ...opts });

export const useAnalyticsSignupInsightsAll = (q: Parameters<typeof adminApi.analyticsSignupInsightsAll>[0], opts?: QueryOpts) =>
  useQ(analyticsKey("signup-insights-all", q), () => adminApi.analyticsSignupInsightsAll(q), (r) => r.data, { ...ANALYTICS_OPTS, ...opts });

export const useWebsiteTraffic = (q: Parameters<typeof adminApi.analyticsTraffic>[0], opts?: QueryOpts) =>
  useQ(analyticsKey("traffic", q), () => adminApi.analyticsTraffic(q), (r) => r.data, { ...ANALYTICS_OPTS, ...opts });

type RangeQ = { from?: string; to?: string };
export const useTrafficSources = (q: RangeQ, opts?: QueryOpts) =>
  useQ(analyticsKey("traffic-sources", q), () => adminApi.analyticsTrafficSources(q), (r) => r.data, { ...ANALYTICS_OPTS, ...opts });
export const useTrafficPages = (q: RangeQ, opts?: QueryOpts) =>
  useQ(analyticsKey("traffic-pages", q), () => adminApi.analyticsTrafficPages(q), (r) => r.data, { ...ANALYTICS_OPTS, ...opts });
export const useTrafficCampaigns = (q: RangeQ, opts?: QueryOpts) =>
  useQ(analyticsKey("traffic-campaigns", q), () => adminApi.analyticsTrafficCampaigns(q), (r) => r.data, { ...ANALYTICS_OPTS, ...opts });

export const useErpTraffic = (q: RangeQ, opts?: QueryOpts) =>
  useQ(analyticsKey("erp-traffic", q), () => adminApi.erpTraffic(q), (r) => r.data, { ...ANALYTICS_OPTS, ...opts });
export const useErpModules = (q: RangeQ, opts?: QueryOpts) =>
  useQ(analyticsKey("erp-modules", q), () => adminApi.erpTrafficModules(q), (r) => r.data, { ...ANALYTICS_OPTS, ...opts });
export const useErpBusinesses = (q: RangeQ, opts?: QueryOpts) =>
  useQ(analyticsKey("erp-businesses", q), () => adminApi.erpTrafficBusinesses(q), (r) => r.data, { ...ANALYTICS_OPTS, ...opts });
export const useErpDevices = (q: RangeQ, opts?: QueryOpts) =>
  useQ(analyticsKey("erp-devices", q), () => adminApi.erpTrafficDevices(q), (r) => r.data, { ...ANALYTICS_OPTS, ...opts });
export const useErpEngagement = (q: RangeQ, opts?: QueryOpts) =>
  useQ(analyticsKey("erp-engagement", q), () => adminApi.erpTrafficEngagement(q), (r) => r.data, { ...ANALYTICS_OPTS, ...opts });
export const useErpRealtime = () =>
  useQ([...ADMIN_ANALYTICS, "erp-realtime"], () => adminApi.erpTrafficRealtime(), (r) => r.data, { refetchInterval: 30_000, staleTime: 15_000 });

export const useWebsiteTrafficRealtime = () =>
  useQ([...ADMIN_ANALYTICS, "traffic-realtime"], () => adminApi.analyticsTrafficRealtime(), (r) => r.data, { refetchInterval: 30_000, staleTime: 15_000 });

export const useAnalyticsRecentTenants = (q: Parameters<typeof adminApi.analyticsRecentTenants>[0], opts?: QueryOpts) =>
  useQ(analyticsKey("recent-tenants", q), () => adminApi.analyticsRecentTenants(q), (r) => r.data.items, { ...ANALYTICS_OPTS, ...opts });

// Filter dropdown values change rarely — keep them for 5 minutes.
export const useAnalyticsFilterOptions = (q: Parameters<typeof adminApi.analyticsFilterOptions>[0], opts?: QueryOpts) =>
  useQ(analyticsKey("filter-options", q), () => adminApi.analyticsFilterOptions(q), (r) => r.data, { staleTime: 5 * 60_000, ...opts });

export const useUsers = (page = 1, pageSize = 50, filters: AdminUserFilters = {}, opts?: QueryOpts) =>
  useQ(["admin", "users", page, pageSize, filters], () => adminApi.listUsers(page, pageSize, filters), (r) => r.data, opts);

export const useTenants = (page = 1, pageSize = 20, opts?: QueryOpts, filters: Record<string, string> = {}) =>
  useQ([...TENANTS, page, pageSize, filters], () => adminApi.listTenants(page, pageSize, filters), r => r.data, opts);

export const useAudience = (page = 1, pageSize = 25, filters: Record<string, string> = {}) =>
  useQ(["admin", "audience", page, pageSize, filters], () => adminApi.listAudience(page, pageSize, filters), r => r.data);

export const useSendOutreach = mutation((d: Parameters<typeof adminApi.sendOutreach>[0]) => adminApi.sendOutreach(d), [["admin", "audience"]]);

export const useTenant = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...TENANTS, id], () => adminApi.getTenant(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });

export const useTenantStats = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...TENANTS, id, "stats"], () => adminApi.tenantStats(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });

export const useTenantLocations = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...TENANTS, id, "locations"], () => adminApi.tenantLocations(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });

export const useTenantRecords = (id: string | undefined, section: TenantRecordSection, page = 1, filters: TenantRecordFilters = {}, opts?: QueryOpts) =>
  useQ(
    [...TENANTS, id, "records", section, page, filters],
    () => adminApi.tenantRecords(id!, section, page, filters),
    (r) => r.data,
    { ...opts, enabled: !!id && (opts?.enabled ?? true) },
  );

export const useTenantUsers = (id: string | undefined, page = 1, opts?: QueryOpts) =>
  useQ([...TENANTS, id, "users", page], () => adminApi.tenantUsers(id!, page), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });

export const useTenantDepartments = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...TENANTS, id, "departments"], () => adminApi.tenantDepartments(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });

export const useTenantRoles = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...TENANTS, id, "roles"], () => adminApi.tenantRoles(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });

export const useTenantBranches = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...TENANTS, id, "branches"], () => adminApi.tenantBranches(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });

export const useCreateTenant = mutation((d: Parameters<typeof adminApi.createTenant>[0]) => adminApi.createTenant(d), [[...TENANTS], [...ADMIN_STATS], [...ADMIN_ANALYTICS], ["admin", "feature-usage"], ["admin", "tenant-analytics"], ["admin", "usage-breakdown"]]);
export const useUpdateTenant = mutation(({ id, data }: { id: string; data: Parameters<typeof adminApi.updateTenant>[1] }) => adminApi.updateTenant(id, data), [[...TENANTS], [...ADMIN_STATS], [...ADMIN_ANALYTICS], ["admin", "feature-usage"], ["admin", "tenant-analytics"], ["admin", "usage-breakdown"]]);
export const useSuspendTenant = mutation(({ id, body }: { id: string; body: Parameters<typeof adminApi.suspendTenant>[1] }) => adminApi.suspendTenant(id, body), [[...TENANTS], [...ADMIN_STATS], [...ADMIN_ANALYTICS], ["admin", "feature-usage"], ["admin", "tenant-analytics"], ["admin", "usage-breakdown"]]);
export const useActivateTenant = mutation(({ id }: { id: string }) => adminApi.activateTenant(id), [[...TENANTS], [...ADMIN_STATS], [...ADMIN_ANALYTICS], ["admin", "feature-usage"], ["admin", "tenant-analytics"], ["admin", "usage-breakdown"]]);
export const useInviteUser = mutation(({ tenantId, data }: { tenantId: string; data: Parameters<typeof adminApi.inviteUser>[1] }) => adminApi.inviteUser(tenantId, data), [[...TENANTS], [...ADMIN_ANALYTICS]]);
export const useDeleteUser = mutation(({ tenantId, userId }: { tenantId: string; userId: string }) => adminApi.deleteUser(tenantId, userId), [[...TENANTS], [...ADMIN_ANALYTICS]]);

export const useCreateDepartment = mutation(({ tenantId, data }: { tenantId: string; data: Parameters<typeof adminApi.createDepartment>[1] }) => adminApi.createDepartment(tenantId, data), [[...TENANTS]]);
export const useDeleteDepartment = mutation(({ tenantId, departmentId }: { tenantId: string; departmentId: string }) => adminApi.deleteDepartment(tenantId, departmentId), [[...TENANTS]]);

export const useCreateRole = mutation(({ tenantId, data }: { tenantId: string; data: Parameters<typeof adminApi.createRole>[1] }) => adminApi.createRole(tenantId, data), [[...TENANTS]]);
export const useDeleteRole = mutation(({ tenantId, roleId }: { tenantId: string; roleId: string }) => adminApi.deleteRole(tenantId, roleId), [[...TENANTS]]);
export const useUpdateRole = mutation(({ tenantId, roleId, data }: { tenantId: string; roleId: string; data: Parameters<typeof adminApi.updateRole>[2] }) => adminApi.updateRole(tenantId, roleId, data), [[...TENANTS]]);
export const useRestoreDefaultRoles = mutation(({ tenantId }: { tenantId: string }) => adminApi.restoreDefaultRoles(tenantId), [[...TENANTS]]);

export const useCreateBranch = mutation(({ tenantId, data }: { tenantId: string; data: Parameters<typeof adminApi.createBranch>[1] }) => adminApi.createBranch(tenantId, data), [[...TENANTS]]);
export const useDeleteBranch = mutation(({ tenantId, branchId }: { tenantId: string; branchId: string }) => adminApi.deleteBranch(tenantId, branchId), [[...TENANTS]]);

export const useTenantFeatures = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...TENANTS, id, "features"], () => adminApi.tenantFeatures(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });

export const useTenantLimits = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...TENANTS, id, "limits"], () => adminApi.tenantLimits(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });

export const useFeatureDirectory = (filters: Record<string, string> = {}, opts?: QueryOpts) => useQ(["admin", "features", "directory", filters], () => adminApi.featureDirectory(filters), (r) => r.data, opts);
export const useFeatureDetail = (key: string, opts?: QueryOpts) => useQ(["admin", "features", "detail", key], () => adminApi.featureDetail(key), (r) => r.data, opts);
export const useUpdateFeature = mutation(({ key, data }: { key: string; data: Parameters<typeof adminApi.updateFeature>[1] }) => adminApi.updateFeature(key, data), [["admin", "features"]]);
export const useFeatureControl = (key: string, opts?: QueryOpts) => useQ(["admin", "features", "control", key], () => adminApi.featureControl(key), (r) => r.data, opts);
const FEATURES = [["admin", "features"]];
export const useSetFeatureStatus = mutation(({ key, data }: { key: string; data: Parameters<typeof adminApi.setFeatureStatus>[1] }) => adminApi.setFeatureStatus(key, data), FEATURES);
export const useCancelFeatureSchedule = mutation(({ key, reason }: { key: string; reason: string }) => adminApi.cancelFeatureSchedule(key, reason), FEATURES);
export const useSetFeatureRollout = mutation(({ key, percent, reason }: { key: string; percent: number; reason: string }) => adminApi.setFeatureRollout(key, percent, reason), FEATURES);
export const useSetFeatureKill = mutation(({ key, on, reason, confirmKey }: { key: string; on: boolean; reason: string; confirmKey?: string }) => adminApi.setFeatureKill(key, on, reason, confirmKey), FEATURES);
export const useSetFeatureActions = mutation(({ key, actions, reason }: { key: string; actions: Parameters<typeof adminApi.setFeatureActions>[1]; reason: string }) => adminApi.setFeatureActions(key, actions, reason), FEATURES);
export const useAddFeatureCohort = mutation(({ key, type, id }: { key: string; type: Parameters<typeof adminApi.addFeatureCohort>[1]; id: string }) => adminApi.addFeatureCohort(key, type, id), FEATURES);
export const useRemoveFeatureCohort = mutation(({ key, memberId }: { key: string; memberId: string }) => adminApi.removeFeatureCohort(key, memberId), FEATURES);
export const useSetFeatureSettings = mutation(({ key, data }: { key: string; data: Parameters<typeof adminApi.setFeatureSettings>[1] }) => adminApi.setFeatureSettings(key, data), FEATURES);
export const useSetFeatureOverride = mutation(({ key, tenantId, data }: { key: string; tenantId: string; data: Parameters<typeof adminApi.setFeatureOverride>[2] }) => adminApi.setFeatureOverride(key, tenantId, data), FEATURES);
export const useRemoveFeatureOverride = mutation(({ key, tenantId, reason }: { key: string; tenantId: string; reason: string }) => adminApi.removeFeatureOverride(key, tenantId, reason), FEATURES);
export const usePreviewBulkChange = mutation((data: Parameters<typeof adminApi.previewBulkChange>[0]) => adminApi.previewBulkChange(data), []);
export const useApplyBulkChange = mutation((data: Parameters<typeof adminApi.applyBulkChange>[0]) => adminApi.applyBulkChange(data), FEATURES);
export const useFeatureAccess = (tenantId: string | undefined, userId?: string, opts?: QueryOpts) =>
  useQ(["admin", "features", "access", tenantId, userId ?? "member"], () => adminApi.featureAccess(tenantId!, userId), (r) => r.data, { ...opts, enabled: !!tenantId && (opts?.enabled ?? true) });
export const useFeatureChanges = (page: number, pageSize: number, scope: string, opts?: QueryOpts) => useQ(["admin", "features", "changes", page, pageSize, scope], () => adminApi.featureChanges(page, pageSize, scope), (r) => r.data, opts);
export const useIndustryModules = (opts?: QueryOpts) => useQ(["admin", "industry-modules"], () => adminApi.industryModules(), (r) => r.data, opts);
export const useSaveIndustryModules = mutation((data: Parameters<typeof adminApi.saveIndustryModules>[0]) => adminApi.saveIndustryModules(data), [["admin", "industry-modules"]]);
export const useApplyIndustryModules = mutation((data: Parameters<typeof adminApi.applyIndustryModules>[0]) => adminApi.applyIndustryModules(data), [["admin", "industry-modules"], [...TENANTS], ["admin", "features"]]);
export const useIndustryMovePreview = (tenantId: string | undefined, industry: string, businessKind: string, opts?: QueryOpts) =>
  useQ(["admin", "industry-modules", "move", tenantId, industry, businessKind], () => adminApi.previewIndustryMove(tenantId!, industry, businessKind), (r) => r.data, { ...opts, enabled: !!tenantId && (opts?.enabled ?? true) });
export const useMoveIndustry = mutation(({ tenantId, data }: { tenantId: string; data: Parameters<typeof adminApi.moveIndustry>[1] }) => adminApi.moveIndustry(tenantId, data), [["admin", "industry-modules"], [...TENANTS], ["admin", "features"]]);
const INDUSTRY_KEYS: unknown[][] = [["admin", "industries"], ["admin", "industry-modules"]];
export const useIndustryCatalogue = (opts?: QueryOpts) => useQ(["admin", "industries"], () => adminApi.industries(), (r) => r.data, opts);
export const useAddIndustry = mutation((data: Parameters<typeof adminApi.addIndustry>[0]) => adminApi.addIndustry(data), INDUSTRY_KEYS);
export const useUpdateIndustry = mutation(({ value, data }: { value: string; data: Parameters<typeof adminApi.updateIndustry>[1] }) => adminApi.updateIndustry(value, data), INDUSTRY_KEYS);
export const useDeleteIndustry = mutation((value: string) => adminApi.deleteIndustry(value), INDUSTRY_KEYS);
export const useAddKind = mutation(({ industry, data }: { industry: string; data: Parameters<typeof adminApi.addKind>[1] }) => adminApi.addKind(industry, data), INDUSTRY_KEYS);
export const useUpdateKind = mutation(({ industry, kind, data }: { industry: string; kind: string; data: Parameters<typeof adminApi.updateKind>[2] }) => adminApi.updateKind(industry, kind, data), INDUSTRY_KEYS);
export const useDeleteKind = mutation(({ industry, kind }: { industry: string; kind: string }) => adminApi.deleteKind(industry, kind), INDUSTRY_KEYS);
export const useFeatureTree = (opts?: QueryOpts) => useQ(["admin", "features", "tree"], () => adminApi.featureTree(), (r) => r.data, opts);
export const useFeatureItemHistory = (key: string | null, opts?: QueryOpts) => useQ(["admin", "features", "item-history", key], () => adminApi.featureItemHistory(key!), (r) => r.data, { ...opts, enabled: !!key && (opts?.enabled ?? true) });
export const useUpdateFeatureItem = mutation(({ key, data }: { key: string; data: Parameters<typeof adminApi.updateFeatureItem>[1] }) => adminApi.updateFeatureItem(key, data), [["admin", "features"]]);
export const useTenantFeatureItems = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...TENANTS, id, "feature-items"], () => adminApi.tenantFeatureItems(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });
export const useSetTenantFeatureItem = mutation(({ tenantId, key, restricted, reason }: { tenantId: string; key: string; restricted: boolean; reason?: string }) => adminApi.setTenantFeatureItem(tenantId, key, { restricted, reason }), [[...TENANTS], ["admin", "features"]]);
export const useSetTenantFeatures = mutation(({ tenantId, features }: { tenantId: string; features: Record<string, boolean> }) => adminApi.setTenantFeatures(tenantId, { features }), [[...TENANTS]]);
export const useResetTenantFeatures = mutation((tenantId: string) => adminApi.resetTenantFeatures(tenantId), [[...TENANTS]]);
export const useSetTenantLimits = mutation(({ tenantId, data }: { tenantId: string; data: Parameters<typeof adminApi.setTenantLimits>[1] }) => adminApi.setTenantLimits(tenantId, data), [[...TENANTS]]);
export const useSetUserPassword = mutation(({ tenantId, userId, password, requireChange }: { tenantId: string; userId: string; password: string; requireChange: boolean }) => adminApi.setUserPassword(tenantId, userId, password, requireChange), [[...TENANTS]]);
export const useResetUserPassword = mutation(({ tenantId, userId }: { tenantId: string; userId: string }) => adminApi.sendRecoveryLink(tenantId, userId), [[...TENANTS]]);

// ── Platform currency ───────────────────────────────────────────────────────────────────────────

// Platform (super-admin): reporting currency + platform-wide rates.
export const usePlatformCurrencySettings = (opts?: QueryOpts) =>
  useQ([...CURRENCY_KEY, "platform", "settings"], () => currencyApi.adminSettings(), (r) => r.data, opts);

export const useSetReportingCurrency = mutation(
  (currency: string) => currencyApi.setReportingCurrency(currency),
  [[...CURRENCY_KEY], [...ADMIN_ANALYTICS], [...ADMIN_STATS]],
);

export const useAdminExchangeRates = (page = 1, pageSize = 20, opts?: QueryOpts) =>
  useQ([...CURRENCY_KEY, "platform", "rates", page, pageSize], () => currencyApi.adminListRates(page, pageSize), (r) => r.data, opts);

export const useAdminCreateExchangeRate = mutation(
  (d: Parameters<typeof currencyApi.adminCreateRate>[0]) => currencyApi.adminCreateRate(d),
  [[...CURRENCY_KEY], [...ADMIN_ANALYTICS]],
);

// ── Pesaa AI (platform settings and usage) ─────────────────────────────────────────────────────

// Super-admin
export const useAiAdminSettings = (opts?: QueryOpts) => useQ([...AI_KEY, "admin", "settings"], () => aiApi.adminSettings(), (r) => r.data, opts);
export const useUpdateAiSettings = mutation(
  (d: Parameters<typeof aiApi.updateAdminSettings>[0]) => aiApi.updateAdminSettings(d),
  [[...AI_KEY]],
);
export const useAiAdminUsage = (days = 30, opts?: QueryOpts) => useQ([...AI_KEY, "admin", "usage", days], () => aiApi.adminUsage(days), (r) => r.data, opts);


export const useFeatureFlags = (opts?: QueryOpts) =>
  useQ(["admin", "features"], () => adminApi.listFeatures(), (r) => r.data, opts);

export const usePlatformAuditLogs = (page = 1, pageSize = 100, opts?: QueryOpts) =>
  useQ(["admin", "audit-logs", page, pageSize], () => adminApi.platformAuditLogs(page, pageSize), (r) => r.data, opts);


// Authoritative platform subscription billing (separate from ERP sales invoices).
import { createBillingApi, type BillingKind, type BillingFilters, type ChangePlanInput, type SubscriptionActionInput, type BillingPlan, type BillingSettings } from "./billing";
export const billingApi = createBillingApi("/admin/billing");
const BILLING = ["platform-billing"];
export const useBillingRecords = <K extends BillingKind>(kind: K, filters: BillingFilters, enabled = true) => useQ([...BILLING, kind, filters], () => billingApi.records(kind, filters), r => r.data, { enabled });
export const useBillingOverview = (tenantId?: string) => useQ([...BILLING, "overview", tenantId], () => billingApi.overview(tenantId), r => r.data);
export const useBillingDetail = <K extends BillingKind>(kind: K, id: string) => useQ([...BILLING, kind, id], () => billingApi.detail(kind, id), r => r.data, { enabled: !!id });
export const useBillingMethods = () => useQ([...BILLING, "methods"], () => billingApi.methods(), r => r.data);
export const useBillingPreview = mutation((v: { data: ChangePlanInput; tenantId?: string }) => billingApi.preview(v.data, v.tenantId), []);
export const useBillingConfirm = mutation((v: { quoteId: string; key: string; tenantId?: string }) => billingApi.confirm(v.quoteId, v.key, v.tenantId), [BILLING, [...TENANTS], [...ADMIN_STATS], ["admin", "usage-breakdown"], ["tenant-entitlements"]]);
export const useBillingAction = mutation((v: { data: SubscriptionActionInput; key: string; tenantId?: string }) => billingApi.action(v.data, v.key, v.tenantId), [BILLING]);
export const useBillingPay = mutation((v: { id: string; phone: string; provider: string; key: string }) => billingApi.pay(v.id, v.phone, v.provider, v.key), [BILLING]);
export const useBillingRefresh = mutation((reference: string) => billingApi.refresh(reference), [BILLING]);
export const useBillingSavePlan = mutation((v: { data: Omit<BillingPlan, "id" | "version"> & { expected_version?: number }; key: string; id?: string }) => billingApi.savePlan(v.data, v.key, v.id), [BILLING]);
export const useBillingSettings = () => useQ([...BILLING, "settings"], () => billingApi.settings(), r => r.data);
export const useBillingSaveSettings = mutation((v: BillingSettings) => billingApi.saveSettings(v), [BILLING]);
export const useBillingReport = (filters: BillingFilters) => useQ([...BILLING, "report", filters], () => billingApi.report(filters), r => r.data);

export const useBillingRefunds = (filters: BillingFilters) => useQ([...BILLING, "refunds", filters], () => billingApi.refunds(filters), r => r.data);
export const useBillingRefund = mutation((v: { reference: string; amount: number; reason: string; key: string }) => billingApi.refund(v.reference, v.amount, v.reason, v.key), [BILLING]);
export const useBillingRefreshRefund = mutation((reference: string) => billingApi.refreshRefund(reference), [BILLING]);

export const useBillingHistory = (id: string, page: number) => useQ([...BILLING, "history", id, page], () => billingApi.history(id, page), r => r.data, { enabled: !!id });

// Platform Usage drill-downs — each page keeps its own page/search/period in the query key.
export const useUsageEngagement = (category: EngagementCategory, f: EngagementQuery, opts?: QueryOpts) =>
  useQ(["admin", "usage", "engagement", category, f], () => adminApi.usageEngagement(category, f), (r) => r.data, opts);
export const useUsageModule = (key: string, period: UsagePeriod, f: { page: number; q: string; status: string }, opts?: QueryOpts) =>
  useQ(["admin", "usage", "module", key, period, f], () => adminApi.usageModule(key, period, f), (r) => r.data, opts);
export const useUsageSales = (currency: string, period: UsagePeriod, f: { page: number; q: string }, opts?: QueryOpts) =>
  useQ(["admin", "usage", "sales", currency, period, f], () => adminApi.usageSales(currency, period, f), (r) => r.data, opts);
export const useUsageTenant = (id: string, opts?: QueryOpts) =>
  useQ(["admin", "usage", "tenant", id], () => adminApi.usageTenant(id), (r) => r.data, opts);

const OPS = [["admin", "tenant-ops"]] as unknown as unknown[][];
export const useTenantOwnership = (id: string, opts?: QueryOpts) => useQ(["admin", "tenant-ops", "ownership", id], () => adminApi.ownership(id), (r) => r.data, opts);
export const useTransferOwnership = mutation(({ id, body }: { id: string; body: Parameters<typeof adminApi.transferOwnership>[1] }) => adminApi.transferOwnership(id, body), [...OPS, [...TENANTS], ["admin", "users"]]);
export const useTenantNotifications = (id: string, opts?: QueryOpts) => useQ(["admin", "tenant-ops", "notifications", id], () => adminApi.notifications(id), (r) => r.data, opts);
export const useSendTenantNotification = mutation(({ id, body }: { id: string; body: Parameters<typeof adminApi.sendNotification>[1] }) => adminApi.sendNotification(id, body), OPS);
export const useTenantExports = (id: string, opts?: QueryOpts) => useQ(["admin", "tenant-ops", "exports", id], () => adminApi.exports(id), (r) => r.data, opts);
export const useRequestTenantExport = mutation(({ id, body }: { id: string; body: Parameters<typeof adminApi.requestExport>[1] }) => adminApi.requestExport(id, body), OPS);
export const useArchiveRequests = (id: string, opts?: QueryOpts) => useQ(["admin", "tenant-ops", "archive", id], () => adminApi.archiveRequests(id), (r) => r.data, opts);
export const useRequestArchive = mutation(({ id, body }: { id: string; body: Parameters<typeof adminApi.requestArchive>[1] }) => adminApi.requestArchive(id, body), [...OPS, [...TENANTS]]);
export const useDecideArchive = mutation(({ id, requestId, action, note }: { id: string; requestId: string; action: "approve" | "reject" | "cancel"; note?: string }) => adminApi.decideArchive(id, requestId, action, note), [...OPS, [...TENANTS], [...ADMIN_STATS], [...ADMIN_ANALYTICS]]);


export const useEmployeeAccess = (tenantId: string, userId: string) =>
  useQ(["employee-access", tenantId, userId], () => adminApi.employeeAccess(tenantId, userId), (r) => r.data, { enabled: !!userId });

export function useSetEmployeeFeature() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ tenantId, userId, module, enabled }: { tenantId: string; userId: string; module: string; enabled: boolean }) => adminApi.setEmployeeFeature(tenantId, userId, module, enabled),
    onSuccess: (result, input) => { qc.setQueryData(["employee-access", input.tenantId, input.userId], result); },
  });
}


const TEAM_KEYS = [[...TENANTS], ["employee-access"], ["team"]];
export const useTeamUsers = (id:string, page:number, search:string, status:string, role:string) => useQ(["team",id,"users",page,search,status,role],()=>adminApi.teamUsers(id,page,search,status,role),r=>r.data,{placeholderData:undefined});
export const useTeamUser = (id:string, userId:string) => useQ(["team",id,userId,"details"],()=>adminApi.teamUser(id,userId),r=>r.data,{enabled:!!userId,placeholderData:undefined});
export const useTeamPermissions = (id:string, userId:string) => useQ(["team",id,userId,"permissions"],()=>adminApi.teamPermissions(id,userId),r=>r.data,{enabled:!!userId,placeholderData:undefined});
export const useTeamActivity = (id:string,userId:string,page:number) => useQ(["team",id,userId,"activity",page],()=>adminApi.teamActivity(id,userId,page),r=>r.data,{enabled:!!userId,placeholderData:undefined});
export const useTeamOptions = (id:string,kind:"roles"|"branches"|"departments",page:number) => useQ(["team",id,"options",kind,page],async()=>{
  const result = kind === "roles" ? await adminApi.tenantRoles(id,page) : kind === "branches" ? await adminApi.tenantBranches(id,page) : await adminApi.tenantDepartments(id,page);
  return {...result,data:{...result.data,items:result.data.items.map(item=>({id:item.id,name:item.name}))}};
},r=>r.data,{placeholderData:undefined});
export const useInviteTeamUser = mutation(({tenantId,data}:{tenantId:string;data:Parameters<typeof adminApi.inviteTeamUser>[1]})=>adminApi.inviteTeamUser(tenantId,data),TEAM_KEYS);
export const useUpdateTeamUser = mutation(({tenantId,userId,data}:{tenantId:string;userId:string;data:Parameters<typeof adminApi.updateTeamUser>[2]})=>adminApi.updateTeamUser(tenantId,userId,data),TEAM_KEYS);
export const useSetTeamStatus = mutation(({tenantId,userId,active}:{tenantId:string;userId:string;active:boolean})=>adminApi.setTeamStatus(tenantId,userId,active),TEAM_KEYS);
export const useSaveTeamPermissions = mutation(({tenantId,userId,data}:{tenantId:string;userId:string;data:Parameters<typeof adminApi.saveTeamPermissions>[2]})=>adminApi.saveTeamPermissions(tenantId,userId,data),TEAM_KEYS);
export const useRemoveTeamUser = mutation(({tenantId,userId}:{tenantId:string;userId:string})=>adminApi.removeTeamUser(tenantId,userId),TEAM_KEYS);
export const useTeamRolePermissions = (id:string,roleId:string) => useQ(["team",id,"role",roleId,"permissions"],()=>adminApi.teamRolePermissions(id,roleId),r=>r.data,{enabled:!!roleId,placeholderData:undefined});
export const useSaveTeamRolePermissions = mutation(({tenantId,roleId,data}:{tenantId:string;roleId:string;data:Parameters<typeof adminApi.saveTeamRolePermissions>[2]})=>adminApi.saveTeamRolePermissions(tenantId,roleId,data),TEAM_KEYS);


// ── Data Management ──────────────────────────────────────────────────────────
const DM = ["data-management"] as const;
export const useDmMe = () => useQ([...DM, "me"], () => dmApi.me(), (r) => r.data, { staleTime: 60_000 });
export const useDmBusinesses = (q: DmBusinessQuery, opts?: QueryOpts) => useQ([...DM, "businesses", q], () => dmApi.businesses(q), (r) => r.data, opts);
export const useDmFacets = (opts?: QueryOpts) => useQ([...DM, "facets"], () => dmApi.facets(), (r) => r.data, { staleTime: 5 * 60_000, ...opts });
export const useDmMeta = (opts?: QueryOpts) => useQ([...DM, "meta"], () => dmApi.meta(), (r) => r.data, { staleTime: 10 * 60_000, ...opts });
export const useDmSummary = (opts?: QueryOpts) => useQ([...DM, "summary"], () => dmApi.summary(), (r) => r.data, { staleTime: 30_000, ...opts });
export const useDmDayActivity = (tenantId: string | undefined, date: string) => useQ([...DM, "day", tenantId, date], () => dmApi.dayActivity(tenantId!, date), (r) => r.data, { enabled: !!tenantId && !!date });
export const useDmBusiness = (id: string | undefined) => useQ([...DM, "business", id], () => dmApi.business(id!), (r) => r.data, { enabled: !!id });
export const useDmModules = (tenantId: string | undefined) => useQ([...DM, "modules", tenantId], () => dmApi.modules(tenantId!), (r) => r.data, { enabled: !!tenantId });
export const useDmModuleInfo = (module: string | undefined) => useQ([...DM, "module", module], () => dmApi.moduleInfo(module!), (r) => r.data, { enabled: !!module, staleTime: 5 * 60_000 });
export const useDmFilterOptions = (tenantId: string | undefined, module: string | undefined) => useQ([...DM, "options", tenantId, module], () => dmApi.filterOptions(tenantId!, module!), (r) => r.data, { enabled: !!tenantId && !!module, staleTime: 60_000 });
export const useDmRecords = (tenantId: string | undefined, module: string | undefined, body: { filters: DmFilters; page: number; page_size: number; sort?: string; descending: boolean }) =>
  useQ([...DM, "records", tenantId, module, body], () => dmApi.records(tenantId!, module!, body), (r) => r.data, { enabled: !!tenantId && !!module });
export const useDmRecord = (tenantId: string | undefined, module: string | undefined, id: string | undefined) => useQ([...DM, "record", tenantId, module, id], () => dmApi.record(tenantId!, module!, id!), (r) => r.data, { enabled: !!tenantId && !!module && !!id });
// While an operation runs, look at it again every two seconds; otherwise leave it alone.
export const useDmOperation = (id: string | undefined) => useQuery({
  queryKey: [...DM, "operation", id], queryFn: () => dmApi.operation(id!), select: (r) => r.data, enabled: !!id,
  refetchInterval: (query) => (query.state.data?.data.status === "Executing" ? 2000 : false),
});
export const useDmItems = (id: string | undefined, page: number, outcome?: string) => useQ([...DM, "items", id, page, outcome ?? ""], () => dmApi.items(id!, page, outcome), (r) => r.data, { enabled: !!id });
export const useDmHistory = (page: number, f: DmHistoryFilters, opts?: QueryOpts) => useQ([...DM, "history", page, f], () => dmApi.history(page, f), (r) => r.data, opts);
export const useDmRequests = (q: DmRequestQuery = {}) => useQ([...DM, "requests", q], () => dmApi.requests(q), (r) => r.data);
export const useDmRecovery = (tenantId: string | undefined) => useQ([...DM, "recovery", tenantId], () => dmApi.recovery(tenantId!), (r) => r.data, { enabled: !!tenantId });
export const useDmSavedFilters = (module?: string) => useQ([...DM, "saved", module ?? ""], () => dmApi.savedFilters(module), (r) => r.data);
export const useDmPrepare = mutation((v: { tenantId: string; module: string; operation: DmOperation; selection?: DmSelection | null; payload?: Record<string, unknown> }) =>
  dmApi.prepare(v.tenantId, { module: v.module, operation: v.operation, selection: v.selection, payload: v.payload }), [[...DM, "history"]]);
export const useDmPrepareRequest = mutation((id: string) => dmApi.prepareRequest(id), [[...DM]]);
export const useDmRejectRequest = mutation((v: { id: string; note: string }) => dmApi.rejectRequest(v.id, v.note), [[...DM]]);
export const useDmSubmit = mutation((v: { id: string; reason: string; attest?: boolean; ownerRequest?: boolean }) => dmApi.submit(v.id, v.reason, v.attest, v.ownerRequest), [[...DM]]);
export const useDmResetOptions = (tenantId: string | undefined) => useQ([...DM, "reset-options", tenantId], () => dmApi.resetOptions(tenantId!), (r) => r.data, { enabled: !!tenantId });
export const useDmExportLink = mutation((opId: string) => dmApi.exportLink(opId), []);
export const useDmDecide = mutation((v: { id: string; approve: boolean; note?: string }) => dmApi.decide(v.id, v.approve, v.note), [[...DM]]);
export const useDmExecute = mutation((v: { id: string; key: string; confirm?: { business_name: string; reference: string } }) => dmApi.execute(v.id, v.key, v.confirm), [[...DM]]);
export const useDmApproveAndRun = mutation((v: { id: string; reason?: string; attest?: boolean; ownerRequest?: boolean; key: string; confirm: { business_name: string; reference: string } }) =>
  dmApi.approveAndRun(v.id, { reason: v.reason, attest_test_data: v.attest, attest_owner_request: v.ownerRequest, idempotency_key: v.key, confirm: v.confirm }), [[...DM]]);
export const useDmApproveAndRunBatch = mutation((v: { ids: string[]; phrase: string }) => dmApi.approveAndRunBatch(v.ids, v.phrase), [[...DM]]);
export const useDmSettings = () => useQ([...DM, "settings"], () => dmApi.settings(), (r) => r.data);
export const useDmSaveSettings = mutation((v: boolean) => dmApi.saveSettings(v), [[...DM]]);
export const useDmCancel = mutation((id: string) => dmApi.cancel(id), [[...DM]]);
export const useDmSaveFilter = mutation((v: { module: string; name: string; tenant_id?: string; filters: DmFilters }) => dmApi.saveFilter(v), [[...DM, "saved"]]);
export const useDmDeleteFilter = mutation((id: string) => dmApi.deleteFilter(id), [[...DM, "saved"]]);

// ── Email problems (emails that were refused or bounced) ─────────────────────

const EMAIL_PROBLEMS = ["admin", "email-problems"] as const;

export const useEmailProblems = (page: number, pageSize: number, filters: EmailProblemFilters, opts?: QueryOpts) =>
  useQ([...EMAIL_PROBLEMS, "list", page, pageSize, filters], () => emailProblemsApi.list(page, pageSize, filters), (r) => r.data, opts);
export const useEmailProblemSummary = (opts?: QueryOpts) =>
  useQ([...EMAIL_PROBLEMS, "summary"], () => emailProblemsApi.summary(), (r) => r.data, { refetchInterval: 120_000, ...opts });
export const useCheckEmailProblems = mutation(() => emailProblemsApi.check(), [[...EMAIL_PROBLEMS]]);
export const useResolveEmailProblem = mutation(({ id, note }: { id: string; note: string }) => emailProblemsApi.resolve(id, note), [[...EMAIL_PROBLEMS]]);
export const useReopenEmailProblem = mutation(({ id }: { id: string }) => emailProblemsApi.reopen(id), [[...EMAIL_PROBLEMS]]);
export const useResendEmailProblem = mutation(({ id }: { id: string }) => emailProblemsApi.resend(id), [[...EMAIL_PROBLEMS]]);
export const useCorrectEmailProblem = mutation(
  ({ id, body }: { id: string; body: Parameters<typeof emailProblemsApi.correctEmail>[1] }) => emailProblemsApi.correctEmail(id, body),
  [[...EMAIL_PROBLEMS], [...TENANTS], ["admin", "users"]],
);
