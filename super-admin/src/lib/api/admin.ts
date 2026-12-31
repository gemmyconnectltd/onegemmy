import { request, qs, downloadFile, downloadFilePost } from "./client";
import type { PaginatedResponse, SingleResponse } from "./types";

/** Attached only by listTenants (one batched query per page, not per tenant —
 *  see _tenant_usage_map on the backend) — absent on single-tenant fetches. */
export interface AdminTenantUsage {
  users: number;
  orders: number;
  completed_orders: number;
  revenue: number;
  products: number;
  last_active_at: string | null;
}

/** Who may choose the salesperson, who they see, and which levels may be credited with a sale (levels: 0 owner, 1 administrator /
 * general manager, 2 branch manager, 3 other managers, 4 supervisor, 5 everyone else). */
export interface SalespersonRules {
  who_picks: "owner" | "managers" | "permission";
  listed: "everyone" | "owner_and_below" | "below";
  creditable_levels: number[];
}

export interface AdminTenant {
  id: string;
  name: string;
  /** PESAA Business Identification Code (PSA-YYYYMMDD-XXXX): issued by the server, read-only. */
  business_code?: string | null;
  /** The business's own contact email (receipts, invoices). */
  email?: string | null;
  slug: string;
  is_active: boolean;
  archived_at?: string | null;
  suspended_at?: string | null;
  suspension_reason?: string | null;
  reactivated_at?: string | null;
  subscription_plan: string;
  subscription_status: string;
  currency: string;
  vat_enabled: boolean;
  multi_branch: boolean;
  /** Pesaa-only switch: different prices per branch and hiding products in some branches. */
  branch_pricing?: boolean;
  /** Whether the business's owner may switch branch prices on and off themselves (default true). */
  branch_pricing_self_service?: boolean;
  /** Pesaa-only switch: selling at wholesale (wholesale prices, the POS Retail/Wholesale switch). Off by default. */
  wholesale?: boolean;
  /** Pesaa-only switch: manufacturing sale options (one product sold as a Refill or with a New container). Off by default. */
  sale_options?: boolean;
  /** Pesaa-only switch: Pesaa Shop, the business's public online shop (<slug>.shop.pesaa.io). Off by default. */
  online_shop?: boolean;
  /** Pesaa-only switch: choosing the salesperson at the POS (owners and pos:assign_salesperson). Off unless a business asks. */
  pos_salesperson_picker?: boolean;
  /** Pesaa-only: how the POS salesperson picker works for this business (see backend SalespersonRules). */
  pos_salesperson_rules?: SalespersonRules;
  logo_url: string | null;
  website: string | null;
  phone: string | null;
  address: string | null;
  city: string | null;
  country: string | null;
  created_at: string | null;
  business_type: string | null;
  industry: string | null;
  business_category: string | null;
  employee_count: string | null;
  business_location: string | null;
  heard_about: string | null;
  referral_code: string | null;
  /** How the business asked to be contacted first (chosen at registration). */
  preferred_contact?: "email" | "phone" | "whatsapp" | "all";
  usage?: AdminTenantUsage;
}

/** A tenant that registered itself but hasn't been approved yet is
 *  distinguished from one an admin suspended after the fact — both are
 *  `is_active: false`, but only the former has `subscription_status: "pending"`. */
export function tenantStatusLabel(t: Pick<AdminTenant, "is_active" | "subscription_status" | "archived_at">): "Active" | "Pending Approval" | "Suspended" | "Archived" {
  if (t.archived_at) return "Archived";
  if (t.is_active) return "Active";
  return t.subscription_status === "pending" ? "Pending Approval" : "Suspended";
}

export interface AdminTenantStats {
  users: number;
  orders: number;
  completed_orders: number;
  revenue: number;
  products: number;
  customers: number;
  expenses: number;
  stock_value: number;
}

export interface TenantLocationBranch { id: string; name: string; location: string | null; status: string; users: number; warehouses: number; created_at: string | null }
export interface TenantLocationWarehouse {
  id: string; code: string; name: string; branch_id: string | null; branch_name: string | null; is_active: boolean; is_default: boolean; address: string | null;
  products: number; units: number; stock_value: number; created_at: string | null;
}
export interface TenantLocations { branches: TenantLocationBranch[]; warehouses: TenantLocationWarehouse[] }

export type TenantRecordSection =
  | "sales" | "customers" | "inventory" | "purchases" | "payments" | "debts"
  | "expenses" | "accounting" | "approvals" | "activity";

export interface AdminTenantRecord {
  id: string;
  section: string;
  reference: string | null;
  title: string | null;
  status: string | null;
  recorded_at: string | null;
  counterparty: string | null;
  amount: number | string | null;
  currency: string | null;
  detail: string | null;
}

export interface TenantRecordFilters {
  q?: string;
  status?: string;
  date_from?: string;
  date_to?: string;
}

export interface AdminPlatformStats {
  /** Tenant sales volume converted to `reporting_currency` — not PESAA's own revenue. */
  reporting_currency?: string;
  revenue_by_currency?: Record<string, number>;
  trial_tenants?: number;
  cancelled_tenants?: number;
  total_tenants: number;
  active_tenants: number;
  suspended_tenants: number;
  total_users: number;
  total_orders: number;
  completed_orders: number;
  total_revenue: number;
  total_products: number;
  plans: Record<string, number>;
  plan_names?: Record<string, string>;
  monthly_signups: { month: string; count: number }[];
}

export interface AdminTenantAnalytics {
  by_country: { name: string; value: number }[];
  /** Every country with at least one user: users and businesses in it ("Unknown" = businesses with no country set). */
  users_by_country: { name: string; users: number; businesses: number }[];
  by_industry: { name: string; value: number }[];
  by_business_type: { name: string; value: number }[];
  by_heard_about: { name: string; value: number }[];
  by_status: { name: string; value: number }[];
  by_plan: { name: string; value: number }[];
  monthly_signups: { month: string; count: number }[];
}

export interface AdminFeatureUsageModule {
  key: string;
  label: string;
  tenants_using: number;
  total_records: number;
  adoption_pct: number;
}

export interface TopValue { name: string; count: number; percent: number }
/** Market-research figures for the businesses a set of filters selects. */
export interface TenantMarketSummary {
  total: number; new_30_days: number; previous_30_days: number;
  top_industry: TopValue | null; top_country: TopValue | null; top_size: TopValue | null; top_business_type: TopValue | null;
  paying: { count: number; percent: number }; recording_sales: { count: number; percent: number };
}
export interface FilterValue { value: string; count: number }
/** Every value a business can be filtered by, with how many businesses have it. */
export interface TenantFilterOptions { industries: FilterValue[]; sizes: FilterValue[]; countries: FilterValue[]; business_types: FilterValue[]; heard_about: FilterValue[]; plans: FilterValue[] }

export interface AdminFeatureUsage {
  total_tenants: number;
  modules: AdminFeatureUsageModule[];
}

export interface AdminUsageSummary {
  revenue_by_currency: Record<string, number>;
  reporting_currency?: string;
  total_tenants: number;
  engaged_tenants: number;
  dormant_tenants: number;
  active_30d: number;
  avg_users_per_tenant: number;
  avg_orders_per_tenant: number;
  total_orders: number;
  total_users: number;
  total_products: number;
  total_revenue: number;
}

export interface AdminEngagementTier {
  tier: "dormant" | "light" | "moderate" | "heavy";
  tenants: number;
}

export interface AdminPlanUsage {
  plan_name?: string;
  revenue_by_currency: Record<string, number>;
  plan: string;
  tenants: number;
  users: number;
  orders: number;
  completed_orders: number;
  revenue: number;
  products: number;
}

export interface AdminUsageTopTenant {
  id: string;
  name: string;
  slug: string;
  subscription_plan: string;
  currency: string;
  is_active: boolean;
  users: number;
  orders: number;
  completed_orders: number;
  revenue: number;
  products: number;
  last_active_at: string | null;
}

export interface AdminUsageBreakdown {
  summary: AdminUsageSummary;
  engagement: AdminEngagementTier[];
  by_plan: AdminPlanUsage[];
  top_tenants: AdminUsageTopTenant[];
}

// ── Platform Usage drill-downs ──
export type UsagePeriod = "30" | "90" | "365" | "all";
export type EngagementCategory = "dormant" | "light" | "moderate" | "heavy";
export interface UsageTenantRow { id: string; name: string; slug: string; plan: string; status: "active" | "pending" | "suspended"; subscription_status: string; users: number; currency: string }
export interface UsagePage<Row, Summary> { data: { items: Row[]; total: number; page: number; page_size: number; summary: Summary }; message: string }
export interface EngagementRow extends UsageTenantRow { orders: number; last_activity: string | null; category: EngagementCategory }
export interface ModuleUsageRow extends UsageTenantRow { records: number; tier: EngagementCategory; last_activity: string | null }
export interface ModuleUsageSummary {
  module: { key: string; label: string; description: string }; period: UsagePeriod;
  kpis: { total_tenants: number; tenants_using: number; adoption_pct: number; total_records: number; active_tenants_in_period: number; records_in_period: number };
  engagement_mix: Record<EngagementCategory, number> | null;
  trend: { month: string; new_adopters: number; tenants_using: number }[];
}
export interface CurrencySalesRow { id: string; name: string; slug: string; plan: string; status: string; currency: string; sales: number; orders: number }
export interface CurrencySalesSummary {
  currency: string; period: UsagePeriod; grouping: "day" | "month";
  kpis: { total_sales: number; transactions: number; average_order_value: number; selling_tenants: number };
  trend: { date: string; sales: number; orders: number }[];
}
export interface TenantUsageDetail {
  tier: EngagementCategory; tier_definition: string; orders: number; users: number;
  modules: { key: string; label: string; enabled: boolean | null; used: boolean; records: number; last_activity: string | null }[];
  recent_activity: { id: string; action: string; summary: string; actor: string | null; created_at: string | null }[];
}
export interface EngagementQuery { page: number; q: string; status: string; sort: string; dir: string }

// ── Tenant lifecycle ──
export interface NotificationInput { kind: "announcement" | "billing" | "maintenance" | "security"; audience: "owner" | "admins" | "selected" | "all"; user_ids: string[]; subject: string; message: string; action_url?: string }
export interface NotificationRecord { id: string; kind: string; audience: string; subject: string; status: string; recipients: number; sent: number; failed: number; created_at: string }
export interface ExportInput { categories: string[]; fmt: "csv" | "xlsx" | "zip"; date_from?: string; date_to?: string }
export interface ExportRecord { id: string; categories: string[]; format: string; requested_by: string | null; created_at: string; downloads: number; last_downloaded_at: string | null }
export interface ArchiveRequest { id: string; status: "pending" | "executed" | "rejected" | "cancelled"; reason: string; requested_by_id: string | null; requested_by: string | null; created_at: string; decided_at: string | null; decision_note: string | null; checks: { warnings?: string[]; completed_orders?: number; last_export_at?: string | null } }
export interface ArchiveOverview { archived_at: string | null; requests: ArchiveRequest[] }

export interface OwnerPerson { id: string; full_name: string; email: string; is_active: boolean; last_login: string | null }
export interface TenantOwnership {
  owners: OwnerPerson[];
  history: { at: string | null; by: string | null; from_email: string | null; to_email: string | null; new_account: boolean; previous_owner: "admin" | "deactivated" | null; reason: string | null }[];
}
export interface OwnershipTransferInput {
  new_owner_email: string; new_owner_name?: string; from_user_id?: string; previous_owner: "admin" | "deactivate";
  update_business_email: boolean; reason: string; confirm_name: string; notify: boolean;
}
export interface OwnershipTransferResult {
  owner: OwnerPerson & { new_account: boolean };
  previous_owner: { email: string; now: "admin" | "deactivated" } | null;
  emailed: { new_owner: boolean; previous_owner: boolean };
}

export interface AdminUser {
  id: string;
  email: string;
  full_name: string;
  role: string;
  is_active: boolean;
  is_superuser: boolean;
  created_at: string | null;
}

export interface AdminUserRow extends AdminUser {
  phone: string | null;
  updated_at: string | null;
  tenant_id: string | null;
  tenant_name: string | null;
  branch_id: string | null;
  branch_name: string | null;
}

/** One row of the platform-wide audit trail (GET /admin/audit/logs). tenant_id is null for platform-level events. */
export interface AdminAuditLog {
  id: string;
  tenant_id: string | null;
  actor_user_id: string | null;
  actor_name: string | null;
  action: string;
  entity_type: string;
  entity_id: string | null;
  summary: string;
  ip_address: string | null;
  created_at: string | null;
}

export interface AdminUserFilters {
  search?: string;
  tenant_id?: string;
  role?: string;
  status?: "active" | "inactive";
  created_from?: string; // YYYY-MM-DD
  created_to?: string; // YYYY-MM-DD
}

export type AdminUserExportScope = "filtered" | "all" | "current_page" | "selected";
export type AdminUserExportFormat = "xlsx" | "csv";

export interface AdminUserExportRequest extends AdminUserFilters {
  scope: AdminUserExportScope;
  format: AdminUserExportFormat;
  columns?: string[];
  page?: number;
  page_size?: number;
  selected_ids?: string[];
}

export interface AdminDepartment {
  id: string;
  tenant_id: string;
  name: string;
  description: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface AdminRole {
  id: string;
  tenant_id: string;
  name: string;
  description: string | null;
  /** Standard roles every business gets: they can't be renamed or deleted. */
  built_in?: boolean;
  department?: string | null;
  user_count?: number;
  permission_count?: number;
  created_at: string | null;
  updated_at: string | null;
}

export interface AdminBranch {
  id: string;
  tenant_id: string;
  name: string;
  location: string | null;
  status: string;
  created_at: string | null;
  updated_at: string | null;
}

export interface FeaturePlan { id: string; name: string; status: string }
export interface FeatureRef { key: string; name: string }
export interface DirectoryFeature {
  key: string; name: string; module: string; description: string | null; default_enabled: boolean; is_active: boolean;
  needs: FeatureRef[]; needed_by: FeatureRef[]; plans: FeaturePlan[];
  /** Businesses whose plan includes it. */
  entitled_tenants: number;
  /** Entitled and not switched off by Pesaa or by the business. */
  active_tenants: number;
  /** Businesses with at least one record in the module (real use); null when the module has no table to count. */
  using_tenants: number | null;
}
export interface FeatureDirectory {
  features: DirectoryFeature[]; total_tenants: number; all_tenants: number;
  options: { industries: FilterValue[]; sizes: FilterValue[]; countries: FilterValue[]; business_types: FilterValue[]; plans: { value: string; label: string; count: number }[] };
}
export interface FeatureHistoryEntry { id: string; action: string; summary: string; actor: string | null; changes: Record<string, unknown> | null; at: string | null }
export interface FeatureDetail extends DirectoryFeature { overridden_off_tenants: number; deactivated_by_tenant: number; history: FeatureHistoryEntry[] }
export interface FeaturePatch { name?: string; description?: string | null; default_enabled?: boolean; is_active?: boolean; confirm_key?: string }

/** A submodule or feature inside a module. Switching one off keeps its records readable and refuses new writes. */
export interface FeatureItemNode {
  key: string; name: string; description: string | null; level: "submodule" | "feature"; is_active: boolean;
  restricted_tenants: number; routes: string[]; children: FeatureItemNode[];
}
export interface FeatureTreeModule { key: string; name: string; description: string | null; is_active: boolean; children: FeatureItemNode[] }
export interface FeatureItemPatch { name?: string; description?: string | null; is_active?: boolean; confirm_key?: string; reason?: string }
export type FeatureItemStatus = "on" | "switched_off" | "restricted" | "module_off";
export interface TenantFeatureItem {
  key: string; module: string; parent: string | null; level: "submodule" | "feature"; name: string; description: string | null;
  status: FeatureItemStatus; module_status: string | null; restricted: boolean; restricted_by_parent: boolean;
  reason: string | null; restricted_at: string | null;
}

export interface FeatureChange {
  id: string; action: string; summary: string; actor: string | null; target: string | null;
  tenant_id: string | null; tenant_name: string | null; changes: Record<string, unknown> | null; at: string | null;
}

export type FeatureStatus = "active" | "inactive" | "coming_soon" | "beta" | "maintenance" | "deprecated";
export type FeatureAction = "create" | "edit" | "delete" | "approve" | "import" | "export";
export type ActionRule = "everyone" | "admins" | "off" | { roles: string[] };
export interface FeatureCohortMember { id: string; target_type: "tenant" | "branch" | "user"; target_id: string; tenant_id: string; tenant_name: string; label: string | null; at: string | null }
/** Everything Pesaa controls for one module, submodule or feature. */
export interface FeatureControl {
  key: string; name: string; description: string | null; level: "module" | "submodule" | "feature"; module: string; parent: string | null;
  catalogue_on: boolean; children: { key: string; name: string; level: string }[];
  status: FeatureStatus; message: string | null; scheduled_status: FeatureStatus | null; scheduled_message: string | null; scheduled_at: string | null;
  rollout_percent: number; kill_switch: boolean; kill_reason: string | null; actions: Record<FeatureAction, ActionRule>;
  statuses: FeatureStatus[]; default_messages: Record<FeatureStatus, string>; cohort: FeatureCohortMember[];
  history: { id: string; action: string; summary: string; actor: string | null; at: string | null }[];
  settings: Record<string, string | number | null>; setting_defs: SettingDef[];
  plans: { id: string; name: string; status: string; has_module: boolean }[]; included_plans: string[]; plan_daily_limits: Record<string, number>;
  needs: { key: string; name: string }[]; impact: FeatureImpact; usage: FeatureUsage; overrides: FeatureOverride[];
}
export interface SettingDef { name: string; label: string; kind: "int" | "number" | "hours" | "text"; default: string | number | null; help: string }
export interface FeatureImpact {
  entitled: number; switched_on: number; active_30d: number; records_in_module: number | null; cohort: number; exceptions: number;
  dependents: { key: string; name: string }[]; parts_inside: number;
}
export interface FeatureUsage {
  by_action: Record<string, number>; top_businesses: { id: string; name: string; changes: number }[];
  last_14_days: { day: string; changes: number }[];
}
export interface FeatureOverride {
  tenant_id: string; tenant_name: string; status: FeatureStatus | null; message: string | null;
  actions: Partial<Record<FeatureAction, ActionRule>>; settings: Record<string, string | number | null>; reason: string | null; at: string | null;
}
export interface OverrideChange { status?: FeatureStatus | null; message?: string | null; actions?: Partial<Record<FeatureAction, ActionRule>>; settings?: Record<string, string | number | null>; reason: string }
export interface SettingsChange { settings: Record<string, string | number | null>; plans?: string[]; plan_daily_limits?: Record<string, number | null>; reason: string }
export interface BulkChange {
  keys: string[]; op: "status" | "kill" | "unkill" | "actions" | "rollout"; status?: FeatureStatus; message?: string | null;
  actions?: Partial<Record<FeatureAction, ActionRule>>; rollout_percent?: number; reason: string; confirm?: string;
}
export interface BulkPreview {
  items: (FeatureImpact & { key: string; name: string; level: string })[]; total_entitled: number; total_active_30d: number;
  needs_confirm: boolean; confirm_text: string | null;
}
export interface AccessRow {
  key: string; name: string; level: "module" | "submodule" | "feature"; module: string; parent: string | null; module_state: string;
  restricted: boolean; status: FeatureStatus; visible: boolean; writable: boolean; message: string | null; in_cohort: boolean; exception: boolean;
  upcoming: { status: FeatureStatus; at: string; message: string | null } | null; result: "usable" | "read_only" | "blocked";
  actions: Record<FeatureAction, boolean>; action_reasons: Partial<Record<FeatureAction, string>>;
}
export interface FeatureAccess {
  tenant: { id: string; name: string }; user: { id: string; name: string; email: string; role: string } | null;
  as: "user" | "member"; plan_id: string | null; rows: AccessRow[];
}
export interface StatusChange { status: FeatureStatus; message?: string | null; when: "now" | "schedule"; at?: string; reason: string; confirm_key?: string }

export interface FeatureFlag {
  key: string;
  name: string;
  module: string;
  description: string | null;
  default_enabled: boolean;
  is_active: boolean;
}

export interface TenantFeatureState {
  key: string;
  name: string;
  module: string;
  description: string | null;
  default_enabled: boolean;
  /** Usable right now: in the plan, not restricted by Pesaa and not turned off by the business. */
  enabled: boolean;
  overridden: boolean;
  /** enabled | available (the business turned it off) | not_included | restricted */
  status: "enabled" | "available" | "not_included" | "restricted";
  included: boolean;
  /** Pesaa switched it off for this business. */
  restricted: boolean;
  /** The business's own administrator turned it off. */
  business_off: boolean;
}

export interface TenantLimits {
  max_users: number | null;
  max_branches: number | null;
  max_products: number | null;
  max_storage_mb: number | null;
}


// ── Platform Overview analytics (GET /admin/analytics/*) ─────────────────────
// All aggregation and filtering happens on the server; these are the shapes.

export interface AnalyticsRange {
  from: string;
  to: string;
  days: number;
  previousFrom: string;
  previousTo: string;
}

export type AnalyticsGroupBy = "day" | "week" | "month" | "year";

/** Global tenant filters — values are the raw ones stored on tenants (e.g. "Rwanda", "sole"). */
export interface AnalyticsFilters {
  country?: string;
  industry?: string;
  businessType?: string;
}

export interface AnalyticsQuery extends AnalyticsFilters {
  from?: string;
  to?: string;
}

export interface AnalyticsMetric {
  key: string;
  label: string;
  value: number;
  previous: number | null;
  /** null when there is nothing to compare against (previous period was 0). */
  changePct: number | null;
  /** cumulative = running total at period end · period = only inside the period */
  scope: "cumulative" | "period";
  description: string;
  format: "number" | "currency";
  /** For currency metrics: the platform reporting currency `value` is expressed in. */
  currency?: string;
  /** Original per-currency amounts behind a converted total (tenants keep books in different currencies). */
  breakdown?: {
    currency: string;
    originalAmount: number;
    /** `originalAmount` in the reporting currency; null when no platform rate exists for that currency. */
    convertedAmount: number | null;
    missingRate: boolean;
  }[];
  /** Currencies left out of the converted total because no platform rate is set for them. */
  missingRates?: string[];
  /** true when the converted total is incomplete (some currency has no rate). */
  partial?: boolean;
}

export interface AnalyticsOverview {
  period: AnalyticsRange;
  currency: string;
  metrics: AnalyticsMetric[];
  generatedAt: string;
}

export type GrowthMetric = "tenants" | "users";

export interface GrowthPoint {
  period: string;
  newCount: number;
  totalCount: number;
}

export interface AnalyticsGrowth {
  metric: GrowthMetric;
  period: AnalyticsGroupBy;
  range: AnalyticsRange;
  data: GrowthPoint[];
}

export interface PlatformStatus {
  tenants: { total: number; active: number; suspended: number; pending: number };
  system: { status: "operational" | "degraded" | "down"; dbLatencyMs: number | null };
}

export type InsightDimension = "country" | "industry" | "business_type" | "heard_about";

export interface InsightItem {
  name: string;
  count: number;
  pct: number;
}

export interface InsightBlock {
  key: InsightDimension;
  range: AnalyticsRange;
  /** Tenants registered in the period under the active filters. */
  totalTenants: number;
  /** Set when a global filter was ignored because it would collapse this breakdown to one value. */
  ignoredFilter: InsightDimension | null;
  /** All tenants registered in the period under the active filters — the denominator for every pct. */
  total: number;
  /** Of those, tenants that provided a value for this dimension. */
  known: number;
  /** Tenants that left it blank (`total - known`), and their share of `total`. */
  unknown: number;
  unknownPct: number;
  distinct: number;
  items: InsightItem[];
  other: { count: number; pct: number; categories: number } | null;
  hasMore: boolean;
}

export interface RecentTenant {
  id: string;
  name: string;
  slug: string;
  plan: string;
  status: "Active" | "Pending Approval" | "Suspended";
  country: string | null;
  createdAt: string | null;
}

export interface FilterOption {
  value: string;
  count: number;
}

export interface FilterOptions {
  countries: FilterOption[];
  industries: FilterOption[];
  businessTypes: FilterOption[];
}

// ── Website Traffic (GET /admin/analytics/traffic) ───────────────────────────

export interface TrafficStat { value: number | null; previous: number | null; changePct: number | null; tracked?: number }
export interface TrafficFunnelStage { key: string; label: string; count: number; pctOfPrevious: number | null; dropOff: number | null }
export interface TrafficCounts { visitors: number; signups: number; paying: number }
/** One bucket; `previous` is the same bucket of the previous equal-length period (null where that period is shorter). */
export interface TrafficPoint extends TrafficCounts { period: string; previousPeriod: string | null; previous: TrafficCounts | null }
export interface TrafficRealtime {
  activeNow: number;
  last48Hours: number;
  hourly: { hour: string; visitors: number }[];
  activePages: { path: string; visitors: number }[];
  generatedAt: string;
}
export interface TrafficReport {
  period: AnalyticsRange;
  groupBy: AnalyticsGroupBy;
  /** False until the website has recorded at least one visit — metrics that need visits are then unavailable. */
  trackingActive: boolean;
  kpis: { visitors: TrafficStat; signups: TrafficStat; paying: TrafficStat; conversionRate: TrafficStat };
  series: TrafficPoint[];
  funnel: TrafficFunnelStage[];
  funnelNote: { signupsTracked: number; signupsTotal: number };
  sources: { channel: TrafficChannel; visitors: number; pct: number }[];
  pages: { path: string; visitors: number; signups: number; conversionRate: number }[];
  campaigns: { campaign: string; visitors: number; signups: number; paying: number; conversionRate: number }[];
  generatedAt: string;
}

export type TrafficChannel = "organic" | "direct" | "social" | "referral" | "paid" | "other";
export interface TrafficSourcesDetail {
  period: AnalyticsRange;
  groupBy: AnalyticsGroupBy;
  channels: { channel: TrafficChannel; visitors: number; views: number; pct: number; signups: number; paying: number; conversionRate: number }[];
  series: ({ period: string } & Record<TrafficChannel, number>)[];
  referrers: { host: string; channel: TrafficChannel; visitors: number; views: number }[];
  totalVisitors: number;
  signupsTracked: number;
}
export interface TrafficPagesDetail {
  period: AnalyticsRange;
  pages: { path: string; visitors: number; views: number; signups: number; paying: number; conversionRate: number }[];
  truncated: boolean;
}
export interface TrafficCampaignsDetail {
  period: AnalyticsRange;
  campaigns: { campaign: string; visitors: number; views: number; signups: number; paying: number; conversionRate: number }[];
  sources: { campaign: string; source: string | null; medium: string | null; visitors: number; views: number; signups: number; paying: number }[];
  truncated: boolean;
}

// ── ERP Traffic (GET /admin/analytics/erp-traffic) ───────────────────────────

export interface ErpStat { value: number | null; previous: number | null; changePct: number | null }
export interface ErpCounts { users: number; businesses: number; sessions: number; views: number }
export type ErpBusinessStatus = "growing" | "steady" | "declining" | "new" | "quiet" | "inactive";
export interface ErpBusiness {
  id: string; name: string; plan: string; users: number; sessions: number; views: number; previousViews: number;
  changePct: number | null; status: ErpBusinessStatus; lastActive: string | null; signedUp: string | null;
}
export interface ErpMix { name: string; users: number; businesses: number; sessions: number; views: number; pct: number }
export interface ErpReport {
  period: AnalyticsRange;
  groupBy: AnalyticsGroupBy;
  trackingActive: boolean;
  kpis: {
    activeUsers: ErpStat; activeBusinesses: ErpStat; sessions: ErpStat; pageViews: ErpStat; stickiness: ErpStat; pagesPerSession: ErpStat;
    adoption: { value: number | null; activeTenants: number };
  };
  series: (ErpCounts & { period: string; previousPeriod: string | null; previous: ErpCounts | null })[];
  modules: { module: string; views: number; users: number; businesses: number; sessions: number; pctOfViews: number }[];
  devices: { types: ErpMix[]; os: ErpMix[]; browsers: ErpMix[] };
  topBusinesses: ErpBusiness[];
  quiet: { count: number; items: ErpBusiness[] };
  generatedAt: string;
}
export interface ErpRealtime {
  onlineUsers: number; onlineBusinesses: number;
  activeModules: { module: string; users: number }[];
  hourly: { hour: string; users: number }[];
  generatedAt: string;
}
export interface ErpModulesDetail {
  period: AnalyticsRange; groupBy: AnalyticsGroupBy; activeTenants: number;
  modules: { module: string; views: number; users: number; businesses: number; sessions: number; pctOfViews: number; adoption: number; viewsPerUser: number }[];
  series: ({ period: string } & Record<string, number | string>)[];
  seriesModules: string[];
}
export interface ErpDevicesDetail {
  period: AnalyticsRange; groupBy: AnalyticsGroupBy; deviceNames: string[];
  types: ErpMix[]; os: ErpMix[]; browsers: ErpMix[];
  series: ({ period: string } & Record<string, number | string>)[];
  byModule: ({ module: string; total: number } & Record<string, number | string>)[];
}
export interface ErpBusinessesDetail { period: AnalyticsRange; businesses: ErpBusiness[]; counts: Partial<Record<ErpBusinessStatus, number>>; truncated: boolean }
export interface ErpEngagementDetail {
  period: AnalyticsRange; asOf: string; dau: number; wau: number; mau: number; dauMau: number | null; wauMau: number | null;
  heatmap: number[][]; heatmapTotal: number;
  cohorts: { week: string; size: number; retention: (number | null)[] }[];
}

/** Modules by industry: which specialist modules each industry and kind of business uses. */
export interface IndustryModule { key: string; name: string; needs: string[] }
export interface IndustryKindRule { value: string; label: string; modules: string[] | null; businesses: number }
export interface IndustryRule { value: string; label: string; modules: string[]; businesses: number; kinds: IndustryKindRule[] }
export interface IndustryPart { key: string; name: string; module: string; module_name: string; parent: string | null; level: "submodule" | "feature"; description: string | null }
export interface IndustryModulesOverview { modules: IndustryModule[]; pos_addons: IndustryModule[]; parts: IndustryPart[]; core: { key: string; name: string }[]; industries: IndustryRule[] }
export interface IndustryModulesChange { tenant_id: string; name: string; slug: string; industry: string | null; business_kind: string | null; on: string[]; off: string[]; kept_data: string[]; kept_own: string[] }
export interface IndustryModulesPreview { changes: IndustryModulesChange[]; businesses: number }
export interface CatalogueKind { value: string; label: string; template: string; template_name: string; active: boolean; builtin: boolean; businesses: number }
export interface CatalogueIndustry { value: string; label: string; active: boolean; builtin: boolean; businesses: number; kinds: CatalogueKind[] }
export interface IndustryCatalogue { industries: CatalogueIndustry[]; templates: { id: string; name: string; industry: string | null }[] }
export interface IndustryMovePreview { tenant: { id: string; name: string; industry: string | null; business_kind: string | null }; change: IndustryModulesChange | null }

const B = "/admin";

export interface AudienceRow {
  id: string; name: string; owner_name: string | null; owner_email: string | null; phone: string | null;
  country: string | null; city: string | null; plan: string; subscription_status: string; is_active: boolean;
  preferred_contact: string; marketing_opt_out: boolean; industry: string | null; created_at: string; last_active_at: string | null;
}

export interface OutreachResult { tenant_id: string; name: string; status: "sent" | "queued" | "failed" | "skipped"; channel: string | null; reason: string | null }

export const adminApi = {
  stats: () => request<SingleResponse<AdminPlatformStats>>(`${B}/stats`),
  tenantAnalytics: () => request<SingleResponse<AdminTenantAnalytics>>(`${B}/tenant-analytics`),
  featureUsage: (filters: Record<string, string> = {}) => request<SingleResponse<AdminFeatureUsage>>(`${B}/feature-usage${qs(filters)}`),
  tenantSummary: (filters: Record<string, string> = {}) => request<SingleResponse<TenantMarketSummary>>(`${B}/tenants/summary${qs(filters)}`),
  tenantFilterOptions: () => request<SingleResponse<TenantFilterOptions>>(`${B}/tenants/filter-options`),
  usageEngagement: (category: EngagementCategory, f: EngagementQuery) => request<UsagePage<EngagementRow, { category: string; definition: string }>>(`/admin/usage/engagement/${category}${qs({ page: f.page, page_size: 25, q: f.q || undefined, status: f.status, sort: f.sort, dir: f.dir })}`),
  usageModule: (key: string, period: UsagePeriod, f: { page: number; q: string; status: string }) => request<UsagePage<ModuleUsageRow, ModuleUsageSummary>>(`/admin/usage/modules/${encodeURIComponent(key)}${qs({ page: f.page, page_size: 25, period, q: f.q || undefined, status: f.status })}`),
  usageSales: (currency: string, period: UsagePeriod, f: { page: number; q: string }) => request<UsagePage<CurrencySalesRow, CurrencySalesSummary>>(`/admin/usage/sales/${encodeURIComponent(currency)}${qs({ page: f.page, page_size: 25, period, q: f.q || undefined })}`),
  usageTenant: (id: string) => request<SingleResponse<TenantUsageDetail>>(`/admin/usage/tenants/${encodeURIComponent(id)}`),
  usageBreakdown: () => request<SingleResponse<AdminUsageBreakdown>>(`${B}/usage-breakdown`),

  // Platform Overview analytics — server-side aggregates and filtering, one call per dashboard section.
  analyticsOverview: (q: AnalyticsQuery) =>
    request<SingleResponse<AnalyticsOverview>>(`${B}/analytics/overview${qs({ ...q })}`),
  analyticsGrowth: (q: AnalyticsQuery & { metric: GrowthMetric; groupBy?: AnalyticsGroupBy }) =>
    request<SingleResponse<AnalyticsGrowth>>(`${B}/analytics/growth${qs({ ...q })}`),
  analyticsPlatformStatus: (q: AnalyticsQuery) =>
    request<SingleResponse<PlatformStatus>>(`${B}/analytics/platform-status${qs({ ...q })}`),
  analyticsSignupInsights: (q: AnalyticsQuery & { dimension: InsightDimension; limit?: number }) =>
    request<SingleResponse<InsightBlock>>(`${B}/analytics/signup-insights${qs({ ...q })}`),
  analyticsSignupInsightsAll: (q: AnalyticsQuery & { dimension: InsightDimension; page?: number; page_size?: number }) =>
    request<PaginatedResponse<InsightItem>>(`${B}/analytics/signup-insights/all${qs({ ...q })}`),
  analyticsRecentTenants: (q: AnalyticsFilters & { limit?: number }) =>
    request<SingleResponse<{ items: RecentTenant[] }>>(`${B}/analytics/recent-tenants${qs({ ...q })}`),
  analyticsTraffic: (q: { from?: string; to?: string }) =>
    request<SingleResponse<TrafficReport>>(`${B}/analytics/traffic${qs({ ...q })}`),
  analyticsTrafficSources: (q: { from?: string; to?: string }) => request<SingleResponse<TrafficSourcesDetail>>(`${B}/analytics/traffic/sources${qs({ ...q })}`),
  analyticsTrafficPages: (q: { from?: string; to?: string }) => request<SingleResponse<TrafficPagesDetail>>(`${B}/analytics/traffic/pages${qs({ ...q })}`),
  analyticsTrafficCampaigns: (q: { from?: string; to?: string }) => request<SingleResponse<TrafficCampaignsDetail>>(`${B}/analytics/traffic/campaigns${qs({ ...q })}`),
  erpTraffic: (q: { from?: string; to?: string }) => request<SingleResponse<ErpReport>>(`${B}/analytics/erp-traffic${qs({ ...q })}`),
  erpTrafficRealtime: () => request<SingleResponse<ErpRealtime>>(`${B}/analytics/erp-traffic/realtime`),
  erpTrafficModules: (q: { from?: string; to?: string }) => request<SingleResponse<ErpModulesDetail>>(`${B}/analytics/erp-traffic/modules${qs({ ...q })}`),
  erpTrafficBusinesses: (q: { from?: string; to?: string }) => request<SingleResponse<ErpBusinessesDetail>>(`${B}/analytics/erp-traffic/businesses${qs({ ...q })}`),
  erpTrafficDevices: (q: { from?: string; to?: string }) => request<SingleResponse<ErpDevicesDetail>>(`${B}/analytics/erp-traffic/devices${qs({ ...q })}`),
  erpTrafficEngagement: (q: { from?: string; to?: string }) => request<SingleResponse<ErpEngagementDetail>>(`${B}/analytics/erp-traffic/engagement${qs({ ...q })}`),
  analyticsTrafficRealtime: () => request<SingleResponse<TrafficRealtime>>(`${B}/analytics/traffic/realtime`),
  analyticsFilterOptions: (q: AnalyticsFilters) =>
    request<SingleResponse<FilterOptions>>(`${B}/analytics/filter-options${qs({ ...q })}`),
  listUsers: (page = 1, pageSize = 50, filters: AdminUserFilters = {}) =>
    request<PaginatedResponse<AdminUserRow>>(`${B}/users${qs({ page, page_size: pageSize, ...filters })}`),
  exportUsers: (data: AdminUserExportRequest) =>
    downloadFilePost(`${B}/users/export`, data, `pesaa_users_${new Date().toISOString().slice(0, 10)}.${data.format}`),

  platformAuditLogs: (page = 1, pageSize = 100) =>
    request<PaginatedResponse<AdminAuditLog>>(`/admin/audit/logs?page=${page}&page_size=${pageSize}`),

  listAudience: (page = 1, pageSize = 25, filters: Record<string, string> = {}) =>
    request<PaginatedResponse<AudienceRow>>(`${B}/audience${qs({ page, page_size: pageSize, ...filters })}`),
  sendOutreach: (data: { tenant_ids: string[]; channel: "preferred" | "email" | "whatsapp"; subject: string; body: string; client_request_id: string }) =>
    request<SingleResponse<{ results: OutreachResult[] }>>("/support/outreach", { method: "POST", body: JSON.stringify(data) }),
  listTenants: (page = 1, pageSize = 20, filters: Record<string, string> = {}) =>
    request<PaginatedResponse<AdminTenant>>(`${B}/tenants${qs({ page, page_size: pageSize, ...filters })}`),
  createTenant: (data: import("@/lib/registration").OnboardPayload) =>
    request<SingleResponse<AdminTenant>>(`${B}/tenants`, { method: "POST", body: JSON.stringify(data) }),
  getTenant: (id: string) =>
    request<SingleResponse<AdminTenant>>(`${B}/tenants/${id}`),
  updateTenant: (id: string, data: Partial<AdminTenant>) =>
    request<SingleResponse<AdminTenant>>(`${B}/tenants/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  suspendTenant: (id: string, body: { reason: string; confirm_name: string; notify_owner: boolean }) =>
    request<SingleResponse<{ notified_owner: boolean }>>(`${B}/tenants/${id}/suspend`, { method: "POST", body: JSON.stringify(body) }),
  ownership: (id: string) =>
    request<SingleResponse<TenantOwnership>>(`${B}/tenants/${id}/ownership`),
  transferOwnership: (id: string, body: OwnershipTransferInput) =>
    request<SingleResponse<OwnershipTransferResult>>(`${B}/tenants/${id}/transfer-ownership`, { method: "POST", body: JSON.stringify(body) }),
  activateTenant: (id: string, note = "") =>
    request<SingleResponse<unknown>>(`${B}/tenants/${id}/activate`, { method: "POST", body: JSON.stringify({ note }) }),
  sendNotification: (id: string, body: NotificationInput) =>
    request<SingleResponse<{ id: string; status: string; sent: number; failed: number; recipients: number }>>(`${B}/tenants/${id}/notifications`, { method: "POST", body: JSON.stringify(body) }),
  notifications: (id: string) => request<SingleResponse<NotificationRecord[]>>(`${B}/tenants/${id}/notifications`),
  requestExport: (id: string, body: ExportInput) =>
    request<SingleResponse<{ id: string; expires_at: string; download_url: string }>>(`${B}/tenants/${id}/exports`, { method: "POST", body: JSON.stringify(body) }),
  downloadExport: (url: string) => downloadFile(url, "export.zip"),
  exports: (id: string) => request<SingleResponse<ExportRecord[]>>(`${B}/tenants/${id}/exports`),
  archiveRequests: (id: string) => request<SingleResponse<ArchiveOverview>>(`${B}/tenants/${id}/deletion-requests`),
  requestArchive: (id: string, body: { reason: string; confirm_name: string; acknowledge: boolean }) =>
    request<SingleResponse<unknown>>(`${B}/tenants/${id}/deletion-requests`, { method: "POST", body: JSON.stringify(body) }),
  decideArchive: (id: string, requestId: string, action: "approve" | "reject" | "cancel", note = "") =>
    request<SingleResponse<unknown>>(`${B}/tenants/${id}/deletion-requests/${requestId}/${action}`, { method: "POST", body: JSON.stringify({ note }) }),
  tenantStats: (id: string) =>
    request<SingleResponse<AdminTenantStats>>(`${B}/tenants/${id}/stats`),
  tenantLocations: (id: string) => request<SingleResponse<TenantLocations>>(`${B}/tenants/${id}/locations`),
  tenantRecords: (id: string, section: TenantRecordSection, page = 1, filters: TenantRecordFilters = {}) =>
    request<PaginatedResponse<AdminTenantRecord>>(`${B}/tenants/${id}/records${qs({ section, page, page_size: 25, ...filters })}`),
  teamRolePermissions: (tenantId:string,roleId:string) => request<SingleResponse<TeamPermissions>>(`${B}/tenants/${tenantId}/team/roles/${roleId}/permissions`),
  saveTeamRolePermissions: (tenantId:string,roleId:string,data:{permission_ids:string[];expected_permission_ids:string[]}) => request<SingleResponse<TeamPermissions>>(`${B}/tenants/${tenantId}/team/roles/${roleId}/permissions`,{method:"PUT",body:JSON.stringify(data)}),
  teamUsers: (tenantId: string, page: number, search = "", status = "", roleId = "") =>
    request<PaginatedResponse<TeamUser>>(`${B}/tenants/${tenantId}/team/users${qs({page, page_size:20, search:search || undefined, is_active:status || undefined, role_id:roleId || undefined})}`),
  teamUser: (tenantId: string, userId: string) => request<SingleResponse<TeamUser>>(`${B}/tenants/${tenantId}/team/users/${userId}`),
  inviteTeamUser: (tenantId: string, data: TeamInvite) => request<SingleResponse<TeamUser>>(`${B}/tenants/${tenantId}/team/invite`, {method:"POST",body:JSON.stringify(data)}),
  updateTeamUser: (tenantId: string, userId: string, data: TeamUpdate) => request<SingleResponse<TeamUser>>(`${B}/tenants/${tenantId}/team/users/${userId}`, {method:"PATCH",body:JSON.stringify(data)}),
  setTeamStatus: (tenantId: string, userId: string, is_active: boolean) => request<SingleResponse<TeamUser>>(`${B}/tenants/${tenantId}/team/users/${userId}/status`, {method:"PATCH",body:JSON.stringify({is_active})}),
  teamPermissions: (tenantId: string, userId: string) => request<SingleResponse<TeamPermissions>>(`${B}/tenants/${tenantId}/team/users/${userId}/permissions`),
  saveTeamPermissions: (tenantId: string, userId: string, data: TeamPermissionUpdate) => request<SingleResponse<TeamPermissions>>(`${B}/tenants/${tenantId}/team/users/${userId}/permissions`, {method:"PUT",body:JSON.stringify(data)}),
  teamActivity: (tenantId: string, userId: string, page: number) => request<PaginatedResponse<{id:string;summary:string;actor_name:string|null;created_at:string|null}>>(`${B}/tenants/${tenantId}/team/users/${userId}/activity?page=${page}&page_size=20`),
  removeTeamUser: (tenantId: string, userId: string) => request<SingleResponse<unknown>>(`${B}/tenants/${tenantId}/team/users/${userId}`, {method:"DELETE"}),
  employeeAccess: (tenantId: string, userId: string) =>
    request<SingleResponse<EmployeeAccess>>(`${B}/tenants/${tenantId}/users/${userId}/access`),
  setEmployeeFeature: (tenantId: string, userId: string, module: string, enabled: boolean) =>
    request<SingleResponse<EmployeeAccess>>(`${B}/tenants/${tenantId}/users/${userId}/access/${encodeURIComponent(module)}`, { method: "PATCH", body: JSON.stringify({ enabled }) }),
  tenantUsers: (id: string, page = 1) =>
    request<PaginatedResponse<AdminUser>>(`${B}/tenants/${id}/users?page=${page}&page_size=50`),
  inviteUser: (tenantId: string, data: { email: string; full_name: string; role: string; password?: string }) =>
    request<SingleResponse<AdminUser & { temp_password: string }>>(`${B}/tenants/${tenantId}/invite`, { method: "POST", body: JSON.stringify(data) }),
  deleteUser: (tenantId: string, userId: string) =>
    request<SingleResponse<unknown>>(`${B}/tenants/${tenantId}/users/${userId}`, { method: "DELETE" }),

  tenantDepartments: (id: string, page = 1) =>
    request<PaginatedResponse<AdminDepartment>>(`${B}/tenants/${id}/departments?page=${page}&page_size=50`),
  createDepartment: (tenantId: string, data: { name: string; description?: string }) =>
    request<SingleResponse<AdminDepartment>>(`${B}/tenants/${tenantId}/departments`, { method: "POST", body: JSON.stringify(data) }),
  deleteDepartment: (tenantId: string, departmentId: string) =>
    request<SingleResponse<unknown>>(`${B}/tenants/${tenantId}/departments/${departmentId}`, { method: "DELETE" }),

  /** All of a business's roles at once (a business has 55 standard roles, more than one 50-row page). */
  tenantRoles: (id: string, page = 1) =>
    request<PaginatedResponse<AdminRole>>(`${B}/tenants/${id}/roles?page=${page}&page_size=500`),
  createRole: (tenantId: string, data: { name: string; description?: string; copy_from_role_id?: string | null }) =>
    request<SingleResponse<AdminRole>>(`${B}/tenants/${tenantId}/roles`, { method: "POST", body: JSON.stringify(data) }),
  updateRole: (tenantId: string, roleId: string, data: { name?: string; description?: string | null }) =>
    request<SingleResponse<AdminRole>>(`${B}/tenants/${tenantId}/roles/${roleId}`, { method: "PATCH", body: JSON.stringify(data) }),
  restoreDefaultRoles: (tenantId: string) =>
    request<SingleResponse<{ added: number }>>(`${B}/tenants/${tenantId}/roles/restore-defaults`, { method: "POST" }),
  deleteRole: (tenantId: string, roleId: string) =>
    request<SingleResponse<unknown>>(`${B}/tenants/${tenantId}/roles/${roleId}`, { method: "DELETE" }),

  tenantBranches: (id: string, page = 1) =>
    request<PaginatedResponse<AdminBranch>>(`${B}/tenants/${id}/branches?page=${page}&page_size=50`),
  createBranch: (tenantId: string, data: { name: string; location?: string }) =>
    request<SingleResponse<AdminBranch>>(`${B}/tenants/${tenantId}/branches`, { method: "POST", body: JSON.stringify(data) }),
  deleteBranch: (tenantId: string, branchId: string) =>
    request<SingleResponse<unknown>>(`${B}/tenants/${tenantId}/branches/${branchId}`, { method: "DELETE" }),

  listFeatures: () =>
    request<SingleResponse<FeatureFlag[]>>(`${B}/features`),
  featureDirectory: (filters: Record<string, string> = {}) =>
    request<SingleResponse<FeatureDirectory>>(`${B}/features/directory${qs(filters)}`),
  featureDetail: (key: string) =>
    request<SingleResponse<FeatureDetail>>(`${B}/features/${encodeURIComponent(key)}/detail`),
  updateFeature: (key: string, data: FeaturePatch) =>
    request<SingleResponse<null>>(`${B}/features/${encodeURIComponent(key)}`, { method: "PATCH", body: JSON.stringify(data) }),
  featureControl: (key: string) => request<SingleResponse<FeatureControl>>(`${B}/features/control/${encodeURIComponent(key)}`),
  setFeatureStatus: (key: string, data: StatusChange) =>
    request<SingleResponse<null>>(`${B}/features/control/${encodeURIComponent(key)}/status`, { method: "PUT", body: JSON.stringify(data) }),
  cancelFeatureSchedule: (key: string, reason: string) =>
    request<SingleResponse<null>>(`${B}/features/control/${encodeURIComponent(key)}/schedule/cancel`, { method: "POST", body: JSON.stringify({ reason }) }),
  setFeatureRollout: (key: string, rollout_percent: number, reason: string) =>
    request<SingleResponse<null>>(`${B}/features/control/${encodeURIComponent(key)}/rollout`, { method: "PUT", body: JSON.stringify({ rollout_percent, reason }) }),
  setFeatureKill: (key: string, on: boolean, reason: string, confirm_key?: string) =>
    request<SingleResponse<null>>(`${B}/features/control/${encodeURIComponent(key)}/kill`, { method: "PUT", body: JSON.stringify({ on, reason, confirm_key }) }),
  setFeatureActions: (key: string, actions: Partial<Record<FeatureAction, ActionRule>>, reason: string) =>
    request<SingleResponse<null>>(`${B}/features/control/${encodeURIComponent(key)}/actions`, { method: "PUT", body: JSON.stringify({ actions, reason }) }),
  addFeatureCohort: (key: string, target_type: FeatureCohortMember["target_type"], target_id: string) =>
    request<SingleResponse<null>>(`${B}/features/control/${encodeURIComponent(key)}/cohort`, { method: "POST", body: JSON.stringify({ target_type, target_id }) }),
  removeFeatureCohort: (key: string, memberId: string) =>
    request<SingleResponse<null>>(`${B}/features/control/${encodeURIComponent(key)}/cohort/${memberId}`, { method: "DELETE" }),
  setFeatureSettings: (key: string, data: SettingsChange) =>
    request<SingleResponse<null>>(`${B}/features/control/${encodeURIComponent(key)}/settings`, { method: "PUT", body: JSON.stringify(data) }),
  setFeatureOverride: (key: string, tenantId: string, data: OverrideChange) =>
    request<SingleResponse<null>>(`${B}/features/control/${encodeURIComponent(key)}/overrides/${tenantId}`, { method: "PUT", body: JSON.stringify(data) }),
  removeFeatureOverride: (key: string, tenantId: string, reason: string) =>
    request<SingleResponse<null>>(`${B}/features/control/${encodeURIComponent(key)}/overrides/${tenantId}/remove`, { method: "POST", body: JSON.stringify({ reason }) }),
  previewBulkChange: (data: BulkChange) => request<SingleResponse<BulkPreview>>(`${B}/features/control/bulk/preview`, { method: "POST", body: JSON.stringify(data) }),
  applyBulkChange: (data: BulkChange) => request<SingleResponse<{ applied: number }>>(`${B}/features/control/bulk/apply`, { method: "POST", body: JSON.stringify(data) }),
  featureAccess: (tenantId: string, userId?: string) =>
    request<SingleResponse<FeatureAccess>>(`${B}/features/access/${tenantId}${userId ? `?user_id=${userId}` : ""}`),
  featureChanges: (page = 1, pageSize = 25, scope = "all") =>
    request<PaginatedResponse<FeatureChange>>(`${B}/features/changes${qs({ page: String(page), page_size: String(pageSize), scope })}`),
  industryModules: () => request<SingleResponse<IndustryModulesOverview>>(`${B}/industry-modules`),
  saveIndustryModules: (data: { industries: Record<string, string[]>; kinds: Record<string, string[]> }) =>
    request<SingleResponse<IndustryModulesOverview>>(`${B}/industry-modules`, { method: "PUT", body: JSON.stringify(data) }),
  previewIndustryModules: (industry: string, override: boolean) =>
    request<SingleResponse<IndustryModulesPreview>>(`${B}/industry-modules/preview${qs({ industry: industry || undefined, override: override ? "true" : undefined })}`),
  applyIndustryModules: (data: { industry: string | null; override: boolean; tenant_ids?: string[] }) =>
    request<SingleResponse<{ changed: number; businesses: number }>>(`${B}/industry-modules/apply`, { method: "POST", body: JSON.stringify(data) }),
  previewIndustryMove: (tenantId: string, industry: string, businessKind: string) =>
    request<SingleResponse<IndustryMovePreview>>(`${B}/industry-modules/businesses/${tenantId}/move-preview${qs({ industry, business_kind: businessKind || undefined })}`),
  moveIndustry: (tenantId: string, data: { industry: string; business_kind: string | null; update_modules: boolean }) =>
    request<SingleResponse<{ industry: string; business_kind: string | null }>>(`${B}/industry-modules/businesses/${tenantId}/move`, { method: "POST", body: JSON.stringify(data) }),
  industries: () => request<SingleResponse<IndustryCatalogue>>(`${B}/industries`),
  addIndustry: (data: { name: string; label?: string; kinds: { label: string; template: string }[] }) =>
    request<SingleResponse<IndustryCatalogue>>(`${B}/industries`, { method: "POST", body: JSON.stringify(data) }),
  updateIndustry: (value: string, data: { label?: string; active?: boolean }) =>
    request<SingleResponse<IndustryCatalogue>>(`${B}/industries/${encodeURIComponent(value)}`, { method: "PATCH", body: JSON.stringify(data) }),
  deleteIndustry: (value: string) => request<SingleResponse<IndustryCatalogue>>(`${B}/industries/${encodeURIComponent(value)}`, { method: "DELETE" }),
  addKind: (industry: string, data: { label: string; template: string }) =>
    request<SingleResponse<IndustryCatalogue>>(`${B}/industries/${encodeURIComponent(industry)}/kinds`, { method: "POST", body: JSON.stringify(data) }),
  updateKind: (industry: string, kind: string, data: { label?: string; template?: string; active?: boolean }) =>
    request<SingleResponse<IndustryCatalogue>>(`${B}/industries/${encodeURIComponent(industry)}/kinds/${encodeURIComponent(kind)}`, { method: "PATCH", body: JSON.stringify(data) }),
  deleteKind: (industry: string, kind: string) =>
    request<SingleResponse<IndustryCatalogue>>(`${B}/industries/${encodeURIComponent(industry)}/kinds/${encodeURIComponent(kind)}`, { method: "DELETE" }),
  featureTree: () => request<SingleResponse<FeatureTreeModule[]>>(`${B}/features/tree`),
  featureItemHistory: (key: string) => request<SingleResponse<FeatureHistoryEntry[]>>(`${B}/features/items/${encodeURIComponent(key)}/history`),
  updateFeatureItem: (key: string, data: FeatureItemPatch) =>
    request<SingleResponse<null>>(`${B}/features/items/${encodeURIComponent(key)}`, { method: "PATCH", body: JSON.stringify(data) }),
  tenantFeatureItems: (tenantId: string) => request<SingleResponse<TenantFeatureItem[]>>(`${B}/features/tenants/${tenantId}/items`),
  setTenantFeatureItem: (tenantId: string, key: string, data: { restricted: boolean; reason?: string }) =>
    request<SingleResponse<TenantFeatureItem[]>>(`${B}/features/tenants/${tenantId}/items/${encodeURIComponent(key)}`, { method: "PUT", body: JSON.stringify(data) }),
  tenantFeatures: (tenantId: string) =>
    request<SingleResponse<TenantFeatureState[]>>(`${B}/tenants/${tenantId}/features`),
  setTenantFeatures: (tenantId: string, data: { features: Record<string, boolean> }) =>
    request<SingleResponse<TenantFeatureState[]>>(`${B}/tenants/${tenantId}/features`, { method: "PATCH", body: JSON.stringify(data) }),
  resetTenantFeatures: (tenantId: string) =>
    request<SingleResponse<TenantFeatureState[]>>(`${B}/tenants/${tenantId}/features/reset`, { method: "POST" }),
  tenantLimits: (tenantId: string) =>
    request<SingleResponse<TenantLimits>>(`${B}/tenants/${tenantId}/limits`),
  setTenantLimits: (tenantId: string, data: TenantLimits) =>
    request<SingleResponse<TenantLimits>>(`${B}/tenants/${tenantId}/limits`, { method: "PATCH", body: JSON.stringify(data) }),
  setUserPassword: (tenantId: string, userId: string, password: string, requireChange: boolean) =>
    request<SingleResponse<{ email: string; must_change_password: boolean }>>(`${B}/tenants/${tenantId}/users/${userId}/set-password`, { method: "POST", body: JSON.stringify({ password, require_change: requireChange }) }),
  sendRecoveryLink: (tenantId: string, userId: string) =>
    request<SingleResponse<{ email: string }>>(`${B}/tenants/${tenantId}/users/${userId}/recovery-link`, { method: "POST" }),
};


export interface EmployeeAccess {
  user: { id: string; full_name: string; email: string; is_owner: boolean; is_active: boolean; role: string | null };
  branches: { all: boolean; branches: { id: string; name: string }[] };
  modules: { key: string; name: string; status: string; blocked: boolean; blocked_by?: string | null; effective_view: boolean; effective_change: boolean }[];
}


export interface TeamUser extends AdminUser {
  role_id:string|null; phone:string|null; branch_ids:string[]|null; branch_id:string|null;
  department_id:string|null; last_login:string|null; updated_at:string|null;
  /** Only on the reply to inviting: whether the invitation email went out. */
  email_sent?:boolean|null;
}
export interface TeamInvite {full_name:string;email:string;phone?:string;role_id:string;branch_ids:string[]|null;branch_id:string|null;department_id:string|null;password?:string|null}
export type TeamUpdate = Partial<Omit<TeamInvite,"email">>;
export interface TeamPermissions {
  role_id:string|null; role_name:string|null; role_users:number; is_owner:boolean;
  permission_ids:string[]; baseline:string[];
  groups:{module:string;name:string;resources:{resource:string;label:string;actions:Record<string,{id:string;name:string;label:string;granted:boolean}>}[]}[];
}
export interface TeamPermissionUpdate {permission_ids:string[];expected_role_id:string|null;expected_permission_ids:string[];scope:"user"|"role"}
