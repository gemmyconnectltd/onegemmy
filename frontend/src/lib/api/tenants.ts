import { request } from "./client";
import { FILE_TIMEOUT_MS } from "./errors";
import type { SingleResponse } from "./types";
import type { ControlState, PartStatus } from "@/lib/featureParts";

/** enabled = usable; available = included in the plan but turned off by the business; not_included = the plan lacks it;
 *  restricted = Pesaa has switched it off for this business. */
export type ModuleStatus = "enabled" | "available" | "not_included" | "restricted";

export interface ModuleLink { key: string; name: string; status: ModuleStatus }

export interface TenantModule {
  key: string;
  name: string;
  description: string | null;
  status: ModuleStatus;
  /** Modules this one needs switched on. */
  needs: ModuleLink[];
  /** Modules that rely on this one. */
  needed_by: ModuleLink[];
}

export interface TenantModules {
  plan: { name: string; status: string } | null;
  modules: TenantModule[];
}

export interface TenantEntitlements {
  features: Record<string, boolean>;
  /** Why each module is or isn't usable (absent on older servers). */
  modules?: Record<string, ModuleStatus>;
  /** Submodules and features inside modules; anything not "on" is read-only (absent on older servers). */
  parts?: Record<string, PartStatus>;
  /** Pesaa's controls: status messages, beta and rollout, kill switch, actions switched off (absent on older servers). */
  controls?: Record<string, ControlState>;
  limits: {
    max_users: number | null;
    max_branches: number | null;
    max_products: number | null;
    max_storage_mb: number | null;
  };
}

export interface Tenant {
  id: string;
  name: string;
  slug: string;
  /** PESAA Business Identification Code (PSA-YYYYMMDD-XXXX): issued by PESAA, read-only. */
  business_code?: string | null;
  is_active: boolean;
  logo_url: string | null;
  brand_color: string | null;
  website: string | null;
  phone: string | null;
  /** The business's own contact email and taxpayer number: printed on every receipt and invoice. */
  email?: string | null;
  tin?: string | null;
  address: string | null;
  /** Bank details and standing notes printed at the foot of every quotation. */
  quotation_terms?: string | null;
  city: string | null;
  country: string | null;
  subscription_plan: string;
  subscription_status: string;
  timezone?: string;
  currency: string;
  vat_enabled: boolean;
  vat_number?: string | null;
  vat_registered_from?: string | null;
  vat_pricing_mode?: "inclusive" | "exclusive";
  multi_branch: boolean;
  /** Pesaa-only switch (branch prices and hiding products per branch). */
  branch_pricing?: boolean;
  /** Pesaa Shop, the online store: switched on by Pesaa, set up in Business Settings › Online shop. */
  online_shop?: boolean;
  /** Most NEW credit one customer can be granted per day, in the base currency. null = no limit. */
  credit_daily_limit?: number | string | null;
  /** The most one client may owe before a new debt needs approval (base currency). null = no limit. */
  debt_limit_per_client?: number | string | null;
  /** Which requests need approval; a missing key means on. */
  approval_rules?: Record<string, boolean>;
  /** How Pesaa should reach the business first. */
  preferred_contact?: "email" | "phone" | "whatsapp" | "all";
  business_type: string | null;
  industry: string | null;
  business_kind?: string | null;
  business_category: string | null;
  employee_count: string | null;
  business_location: string | null;
  heard_about: string | null;
  referral_code: string | null;
}

export interface TenantUpdateInput {
  name?: string;
  /** Base (accounting) currency — refused by the server once the business has recorded transactions. */
  timezone?: string;
  currency?: string;
  brand_color?: string | null;
  vat_enabled?: boolean;
  vat_number?: string | null;
  vat_registered_from?: string | null;
  vat_pricing_mode?: "inclusive" | "exclusive";
  /** null clears the limit. Needs credit:approve — the server refuses anyone else. */
  credit_daily_limit?: number | null;
  debt_limit_per_client?: number | null;
  approval_rules?: Record<string, boolean>;
  preferred_contact?: "email" | "phone" | "whatsapp" | "all";
  website?: string | null;
  phone?: string | null;
  email?: string | null;
  tin?: string | null;
  address?: string | null;
  quotation_terms?: string | null;
  city?: string | null;
  country?: string | null;
  business_type?: string | null;
  industry?: string | null;
  business_kind?: string | null;
  business_category?: string | null;
  employee_count?: string | null;
  business_location?: string | null;
  heard_about?: string | null;
  referral_code?: string | null;
}

/** GET /tenants/me/onboarding: the Business details choices and where this business stands, read from its data. */
export interface OnboardingTask { key: string; title: string; body: string; href: string; done: boolean; count: number; group: "data" | "ready" }
export interface Onboarding {
  business_name: string;
  steps: { welcome: boolean; business: boolean; plan: boolean; setup: boolean };
  tasks: OnboardingTask[];
  options: {
    business_types: { value: string; label: string; description: string }[];
    industries: { value: string; label: string }[]; business_kinds: Record<string, { value: string; label: string; template: string }[]>; business_categories: string[]; employee_counts: string[]; heard_about: string[];
  };
}

const T = "/tenants";

export const tenantsApi = {
  entitlements: () =>
    request<SingleResponse<TenantEntitlements>>(`${T}/me/entitlements`),
  modules: () =>
    request<SingleResponse<TenantModules>>(`${T}/me/modules`),
  setModule: (key: string, enabled: boolean) =>
    request<SingleResponse<TenantModules>>(`${T}/me/modules/${key}`, { method: "PATCH", body: JSON.stringify({ enabled }) }),
  onboarding: () => request<SingleResponse<Onboarding>>(`${T}/me/onboarding`),
  getCurrent: () =>
    request<SingleResponse<Tenant>>(`${T}/me/current`),
  update: (id: string, data: TenantUpdateInput) =>
    request<SingleResponse<Tenant>>(`${T}/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  uploadLogo: (id: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    // Through request(): a rejected upload now throws instead of resolving with the error body as if it had worked.
    return request<SingleResponse<{ logo_url: string }>>(`${T}/${id}/logo`, { method: "POST", body: form }, FILE_TIMEOUT_MS);
  },
};
