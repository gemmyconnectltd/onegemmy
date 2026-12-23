"use client";
import { SubscriptionManager, LiveBillingList } from "@/components/billing/LiveBilling";
import { COUNTRY_NAMES } from "@/lib/countries";
import { useState } from "react";
import { Suspense } from "react";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import {
  ArrowLeft, UserPlus, Loader2,
  CheckCircle, XCircle, Building2, Layers,
  Plus, Trash2, X, 
  AlertTriangle, Crown, Power,
  KeyRound,
} from "lucide-react";
import { PageLoader } from "@/components/ui/PageLoader";
import { Toggle } from "@/components/ui/Toggle";
import { useConfirmDialog } from "@/components/ui/ConfirmDialog";
import {
  useTenant, useTenantStats, useTenantUsers, useActivateTenant,
  useTenantDepartments, useCreateDepartment,
  useDeleteDepartment, useTenantRoles,
  useTenantBranches, useCreateBranch, useDeleteBranch,
  useUpdateTenant, useTenantLimits, useTenantRecords,
} from "@/lib/api/hooks";
import { tenantStatusLabel } from "@/lib/api/admin";
import { useAppConfig } from "@/lib/appConfig";
import { Drawer } from "@/components/ui/Drawer";
import { Field, Input, Select, FormFooter } from "@/components/ui/Form";
import { BulkActionBar } from "@/components/ui/BulkActionBar";
import { useBulkSelection } from "@/lib/useBulkSelection";
import FeaturesPanel from "./FeaturesPanel";
import UserFeatureAccess from "./UserFeatureAccess";
import InviteBusinessUser from "./InviteBusinessUser";
import { TransferOwnershipDrawer } from "./TransferOwnership";
import { SalespersonSettings, salespersonSummary } from "./SalespersonSettings";
import { RolesManager } from "./RolesManager";
import { Button } from "@/components/ui/Button";
import { BusinessShell, SubTabs } from "@/components/business/BusinessShell";
import { ControlCenter } from "@/components/business/ControlCenter";
import { DiscountsPanel } from "@/components/business/DiscountsPanel";
import { LocationsPanel } from "@/components/business/LocationsPanel";
import { ProfileTab } from "@/components/business/ProfileTab";
import { ActionMenu } from "@/components/tenants/ActionMenu";
import { SecurityPanel, UsagePanel, type PanelTab } from "./TenantPanels";
import { TenantRecords } from "./TenantRecords";

const PANEL_TABS: readonly PanelTab[] = [
  "overview", "profile", "records", "discounts", "users", "user-access", "branches", "subscription",
  "usage", "invoices", "modules", "approvals", "activity", "security", "operations",
];

type BusinessProfileDraft = {
  name: string;
  slug: string;
  phone: string;
  address: string;
  city: string;
  country: string;
  website: string;
  business_type: string;
  industry: string;
  business_category: string;
  employee_count: string;
  business_location: string;
  heard_about: string;
  preferred_contact: "email" | "phone" | "whatsapp" | "all";
};

function TenantDetailPageInner() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { currencies } = useAppConfig();

  const [acting, setActing] = useState(false);
  const [notice, setNotice] = useState<{ kind: "error" | "success"; text: string } | null>(null);
  const searchParams = useSearchParams();
  const tab = PANEL_TABS.find((key) => key === searchParams.get("tab")) ?? "overview";
  const selectTab = (next: PanelTab) => {
    const params = new URLSearchParams(searchParams.toString());
    params.set("tab", next);
    router.replace(`/tenants/${encodeURIComponent(id)}?${params.toString()}`, { scroll: false });
  };
  const [usersSub, setUsersSub] = useState<"users" | "departments" | "roles">("users");
  const [editForm, setEditForm] = useState<BusinessProfileDraft | null>(null);
  const [showInvite, setShowInvite] = useState(false);
  const [transferOpen, setTransferOpen] = useState(false);
  const [showAddDept, setShowAddDept] = useState(false);
  const [showAddBranch, setShowAddBranch] = useState(false);

  const [deptForm, setDeptForm] = useState({ name: "", description: "" });
  const [branchForm, setBranchForm] = useState({ name: "", location: "" });

  const { data: tenant, isLoading: tenantLoading, isError: tenantError } = useTenant(id);
  const { data: stats } = useTenantStats(id);
  const { data: usersData, isError: usersError } = useTenantUsers(id);
  const { data: departmentsData, isError: deptsError } = useTenantDepartments(id);
  const { data: rolesData } = useTenantRoles(id);
  const { data: branchesData, isError: branchesError } = useTenantBranches(id);
  const { data: limits } = useTenantLimits(id);
  const audit = useTenantRecords(id, "activity");
  const tenantEvents = audit.data?.items ?? [];

  const users = usersData?.items ?? [];
  const departments = departmentsData?.items ?? [];
  const roles = rolesData?.items ?? [];
  const branches = branchesData?.items ?? [];

  const loading = tenantLoading;
  // Only the tenant itself is essential: stats/users/branches failing must not hide the whole page.
  const coreError = tenantError;

  const activateTenant = useActivateTenant();
  const updateTenant = useUpdateTenant();
  const { confirm, dialog: confirmDialog } = useConfirmDialog();
  const createDepartment = useCreateDepartment();
  const deleteDepartment = useDeleteDepartment();
  const createBranch = useCreateBranch();
  const deleteBranch = useDeleteBranch();

  const bulkDepartments = useBulkSelection(departments.map((d) => d.id));
  const bulkBranches = useBulkSelection(branches.map((b) => b.id));
  const [bulkDeleting, setBulkDeleting] = useState(false);

  function confirmBulkDeleteDepartments() {
    confirm({
      title: "Delete departments?",
      message: `Delete ${bulkDepartments.count} selected department${bulkDepartments.count === 1 ? "" : "s"}?`,
      confirmLabel: "Delete",
      danger: true,
      onConfirm: async () => {
        setBulkDeleting(true);
        await Promise.allSettled(Array.from(bulkDepartments.selected).map((departmentId) => deleteDepartment.mutateAsync({ tenantId: id, departmentId })));
        setBulkDeleting(false);
        bulkDepartments.clear();
      },
    });
  }

  function confirmBulkDeleteBranches() {
    confirm({
      title: "Delete branches?",
      message: `Delete ${bulkBranches.count} selected branch${bulkBranches.count === 1 ? "" : "es"}?`,
      confirmLabel: "Delete",
      danger: true,
      onConfirm: async () => {
        setBulkDeleting(true);
        await Promise.allSettled(Array.from(bulkBranches.selected).map((branchId) => deleteBranch.mutateAsync({ tenantId: id, branchId })));
        setBulkDeleting(false);
        bulkBranches.clear();
      },
    });
  }

  // Suspending needs a reason and a typed confirmation (Operations tab); reactivating does not.
  const toggleStatus = () => {
    if (!tenant) return;
    if (tenant.is_active) { selectTab("operations"); return; }
    setActing(true);
    setNotice(null);
    activateTenant.mutate({ id }, {
      onSuccess: () => setNotice({ kind: "success", text: "Business reactivated" }),
      onError: () => setNotice({ kind: "error", text: "Failed to update status" }),
      onSettled: () => setActing(false),
    });
  };

  const changeCurrency = (code: string) => {
    if (!tenant || code === tenant.currency) return;
    confirm({
      title: "Change currency?",
      message: `Change ${tenant.name}'s currency to ${code}? Amounts already recorded are not converted — only new display formatting changes.`,
      confirmLabel: "Change",
      onConfirm: () => {
        setNotice(null);
        updateTenant.mutate({ id, data: { currency: code } }, {
          onSuccess: () => setNotice({ kind: "success", text: `Currency changed to ${code}` }),
          onError: () => setNotice({ kind: "error", text: "Failed to change currency" }),
        });
      },
    });
  };

  const toggleVat = () => {
    if (!tenant) return;
    const next = !tenant.vat_enabled;
    setNotice(null);
    updateTenant.mutate({ id, data: { vat_enabled: next } }, {
      onSuccess: () => setNotice({ kind: "success", text: `VAT ${next ? "enabled" : "disabled"} for ${tenant.name}` }),
      onError: () => setNotice({ kind: "error", text: "Failed to update VAT" }),
    });
  };

  const toggleMultiBranch = () => {
    if (!tenant) return;
    const next = !tenant.multi_branch;
    setNotice(null);
    updateTenant.mutate({ id, data: { multi_branch: next } }, {
      onSuccess: () => setNotice({ kind: "success", text: `Multi-branch ${next ? "enabled" : "disabled"} for ${tenant.name}` }),
      onError: () => setNotice({ kind: "error", text: "Failed to update multi-branch" }),
    });
  };

  const toggleBranchPricing = () => {
    if (!tenant) return;
    const next = !tenant.branch_pricing;
    setNotice(null);
    updateTenant.mutate({ id, data: { branch_pricing: next } }, {
      onSuccess: () => setNotice({ kind: "success", text: `Branch prices ${next ? "switched on" : "switched off"} for ${tenant.name}. ${next ? "Inventory now shows a Branch prices tab." : "Every branch sells at the default price again; saved branch prices are kept."}` }),
      onError: () => setNotice({ kind: "error", text: "Branch prices could not be changed. Try again." }),
    });
  };

  const toggleWholesale = () => {
    if (!tenant) return;
    const next = !tenant.wholesale;
    setNotice(null);
    updateTenant.mutate({ id, data: { wholesale: next } }, {
      onSuccess: () => setNotice({ kind: "success", text: `Wholesale ${next ? "switched on" : "switched off"} for ${tenant.name}. ${next ? "They now see wholesale prices, the POS Retail/Wholesale switch and wholesale customers." : "Wholesale is hidden everywhere and the POS sells at retail only; saved wholesale prices and past orders are kept."}` }),
      onError: () => setNotice({ kind: "error", text: "Wholesale could not be changed. Try again." }),
    });
  };

  const toggleSaleOptions = () => {
    if (!tenant) return;
    const next = !tenant.sale_options;
    setNotice(null);
    updateTenant.mutate({ id, data: { sale_options: next } }, {
      onSuccess: () => setNotice({ kind: "success", text: `Sale options ${next ? "switched on" : "switched off"} for ${tenant.name}. ${next ? "With Manufacturing on, their finished products can be sold as a Refill or with a New container, each at its own price, and the POS shows both." : "The POS no longer offers Refill / New container; saved options and past sales are kept."}` }),
      onError: () => setNotice({ kind: "error", text: "Sale options could not be changed. Try again." }),
    });
  };

  const toggleOnlineShop = () => {
    if (!tenant) return;
    const next = !tenant.online_shop;
    setNotice(null);
    updateTenant.mutate({ id, data: { online_shop: next } }, {
      onSuccess: () => setNotice({ kind: "success", text: `Online shop ${next ? "opened" : "closed"} for ${tenant.name}. ${next ? `Customers can now browse its products and place orders at ${tenant.slug}.shop.pesaa.io; orders arrive in Sales as pending sales orders.` : "The shop shows as closed; orders already placed stay in Sales."}` }),
      onError: () => setNotice({ kind: "error", text: "The online shop could not be changed. Try again." }),
    });
  };

  const [salespersonOpen, setSalespersonOpen] = useState(false);
  const saveSalesperson = (data: { pos_salesperson_picker: boolean; pos_salesperson_rules: NonNullable<typeof tenant>["pos_salesperson_rules"] }) => {
    if (!tenant) return;
    setNotice(null);
    updateTenant.mutate({ id, data }, {
      onSuccess: () => { setSalespersonOpen(false); setNotice({ kind: "success", text: `POS salesperson settings saved for ${tenant.name}.` }); },
      onError: () => setNotice({ kind: "error", text: "The POS salesperson settings could not be saved. Try again." }),
    });
  };

  const toggleSalespersonPicker = () => {
    if (!tenant) return;
    const next = !tenant.pos_salesperson_picker;
    setNotice(null);
    updateTenant.mutate({ id, data: { pos_salesperson_picker: next } }, {
      onSuccess: () => setNotice({ kind: "success", text: `Choosing the salesperson ${next ? "switched on" : "switched off"} for ${tenant.name}. ${next ? "The owner, and people they give the \"Choose the salesperson\" permission, can credit a POS sale to someone else." : "Every POS sale is credited to the person who rings it up; past sales keep their salesperson."}` }),
      onError: () => setNotice({ kind: "error", text: "Choosing the salesperson could not be changed. Try again." }),
    });
  };

  const toggleBranchPricingSelfService = () => {
    if (!tenant) return;
    const next = !(tenant.branch_pricing_self_service ?? true);
    setNotice(null);
    updateTenant.mutate({ id, data: { branch_pricing_self_service: next } }, {
      onSuccess: () => setNotice({ kind: "success", text: next ? `${tenant.name}'s owner can now switch branch prices on and off in Business Settings.` : `Only Pesaa can switch branch prices for ${tenant.name} now; the owner's switch is hidden.` }),
      onError: () => setNotice({ kind: "error", text: "Could not change who manages branch prices. Try again." }),
    });
  };

  const openInvite = () => {
    setNotice(null);
    setShowInvite(true);
  };

  const handleCreateDepartment = (e: React.FormEvent) => {
    e.preventDefault();
    createDepartment.mutate({ tenantId: id, data: deptForm }, {
      onSuccess: () => {
        setShowAddDept(false);
        setDeptForm({ name: "", description: "" });
        setNotice({ kind: "success", text: "Department created" });
      },
      onError: (err: unknown) => setNotice({ kind: "error", text: (err as { detail?: string })?.detail ?? "Failed to create department" }),
    });
  };

  const handleRemoveDepartment = (d: { id: string; name: string }) => {
    confirm({
      title: "Delete department?",
      message: `Delete department "${d.name}"?`,
      confirmLabel: "Delete",
      danger: true,
      onConfirm: () => {
        deleteDepartment.mutate({ tenantId: id, departmentId: d.id }, {
          onSuccess: () => setNotice({ kind: "success", text: "Department deleted" }),
          onError: (err: unknown) => setNotice({ kind: "error", text: (err as { detail?: string })?.detail ?? "Failed to delete department" }),
        });
      },
    });
  };

  const handleCreateBranch = (e: React.FormEvent) => {
    e.preventDefault();
    createBranch.mutate({ tenantId: id, data: branchForm }, {
      onSuccess: () => {
        setShowAddBranch(false);
        setBranchForm({ name: "", location: "" });
        setNotice({ kind: "success", text: "Branch created" });
      },
      onError: (err: unknown) => setNotice({ kind: "error", text: (err as { detail?: string })?.detail ?? "Failed to create branch" }),
    });
  };

  const handleRemoveBranch = (b: { id: string; name: string }) => {
    confirm({
      title: "Delete branch?",
      message: `Delete branch "${b.name}"?`,
      confirmLabel: "Delete",
      danger: true,
      onConfirm: () => {
        deleteBranch.mutate({ tenantId: id, branchId: b.id }, {
          onSuccess: () => setNotice({ kind: "success", text: "Branch deleted" }),
          onError: (err: unknown) => setNotice({ kind: "error", text: (err as { detail?: string })?.detail ?? "Failed to delete branch" }),
        });
      },
    });
  };

  if (loading) return <PageLoader />;

  if (coreError || !tenant) return (
    <div className="space-y-4">
      <button onClick={() => router.back()} className="flex items-center gap-2 text-sm text-muted hover:text-foreground transition-colors">
        <ArrowLeft size={14} /> Back
      </button>
      <div className="text-red-600 dark:text-red-400 text-sm bg-red-500/10 border border-red-500/20 rounded-xl px-4 py-3">{coreError ? "Failed to load tenant" : "Tenant not found"}</div>
    </div>
  );

  // fmtMoney's default symbol comes from the logged-in super admin's own
  // session currency, not this tenant's — on this page it must always be
  // *this* tenant's currency, or Revenue shows the wrong symbol whenever an
  // admin (or one with no tenant, defaulting to RWF) views a business on a
  // different currency, same as the currency picker just above it does.
  const tenantCurrencySymbol = currencies.find((cur) => cur.code === tenant.currency)?.symbol ?? tenant.currency;

  const openEditProfile = () => setEditForm({
    name: tenant.name.trim(),
    slug: tenant.slug,
    phone: tenant.phone ?? "",
    address: tenant.address ?? "",
    city: tenant.city ?? "",
    country: tenant.country ?? "",
    website: tenant.website ?? "",
    business_type: tenant.business_type ?? "",
    industry: tenant.industry ?? "",
    business_category: tenant.business_category ?? "",
    employee_count: tenant.employee_count ?? "",
    business_location: tenant.business_location ?? "",
    heard_about: tenant.heard_about ?? "",
    preferred_contact: tenant.preferred_contact ?? "email",
  });

  const controls = (
    <div className="flex flex-wrap items-center gap-3">
      <Select value={tenant.currency} disabled={updateTenant.isPending} onChange={(e) => changeCurrency(e.target.value)} className="w-auto! text-sm font-semibold" aria-label="Tenant currency">
        {currencies.map((cur) => (<option key={cur.code} value={cur.code}>{cur.code} &middot; {cur.name}</option>))}
      </Select>
      <div className="flex items-center gap-2 rounded-xl border border-border bg-surface px-3 py-2">
        <Toggle checked={tenant.vat_enabled} onChange={toggleVat} disabled={updateTenant.isPending} size="sm" label={tenant.vat_enabled ? `Disable VAT for ${tenant.name}` : `Enable VAT for ${tenant.name}`} />
        <span className="text-sm font-medium text-foreground">VAT {tenant.vat_enabled ? "on" : "off"}</span>
      </div>
      <div className="flex items-center gap-2 rounded-xl border border-border bg-surface px-3 py-2">
        <Toggle checked={tenant.multi_branch ?? false} onChange={toggleMultiBranch} disabled={updateTenant.isPending} size="sm" label={tenant.multi_branch ? `Disable multi-branch for ${tenant.name}` : `Enable multi-branch for ${tenant.name}`} />
        <span className="text-sm font-medium text-foreground">Multi-branch {tenant.multi_branch ? "on" : "off"}</span>
      </div>
      <div className="flex items-center gap-2 rounded-xl border border-border bg-surface px-3 py-2" title="Different selling prices per branch, and hiding products in branches that don't sell them">
        <Toggle checked={tenant.branch_pricing ?? false} onChange={toggleBranchPricing} disabled={updateTenant.isPending} size="sm" label={tenant.branch_pricing ? `Switch off branch prices for ${tenant.name}` : `Switch on branch prices for ${tenant.name}`} />
        <span className="text-sm font-medium text-foreground">Branch prices {tenant.branch_pricing ? "on" : "off"}</span>
      </div>
      <div className="flex items-center gap-2 rounded-xl border border-border bg-surface px-3 py-2" title="Selling at wholesale: wholesale prices, the POS Retail/Wholesale switch, wholesale customers and the sales split by channel">
        <Toggle checked={tenant.wholesale ?? false} onChange={toggleWholesale} disabled={updateTenant.isPending} size="sm" label={tenant.wholesale ? `Switch off wholesale for ${tenant.name}` : `Switch on wholesale for ${tenant.name}`} />
        <span className="text-sm font-medium text-foreground">Wholesale {tenant.wholesale ? "on" : "off"}</span>
      </div>
      <div className="flex items-center gap-2 rounded-xl border border-border bg-surface px-3 py-2" title="Manufacturing businesses: sell one product as a Refill (customer's own container) or with a New container, each at its own price and taking its own packaging">
        <Toggle checked={tenant.sale_options ?? false} onChange={toggleSaleOptions} disabled={updateTenant.isPending} size="sm" label={tenant.sale_options ? `Switch off sale options for ${tenant.name}` : `Switch on sale options for ${tenant.name}`} />
        <span className="text-sm font-medium text-foreground">Refill / New container {tenant.sale_options ? "on" : "off"}</span>
      </div>
      <div className="flex items-center gap-2 rounded-xl border border-border bg-surface px-3 py-2" title="Pesaa Shop: a public online shop where customers browse this business's products and place orders (pending sales orders)">
        <Toggle checked={tenant.online_shop ?? false} onChange={toggleOnlineShop} disabled={updateTenant.isPending} size="sm" label={tenant.online_shop ? `Close the online shop for ${tenant.name}` : `Open the online shop for ${tenant.name}`} />
        <span className="text-sm font-medium text-foreground">Online shop {tenant.online_shop ? "on" : "off"}</span>
      </div>
      <div className="flex items-center gap-2 rounded-xl border border-border bg-surface px-3 py-2" title="At the POS, the owner and people with the &quot;Choose the salesperson&quot; permission can credit a sale to another salesperson">
        <Toggle checked={tenant.pos_salesperson_picker ?? false} onChange={toggleSalespersonPicker} disabled={updateTenant.isPending} size="sm" label={tenant.pos_salesperson_picker ? `Switch off choosing the salesperson for ${tenant.name}` : `Switch on choosing the salesperson for ${tenant.name}`} />
        <span className="text-sm font-medium text-foreground">POS salesperson {salespersonSummary(tenant).toLowerCase()}</span>
        <button type="button" onClick={() => setSalespersonOpen(true)} className="text-[12px] font-medium text-accent hover:underline focus-visible:outline-2 focus-visible:outline-accent">Settings</button>
        {salespersonOpen && <SalespersonSettings tenant={tenant} open onClose={() => setSalespersonOpen(false)} saving={updateTenant.isPending} onSave={saveSalesperson} />}
      </div>
      <div className="flex items-center gap-2 rounded-xl border border-border bg-surface px-3 py-2" title="Whether the business owner may switch branch prices on and off themselves in Business Settings">
        <Toggle checked={tenant.branch_pricing_self_service ?? true} onChange={toggleBranchPricingSelfService} disabled={updateTenant.isPending} size="sm" label={(tenant.branch_pricing_self_service ?? true) ? `Stop ${tenant.name} managing branch prices` : `Allow ${tenant.name} to manage branch prices`} />
        <span className="text-sm font-medium text-foreground">Allow business to manage branch prices</span>
      </div>
      <div className="flex items-center gap-2 rounded-xl border border-border bg-surface px-3 py-2">
        <Toggle checked={tenant.is_active} onChange={toggleStatus} loading={acting} size="sm" label={tenant.is_active ? `Suspend ${tenant.name}` : `${tenant.subscription_status === "pending" ? "Approve" : "Activate"} ${tenant.name}`} />
        <span className="text-sm font-medium text-foreground">{tenantStatusLabel(tenant)}</span>
      </div>
    </div>
  );
  const panelProps = { tenant, stats, limits, branches, usersCount: users.length, go: selectTab };

  return (
    <div className="space-y-5">
      {confirmDialog}

      <BusinessShell tenant={tenant} panel={tab}
        actions={
        <>
          <Button variant="outline" onClick={() => selectTab("subscription")}><Crown size={14} /> Change Plan</Button>
          <Button variant="primary" type="button" onClick={openInvite}><UserPlus size={14} /> Invite User</Button>
          <ActionMenu label="More actions" items={[
            { label: "Edit business profile", icon: <Building2 size={14} />, onSelect: openEditProfile },
            { label: "Transfer ownership…", disabled: !!tenant.archived_at, icon: <KeyRound size={14} />, onSelect: () => setTransferOpen(true) },
            { label: tenant.is_active ? "Suspend business…" : "Activate business", disabled: !!tenant.archived_at, icon: <Power size={14} />, danger: tenant.is_active, onSelect: toggleStatus },
          ]} />
        </>
        }
        notice={notice ? (
        <div className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-3 text-sm ${notice.kind === "error" ? "border-red-500/20 bg-red-500/10 text-red-600 dark:text-red-400" : "border-emerald-500/20 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400"}`}>
          <span className="flex items-center gap-2">{notice.kind === "error" ? <XCircle size={14} /> : <CheckCircle size={14} />}{notice.text}</span>
          <button onClick={() => setNotice(null)} aria-label="Dismiss" className="text-muted transition-colors hover:text-foreground"><X size={14} /></button>
        </div>
      ) : null}>
      <div>
        <div className="min-w-0 space-y-6">
          {tab === "user-access" && <UserFeatureAccess tenantId={id} />}
          {tab === "overview" && <ControlCenter tenant={tenant} stats={stats} limits={limits} branches={branches} usersCount={users.length} events={tenantEvents} />}
          {tab === "discounts" && <DiscountsPanel tenant={tenant} />}
          {(tab === "profile" || tab === "operations") && <ProfileTab tenant={tenant} users={users} controls={controls} events={tenantEvents} onEdit={openEditProfile} />}
          {["subscription", "usage", "invoices"].includes(tab) && <SubTabs label="Subscription and billing" active={tab} onSelect={(k) => selectTab(k as PanelTab)} items={[{ key: "subscription", label: "Subscription" }, { key: "usage", label: "Usage" }, { key: "invoices", label: "Invoices" }]} />}
          {tab === "records" && <TenantRecords tenantId={id} currency={tenant.currency} />}
          {tab === "subscription" && <SubscriptionManager tenantId={id} />}
          {tab === "modules" && <FeaturesPanel tenantId={id} />}
          {tab === "usage" && <UsagePanel {...panelProps} currencySymbol={tenantCurrencySymbol} />}
          {tab === "invoices" && <LiveBillingList kind="invoices" tenantId={id} />}
          {tab === "approvals" && <TenantRecords tenantId={id} currency={tenant.currency} initialSection="approvals" />}
          {tab === "security" && <SecurityPanel tenant={tenant} usersCount={users.length} inactiveUsers={users.filter((u) => !u.is_active).length} events={tenantEvents} eventsLoading={audit.isLoading} />}
          {tab === "activity" && <TenantRecords tenantId={id} currency={tenant.currency} initialSection="activity" />}
          {(tab === "users" || tab === "user-access") && (
            <SubTabs label="User management" active={tab === "user-access" ? "access" : usersSub}
              onSelect={(k) => { if (k === "access") selectTab("user-access"); else { setUsersSub(k as typeof usersSub); if (tab !== "users") selectTab("users"); } }}
              items={[{ key: "users", label: "Users", count: users.length }, { key: "departments", label: "Departments", count: departments.length }, { key: "roles", label: "Roles", count: roles.length }, { key: "access", label: "Team access" }]} />
          )}

      {/* Users panel */}
      {tab === "users" && usersError && (
        <div role="alert" className="flex items-center gap-3 rounded-xl border border-red-500/20 bg-red-500/10 px-4 py-3 text-sm text-red-600 dark:text-red-400"><AlertTriangle size={15} /> Could not load the users for this business (the server returned an error).</div>
      )}
      {tab === "users" && usersSub === "users" && <UserFeatureAccess tenantId={id} onInvite={openInvite} />}

      {tab === "users" && usersSub === "departments" && (
        <div className="bg-card border border-border rounded-xl overflow-hidden">
          <div className="px-5 py-4 border-b border-border flex items-center justify-between">
            <h2 className="text-sm font-bold text-foreground">Departments ({departments.length})</h2>
            <button onClick={() => setShowAddDept(true)} className="flex items-center gap-1.5 text-[12px] font-semibold text-accent hover:underline transition-colors">
              <Plus size={13} /> Add
            </button>
          </div>
          {deptsError && (
            <div className="px-5 py-3 text-red-600 dark:text-red-400 text-sm bg-red-500/10 border-b border-red-500/20">Failed to load departments.</div>
          )}
          {departments.length === 0 ? (
            <div className="py-12 text-center">
              <Layers size={28} className="text-muted/30 mx-auto mb-2" />
              <p className="text-sm text-muted">No departments yet</p>
              <Button variant="primary" size="sm" onClick={() => setShowAddDept(true)}>
                <Plus size={13} /> Add a department
              </Button>
            </div>
          ) : (
            <>
              {bulkDepartments.count > 0 && (
                <div className="px-5 py-3 border-b border-border">
                  <BulkActionBar count={bulkDepartments.count} label="department" onDelete={confirmBulkDeleteDepartments} onClear={bulkDepartments.clear} deleting={bulkDeleting} />
                </div>
              )}
            <div className="divide-y divide-border">
              {departments.map((d) => (
                <div key={d.id} className="px-5 py-3.5 flex flex-wrap items-center justify-between gap-3 hover:bg-surface/40 transition-colors">
                  <div className="flex items-center gap-3 min-w-0">
                    <input type="checkbox" checked={bulkDepartments.selected.has(d.id)} onChange={() => bulkDepartments.toggle(d.id)} className="w-4 h-4 rounded shrink-0" />
                    <div className="min-w-0">
                      <p className="text-sm font-medium text-foreground">{d.name}</p>
                      {d.description && <p className="text-[11px] text-muted mt-0.5 truncate">{d.description}</p>}
                    </div>
                  </div>
                  <Button variant="danger" size="sm"
                    onClick={() => handleRemoveDepartment(d)}
                    disabled={deleteDepartment.isPending && deleteDepartment.variables?.departmentId === d.id}
                  >
                    {deleteDepartment.isPending && deleteDepartment.variables?.departmentId === d.id
                      ? <Loader2 size={13} className="animate-spin" />
                      : <Trash2 size={13} />} Delete
                  </Button>
                </div>
              ))}
            </div>
            </>
          )}
        </div>
      )}

      {/* Roles panel */}
      {tab === "users" && usersSub === "roles" && <RolesManager tenantId={id} tenantName={tenant.name} />}

      {/* Branches & warehouses panel */}
      {tab === "branches" && (
        <>
          {branchesError && <div role="alert" className="rounded-xl border border-red-500/20 bg-red-500/10 px-4 py-3 text-sm text-red-600 dark:text-red-400">Failed to load branches.</div>}
          {bulkBranches.count > 0 && <BulkActionBar count={bulkBranches.count} label="branch" pluralLabel="branches" onDelete={confirmBulkDeleteBranches} onClear={bulkBranches.clear} deleting={bulkDeleting} />}
          <LocationsPanel tenant={tenant} onAddBranch={() => setShowAddBranch(true)} bulk={{ selected: bulkBranches.selected, toggle: bulkBranches.toggle }}
            deletingId={deleteBranch.isPending ? deleteBranch.variables?.branchId ?? null : null} onDeleteBranch={(branchId, name) => handleRemoveBranch({ id: branchId, name } as (typeof branches)[number])} />
        </>
      )}
        </div>
      </div>

      </BusinessShell>

      {editForm && <Drawer open onClose={() => setEditForm(null)} title="Edit business profile" description={`Update registration and contact details for ${tenant.name}`}>
        <form className="space-y-5 p-5" onSubmit={e => {
          e.preventDefault();
          updateTenant.mutate({
            id,
            data: {
              name: editForm.name.trim(),
              slug: editForm.slug.trim(),
              phone: editForm.phone.trim() || null,
              address: editForm.address.trim() || null,
              city: editForm.city.trim() || null,
              country: editForm.country.trim() || null,
              website: editForm.website.trim() || null,
              business_type: editForm.business_type || null,
              industry: editForm.industry.trim() || null,
              business_category: editForm.business_category.trim() || null,
              employee_count: editForm.employee_count.trim() || null,
              business_location: editForm.business_location.trim() || null,
              heard_about: editForm.heard_about.trim() || null,
              preferred_contact: editForm.preferred_contact,
            },
          }, {
            onSuccess: () => setEditForm(null),
            onError: () => setNotice({ kind: "error", text: "Could not save business profile" }),
          });
        }}>
          <div className="space-y-3">
            <h2 className="pesaa-card-title">Business details</h2>
            {([
              ["name", "Business name", true],
              ["slug", "Business URL slug", true],
              ["phone", "Business phone", false],
              ["address", "Address", false],
              ["city", "City", false],
              ["website", "Website", false],
            ] as const).map(([key, label, required]) => (
              <Field key={key} label={label} required={required}>
                <Input required={required} value={editForm[key]} onChange={(e) => setEditForm({ ...editForm, [key]: e.target.value })} />
              </Field>
            ))}
            <Field label="Country">
              <Select value={editForm.country} onChange={(e) => setEditForm({ ...editForm, country: e.target.value })}>
                <option value="">Not specified</option>
                {COUNTRY_NAMES.map((country) => <option key={country} value={country}>{country}</option>)}
              </Select>
            </Field>
            <Field label="Preferred contact">
              <Select value={editForm.preferred_contact} onChange={(e) => {
                const value = e.target.value;
                if (value === "email" || value === "phone" || value === "whatsapp" || value === "all") {
                  setEditForm({ ...editForm, preferred_contact: value });
                }
              }}>
                <option value="email">Email</option><option value="phone">Phone call</option><option value="whatsapp">WhatsApp</option><option value="all">All</option>
              </Select>
            </Field>
          </div>
          <div className="space-y-3">
            <h2 className="pesaa-card-title">Registration details</h2>
            <Field label="Business type">
              <Select value={editForm.business_type} onChange={(e) => setEditForm({ ...editForm, business_type: e.target.value })}>
                <option value="">Not specified</option>
                <option value="sole">Sole proprietorship</option>
                <option value="partnership">Partnership</option>
                <option value="llc">Limited liability company</option>
                <option value="franchise">Franchise</option>
                <option value="unregistered">Not registered</option>
              </Select>
            </Field>
            {([
              ["industry", "Industry"],
              ["business_category", "Business category"],
              ["employee_count", "Employee range"],
              ["business_location", "Business location"],
              ["heard_about", "How they heard about us"],
            ] as const).map(([key, label]) => (
              <Field key={key} label={label}>
                <Input value={editForm[key]} onChange={(e) => setEditForm({ ...editForm, [key]: e.target.value })} />
              </Field>
            ))}
          </div>
          <FormFooter submitLabel="Save profile" onCancel={() => setEditForm(null)} disabled={updateTenant.isPending} />
        </form>
      </Drawer>}
      {/* Change plan drawer */}
      {/* Invite drawer */}
      <InviteBusinessUser tenantId={id} open={showInvite} onClose={() => setShowInvite(false)} />
      {transferOpen && <TransferOwnershipDrawer tenant={tenant} users={users} onClose={() => setTransferOpen(false)} onDone={(text) => setNotice({ kind: "success", text })} />}

      {/* Add department drawer */}
      <Drawer open={showAddDept} onClose={() => setShowAddDept(false)} title="Add Department" description={`Create a department in ${tenant.name}`}>
        <form onSubmit={handleCreateDepartment} className="space-y-4 p-5">
          <Field label="Name" required>
            <Input required value={deptForm.name} onChange={(e) => setDeptForm({ ...deptForm, name: e.target.value })} placeholder="Operations" />
          </Field>
          <Field label="Description">
            <Input value={deptForm.description} onChange={(e) => setDeptForm({ ...deptForm, description: e.target.value })} placeholder="Optional" />
          </Field>
          <FormFooter submitLabel={createDepartment.isPending ? "Creating…" : "Add Department"} onCancel={() => setShowAddDept(false)} disabled={createDepartment.isPending} />
        </form>
      </Drawer>

      {/* Add branch drawer */}
      <Drawer open={showAddBranch} onClose={() => setShowAddBranch(false)} title="Add Branch" description={`Create a branch in ${tenant.name}`}>
        <form onSubmit={handleCreateBranch} className="space-y-4 p-5">
          <Field label="Name" required>
            <Input required value={branchForm.name} onChange={(e) => setBranchForm({ ...branchForm, name: e.target.value })} placeholder="Downtown Store" />
          </Field>
          <Field label="Location">
            <Input value={branchForm.location} onChange={(e) => setBranchForm({ ...branchForm, location: e.target.value })} placeholder="City, Country" />
          </Field>
          <FormFooter submitLabel={createBranch.isPending ? "Creating…" : "Add Branch"} onCancel={() => setShowAddBranch(false)} disabled={createBranch.isPending} />
        </form>
      </Drawer>

      {/* Account recovery drawer */}


    </div>
  );
}

export default function TenantDetailPage() {
  return <Suspense fallback={<PageLoader />}><TenantDetailPageInner /></Suspense>;
}
