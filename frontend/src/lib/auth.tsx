"use client";

import { createContext, useContext, useState, useEffect, useCallback, useMemo, ReactNode } from "react";
import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { prefetchMyEntitlements, useMyProfile } from "./api/hooks";
import { resetBranchScopedQueries } from "./api/queryClient";
import { currentSessionUser } from "./sessionAccess";
import {
  authApi,
  clearStoredTokens,
  clearApiCache,
  setStoredToken,
  setStoredRefreshToken,
  getStoredToken,
  getStoredRefreshToken,
  getActiveBranchId,
  setActiveBranchId as persistActiveBranchId,
  setSessionExpiredHandler,
  type ApiTokenUserInfo,
} from "./api";

export interface User {
  id: string;
  email: string;
  name: string;
  role: string;
  roleId: string | null;
  isSuperuser: boolean;
  tenantId: string | null;
  tenantName: string | null;
  tenantSlug: string | null;
  // null means this user has no fixed branch of their own (an Admin/Owner
  // with implicit access to every branch) — see `activeBranchId` below for
  // how they pick one to act in.
  branchIds?: string[] | null;
  branchId: string | null;
  branchName: string | null;
  /** ERP modules an administrator switched off for this person (never set for the owner). */
  disabledModules: string[];
  /** Set when an administrator gave this person a default password: they must choose their own first. */
  mustChangePassword: boolean;
  permissions: string[];
}

export interface RegisterInput {
  /** Optional: the business is named in onboarding. */
  tenantName?: string;
  tenantSlug?: string;
  email: string;
  fullName: string;
  password: string;
  country?: string;
  // Derived from the selected country (only when that country's real
  // currency is one this platform actually supports) — the backend
  // re-validates it against the same supported list rather than trusting it.
  currency?: string;
  // The business's own contact number — there's no separate "owner phone"
  // field, this maps straight to Tenant.phone (same one Settings edits later).
  phone?: string;
  // Business information — collected on the register form's second step.
  businessType?: string;
  industry?: string;
  businessCategory?: string;
  employeeCount?: string;
  businessLocation?: string;
  heardAbout?: string;
  referralCode?: string;
  /** Anonymous website-visitor id (from the `vid` link parameter), used only for acquisition attribution. */
  visitorId?: string;
  mainBranchName?: string;
  /** "email" (default), "phone" (call) or "whatsapp" — how Pesaa should reach the business first. */
  preferredContact?: "email" | "phone" | "whatsapp" | "all";
}

// Backend permission resources (resource:action, see backend/app/scripts/seed.py)
// that grant access to each ERP module the sidebar/nav exposes.
const MODULE_RESOURCES: Record<string, string[]> = {
  sales: ["orders", "pos", "invoices"],
  pos: ["pos"],
  insurance: ["insurance"],
  hospitality: ["hospitality"],
  discounts: ["discounts"],
  inventory: ["items", "warehouses", "stock", "pricing", "returns"],
  expenses: ["expenses"],
  debts: ["accounts_receivable", "accounts_payable"],
  accounting: [
    "invoices", "chart_of_accounts", "journal_entries", "accounts_payable",
    "accounts_receivable", "banking", "fixed_assets", "budgeting", "tax",
  ],
  // Its own module: cashiers who bank their till cash use it without seeing Accounting.
  cash: ["cash_deposits", "banking"],
  // Tax Management: its own tax_* permissions (backend tenants/service/role.py TAX_ACTIONS).
  tax: ["tax_rules", "tax_returns", "tax_payments", "tax_reconciliation", "tax_adjustments", "tax_settings", "tax_ledger"],
  procurement: ["vendors", "requisitions", "rfq", "purchase_orders", "goods_receipt", "contracts"],
  hr: ["employees", "organization", "recruitment", "attendance", "leave", "payroll", "performance"],
  customers: ["leads", "accounts", "contacts", "opportunities", "activities", "campaigns", "tickets"],
  crm: ["leads", "accounts", "contacts", "opportunities", "activities", "campaigns", "tickets"],
  manufacturing: ["bom", "routing", "mrp", "work_orders", "shop_floor", "quality", "costing"],
  services: ["services", "appointments", "queue"],
  reports: ["reports"],
};

export interface AuthContextType {
  user: User | null;
  login: (email: string, password: string, tenantSlug?: string, rememberMe?: boolean) => Promise<{ ok: boolean; pendingActivation?: boolean; error?: string }>;
  register: (data: RegisterInput) => Promise<{ ok: boolean; pending?: boolean; error?: string }>;
  logout: () => void;
  /** True until the session is restored AND the person's current access has been read. Gate content on this. */
  isLoading: boolean;
  /** True only while the session itself is being restored (token or refresh). The app shell can render once this is false. */
  sessionLoading: boolean;
  /** True while the person's current role, permissions and branches are being read; `user` still holds the token's snapshot. */
  accessPending: boolean;
  hasPermission: (permission: string) => boolean;
  hasAnyPermission: (permissions: string[]) => boolean;
  hasModuleAccess: (module: string) => boolean;
  isSuperAdmin: () => boolean;
  isAdmin: () => boolean;
  // Which branch the signed-in user is currently acting in. For a user
  // with a fixed branch this always equals user.branchId — it can't be
  // overridden client-side (the backend ignores any attempt to anyway).
  // For an unassigned user it's their last-picked branch (persisted
  // locally, null meaning "all branches" / let the server fall back to
  // the tenant's main branch), restored post-mount per hydration rules.
  activeBranchId: string | null;
  setActiveBranchId: (branchId: string | null) => void;
}

function mapUser(u: ApiTokenUserInfo): User {
  return {
    id: u.id,
    email: u.email,
    name: u.full_name,
    role: u.role,
    roleId: u.role_id,
    isSuperuser: u.is_superuser,
    tenantId: u.tenant_id,
    tenantName: u.tenant_name,
    tenantSlug: u.tenant_slug,
    branchIds: u.branch_ids,
    branchId: u.branch_ids && u.branch_ids.length > 1 ? null : u.branch_id ?? u.branch_ids?.[0] ?? null,
    branchName: u.branch_name,
    disabledModules: u.disabled_modules ?? [],
    mustChangePassword: u.must_change_password ?? false,
    permissions: u.permissions ?? [],
  };
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

function decodeToken(token: string): (ApiTokenUserInfo & { exp?: number }) | null {
  try {
    const payload = JSON.parse(atob(token.split(".")[1]));
    return { ...payload, id: payload.id ?? payload.sub };
  } catch {
    return null;
  }
}

function isTokenExpired(token: string): boolean {
  const payload = decodeToken(token);
  if (!payload?.exp) return true;
  return Date.now() / 1000 > payload.exp;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [sessionExpired, setSessionExpired] = useState(false);
  const [activeBranchId, setActiveBranchIdState] = useState<string | null>(null);
  const router = useRouter();
  // A token's role grants are a login-time snapshot. Read current grants on mount,
  // window focus, and periodically so server repairs/revocations apply to active sessions.
  const profile = useMyProfile({enabled: !!user?.tenantId, placeholderData: undefined,
    staleTime: 0, refetchInterval: 15_000, refetchOnWindowFocus: true, retry: 1});
  const currentUser = useMemo(() => currentSessionUser(user, profile.data), [user, profile.data]);
  const checkingAccess = !!user?.tenantId && profile.isPending && !profile.isError;
  // Entitlements depend only on the session, not on the profile: start them together so the content area waits for one
  // round trip, not two in a row. The shell's useMyEntitlements reuses this request.
  const queryClient = useQueryClient();
  useEffect(() => {
    if (user?.tenantId) void prefetchMyEntitlements(queryClient);
  }, [user?.tenantId, queryClient]);

  // Register session expired handler so API client can trigger it
  useEffect(() => {
    setSessionExpiredHandler(() => {
      setUser(null);
      clearApiCache();
      setSessionExpired(true);
    });
  }, []);
  useEffect(() => {
    let cancelled = false;

    const init = async () => {
      if (!cancelled) setActiveBranchIdState(getActiveBranchId());
      const token = getStoredToken();
      if (token && !isTokenExpired(token)) {
        const payload = decodeToken(token);
        if (payload) {
          if (!cancelled) setUser(mapUser(payload));
          if (!cancelled) setIsLoading(false);
          return;
        }
      }
      const refreshToken = getStoredRefreshToken();
      if (!refreshToken) {
        if (!cancelled) setIsLoading(false);
        return;
      }
      try {
        const res = await authApi.refresh(refreshToken);
        setStoredToken(res.data.access_token);
        setStoredRefreshToken(res.data.refresh_token);
        if (!cancelled) setUser(mapUser(res.data.user));
      } catch {
        clearStoredTokens();
      }
      if (!cancelled) setIsLoading(false);
    };

    void init();
    return () => {
      cancelled = true;
    };
  }, []);

  const login = useCallback(async (email: string, password: string, tenantSlug?: string, rememberMe = true): Promise<{ ok: boolean; pendingActivation?: boolean; error?: string }> => {
    try {
      const res = await authApi.login(email, password, tenantSlug);
      setStoredToken(res.data.access_token, rememberMe);
      setStoredRefreshToken(res.data.refresh_token, rememberMe);
      setUser(mapUser(res.data.user));
      return { ok: true };
    } catch (err) {
      const status = (err as { status?: number })?.status;
      const detail = (err as { detail?: string })?.detail;
      if (!status) {
        return { ok: false, error: "Can't reach the server. Check your connection and try again in a moment." };
      }
      if (status === 401) {
        // The backend returns 401 for wrong credentials AND for a suspended
        // account/tenant — those need very different messages, so the
        // generic "invalid credentials" fallback below must not swallow
        // the specific ones the backend already gives us in `detail`.
        if (detail === "This account is awaiting activation") {
          return { ok: false, pendingActivation: true };
        }
        if (detail === "This account has been suspended") {
          return { ok: false, error: "Your business account has been suspended. Please contact support@pesaa.io to have it reactivated." };
        }
        if (detail === "User is inactive") {
          return { ok: false, error: "Your account has been deactivated. Please contact your company admin." };
        }
        return { ok: false, error: "Invalid email or password" };
      }
      return { ok: false, error: detail || "Login failed. Please try again." };
    }
  }, []);

  const register = useCallback(async (data: RegisterInput): Promise<{ ok: boolean; pending?: boolean; error?: string }> => {
    try {
      const res = await authApi.register({
        tenant_name: data.tenantName,
        tenant_slug: data.tenantSlug,
        email: data.email,
        full_name: data.fullName,
        password: data.password,
        country: data.country,
        currency: data.currency,
        phone: data.phone,
        business_type: data.businessType,
        industry: data.industry,
        business_category: data.businessCategory,
        employee_count: data.employeeCount,
        business_location: data.businessLocation,
        heard_about: data.heardAbout,
        referral_code: data.referralCode,
        visitor_id: data.visitorId,
        main_branch_name: data.mainBranchName,
        preferred_contact: data.preferredContact,
      });
      // A new business is active at once: the owner is signed in and goes on to onboarding to choose a plan.
      if (res.data.access_token && res.data.refresh_token && res.data.user) {
        setStoredToken(res.data.access_token, true);
        setStoredRefreshToken(res.data.refresh_token, true);
        setUser(mapUser(res.data.user));
        return { ok: true };
      }
      return { ok: true, pending: res.data.pending_approval };
    } catch (err) {
      const status = (err as { status?: number })?.status;
      const detail = (err as { detail?: string })?.detail;
      if (!status) {
        return { ok: false, error: "Can't reach the server. Check your connection and try again in a moment." };
      }
      return { ok: false, error: detail || "Registration failed. Please try again." };
    }
  }, []);

  const logout = useCallback(() => {
    setUser(null);
    clearStoredTokens();
    setActiveBranchIdState(null);
    persistActiveBranchId(null);
    // Drop cached API responses so the next session never sees stale data
    // from the previous user (logout makes no network request).
    clearApiCache();
  }, []);

  const setActiveBranchId = useCallback((branchId: string | null) => {
    setActiveBranchIdState(branchId);
    persistActiveBranchId(branchId);
    // Lists and reports are scoped to the active branch on the server: reset them so nothing from the previous branch is
    // shown, while the person's profile and the sidebar stay (see lib/api/branchScope.ts).
    resetBranchScopedQueries();
  }, []);

  const hasPermission = useCallback((permission: string): boolean => {
    if (!currentUser) return false;
    if (currentUser.isSuperuser) return true;
    // Removing records is for owners and administrators only; nobody else is offered a Delete action, whatever else they are granted.
    if (permission.endsWith(":delete") && !["admin", "owner", "owner/ceo"].includes(currentUser.role?.toLowerCase() ?? "")) return false;
    // Current server grants take precedence over a legacy role-name fallback.
    if (currentUser.permissions.includes(permission)) return true;
    // Admins and owners get full access always
    const role = currentUser.role?.toLowerCase();
    if (role === "admin" || role === "owner") return true;
    // Without a matching server grant, legacy Viewer sessions fall back to read access.
    if (role === "viewer") {
      const action = permission.split(":")[1];
      return action === "read" || action === "view";
    }
    // Members: check explicit permissions, fall back to allowing everything except admin actions
    if (currentUser.permissions.length > 0) return currentUser.permissions.includes(permission);
    const blocked = ["users:delete", "users:create", "settings:update", "billing:update"];
    return !blocked.includes(permission);
  }, [currentUser]);

  const hasAnyPermission = useCallback((perms: string[]): boolean => {
    return perms.some((p) => hasPermission(p));
  }, [hasPermission]);

  const hasModuleAccess = useCallback((module: string): boolean => {
    if (!currentUser) return false;
    if (currentUser.isSuperuser) return true;
    const key = module.toLowerCase();
    if (currentUser.disabledModules.includes(key)) return false;
    if (key === "customers" && currentUser.disabledModules.includes("sales")) return false;
    // Admins and owners always see all modules
    const role = currentUser.role?.toLowerCase();
    if (role === "admin" || role === "owner") return true;
    if (key === "reports") return currentUser.permissions.includes("reports:read");
    // Members see all modules
    if (role === "member") return true;
    // Viewers see all modules (read-only enforced at action level)
    if (role === "viewer") return true;
    // Fall back to permission check for custom roles
    const resources = MODULE_RESOURCES[key];
    if (!resources) return currentUser.permissions.some((p) => p.startsWith(key + ":"));
    return currentUser.permissions.some((p) => resources.some((r) => p.startsWith(r + ":")));
  }, [currentUser]);

  const isSuperAdmin = useCallback((): boolean => currentUser?.role === "superadmin" || (currentUser?.isSuperuser ?? false), [currentUser]);
  const isAdmin = useCallback((): boolean => currentUser?.role === "admin" || isSuperAdmin(), [currentUser, isSuperAdmin]);

  const value = useMemo(() => ({
    user: currentUser, login, register, logout, isLoading: isLoading || checkingAccess,
    sessionLoading: isLoading, accessPending: checkingAccess,
    hasPermission, hasAnyPermission, hasModuleAccess,
    isSuperAdmin, isAdmin, activeBranchId, setActiveBranchId,
  }), [currentUser, checkingAccess, login, register, logout, isLoading, hasPermission, hasAnyPermission, hasModuleAccess, isSuperAdmin, isAdmin, activeBranchId, setActiveBranchId]);

  return (
    <AuthContext.Provider value={value}>
      {children}
      {sessionExpired && (
        <div className="fixed inset-0 z-[9999] flex items-center justify-center bg-black/50 backdrop-blur-sm">
          <div className="bg-card border border-border rounded-2xl shadow-2xl p-6 w-full max-w-sm mx-4">
            <div className="w-12 h-12 rounded-full bg-amber-500/10 flex items-center justify-center mx-auto mb-4">
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="text-amber-500">
                <circle cx="12" cy="12" r="10" />
                <line x1="12" y1="8" x2="12" y2="12" />
                <line x1="12" y1="16" x2="12.01" y2="16" />
              </svg>
            </div>
            <h2 className="text-base font-bold text-foreground text-center">Session Expired</h2>
            <p className="text-sm text-muted text-center mt-1 mb-5">
              Your session has expired. Please log in again to continue.
            </p>
            <button
              onClick={() => {
                setSessionExpired(false);
                router.push("/login");
              }}
              className="w-full py-2.5 rounded-xl bg-accent hover:bg-accent/90 text-white text-sm font-semibold transition-colors"
            >
              Log in again
            </button>
          </div>
        </div>
      )}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used within AuthProvider");
  return context;
}
