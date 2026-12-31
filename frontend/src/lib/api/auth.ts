import { request } from "./client";

export interface ApiTokenUserInfo {
  must_change_password?: boolean;
  id: string;
  email: string;
  full_name: string;
  role: string;
  role_id: string | null;
  is_superuser: boolean;
  tenant_id: string | null;
  tenant_name: string | null;
  tenant_slug: string | null;
  // null means "no fixed branch" — an Admin/Owner with implicit access to
  // every branch, same convention as tenant_id null for a platform superuser.
  branch_ids?: string[] | null;
  branch_id: string | null;
  branch_name: string | null;
  disabled_modules?: string[];
  permissions: string[];
}

export interface ApiTokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  user: ApiTokenUserInfo;
}

export interface ApiRegisterRequest {
  tenant_name?: string;
  tenant_slug?: string;
  email: string;
  full_name: string;
  password: string;
  phone?: string;
  business_type?: string;
  industry?: string;
  business_category?: string;
  employee_count?: string;
  business_location?: string;
  heard_about?: string;
  referral_code?: string;
  visitor_id?: string;
  /** How the business wants Pesaa to contact it first. */
  preferred_contact?: "email" | "phone" | "whatsapp" | "all";
  main_branch_name?: string;
  country?: string;
  currency?: string;
}

export interface ApiRegisterResponse {
  /** Always false now: a new business is active at once and signed in (older backends may still say true). */
  pending_approval: boolean;
  tenant_slug: string;
  access_token?: string;
  refresh_token?: string;
  user?: ApiTokenResponse["user"];
}

export const authApi = {
  login: (email: string, password: string, tenant_slug?: string) =>
    request<{ data: ApiTokenResponse }>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password, tenant_slug }),
    }),
  register: (data: ApiRegisterRequest) =>
    request<{ data: ApiRegisterResponse }>("/auth/register", {
      method: "POST",
      body: JSON.stringify(data),
    }),
  refresh: (refresh_token: string) =>
    request<{ data: ApiTokenResponse }>("/auth/refresh", {
      method: "POST",
      body: JSON.stringify({ refresh_token }),
    }),
  forgotPassword: (email: string) =>
    request<{ data: { message: string; debug_reset_link?: string; debug_email_delivered?: boolean } }>("/auth/forgot-password", {
      method: "POST",
      body: JSON.stringify({ email }),
    }),
  resetPassword: (token: string, new_password: string) =>
    request<{ message: string }>("/auth/reset-password", {
      method: "POST",
      body: JSON.stringify({ token, new_password }),
    }),
  changePassword: (current_password: string, new_password: string) =>
    request<{ message: string }>("/auth/change-password", {
      method: "POST",
      body: JSON.stringify({ current_password, new_password }),
    }),
};
