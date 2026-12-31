import type React from "react";
import type { LucideIcon } from "lucide-react";
import { tillManagementEnabled } from "./features";
import type { MfgTerm } from "./api/manufacturing";
import { Activity, AlarmClock, ArrowLeftRight, Award, Banknote, BarChart2, ChefHat, BookOpen, Boxes, Building2, CalendarClock, CalendarDays, ChartColumnIncreasing, ClipboardCheck, ClipboardList, Clock, CreditCard, Crown, DollarSign, Factory, FileText, Gauge, Hammer, HandCoins, Handshake, Landmark, Layers, LayoutDashboard, LifeBuoy, ListChecks, ListOrdered, Mail, Megaphone, Package, PackageCheck, PackagePlus, Receipt, ReceiptText, RotateCcw, Scale, ScanLine, Settings, ShieldCheck, ShieldPlus, ShoppingBag, ShoppingCart, Sparkles, Star, Tag, Target, TrendingUp, Truck, UserCheck, UserCog, UserPlus, Users, UtensilsCrossed, Wallet, Warehouse } from "lucide-react";

export type ModuleKey =
  | "debts" | "expenses" | "sales" | "services" | "accounting" | "hr" | "crm" | "procurement" | "cash"
  | "manufacturing" | "customers" | "inventory" | "reports" | "settings" | "repairs" | "tax" | "insurance" | "hospitality";


export interface NavConfigItem {
  /** Where a business without this entry's `feature` goes when it opens the address (default: its first allowed page). */
  instead?: string;
  nameKey: string;
  label?: string;
  href: string;
  icon: React.ElementType;
  exact?: boolean;
  /** Sub-pages that belong to another tab (e.g. Products' settings have their own Settings tab). */
  except?: string[];
  /** Extra paths that also light this item up (an item that fronts several sibling pages, e.g. tabbed Settings). */
  activeFor?: string[];
  /** Heading the item sits under in the second sidebar (long lists are grouped). */
  group?: string;
  /** Permission the user needs to see this item (e.g. "users:read"; "a|b" = either). Owners always pass. */
  requires?: string;
  feature?: string;
  /** Manufacturing: the label is this industry word instead (Manufacturing Settings > Industry), plural when `termPlural`. */
  term?: MfgTerm;
  termPlural?: boolean;
  /** Manufacturing: the group heading is this industry word (plural). */
  groupTerm?: MfgTerm;
}


export const ACCOUNTING_NAV = [
  { href: "/accounting/accounts", label: "Chart of Accounts", icon: BookOpen, group: "Books", requires: "chart_of_accounts:read" },
  { href: "/accounting/ledger", label: "General Ledger", icon: ListOrdered, group: "Books", requires: "journal_entries:read" },
  { href: "/accounting/income", label: "Income", icon: TrendingUp, group: "Money in and out", requires: "journal_entries:read" },
  { href: "/accounting/receivables", label: "Accounts Receivable", icon: Users, group: "Money in and out", requires: "accounts_receivable:read" },
  { href: "/accounting/payables", label: "Accounts Payable", icon: Truck, group: "Money in and out", requires: "accounts_payable:read" },
  { href: "/accounting/cash-bank", label: "Cash & Bank", icon: Landmark, group: "Money in and out", requires: "banking:read" },
  { href: "/accounting/assets", label: "Fixed Assets", icon: Building2, group: "Assets and payroll", requires: "fixed_assets:read" },
  { href: "/accounting/payroll", label: "Payroll", icon: Wallet, group: "Assets and payroll", requires: "payroll:read" },
];

/** Tax Management (Finance): its own module. Each tab needs its own tax_* permission; the server checks the same ones. */
export const TAX_NAV = [
  { href: "/tax", label: "Overview", icon: LayoutDashboard, exact: true, requires: "tax_ledger:read" },
  { href: "/tax/profile", label: "Profile", icon: Building2, requires: "tax_settings:read" },
  { href: "/tax/rules", label: "Rules", icon: ListChecks, requires: "tax_rules:read" },
  { href: "/tax/classification", label: "Products", icon: Tag, requires: "tax_rules:read" },
  { href: "/tax/ledger", label: "Ledger", icon: ListOrdered, requires: "tax_ledger:read" },
  { href: "/tax/payments", label: "Payments", icon: Landmark, requires: "tax_payments:read" },
  { href: "/tax/periods", label: "Periods", icon: CalendarDays, requires: "tax_returns:read" },
  { href: "/tax/returns", label: "Returns", icon: FileText, requires: "tax_returns:read" },
  { href: "/tax/reconciliation", label: "Reconciliation", icon: Scale, requires: "tax_reconciliation:read" },
  { href: "/tax/reports", label: "Reports", icon: BarChart2, requires: "tax_ledger:read" },
  { href: "/tax/settings", label: "Settings", icon: Settings, requires: "tax_settings:read" },
];

export const DEBT_NAV = [
  { href: "/debts/receivables", label: "Receivables (Customers)", icon: Users },
  { href: "/debts/payables", label: "Payables (Suppliers)", icon: Truck },
  { href: "/debts/statements", label: "Statements", icon: FileText },
];

/** Undeposited Funds (Finance): till cash from the sale until it is banked or explained, its own module beside Expenses and Debt
 *  Management. With Till Management switched on (NEXT_PUBLIC_FEATURE_TILL_MANAGEMENT) it becomes Cash Management and adds the
 *  till pages and cash counts. Tabs follow what each person may do (owners see all). */
const CASH_NAV_ALL = [
  { href: "/cash-management", label: "Overview", icon: LayoutDashboard, exact: true },
  { href: "/cash-management/tills", label: "Till Management", icon: ScanLine, till: true },
  { href: "/cash-management/collections", label: "Cash Collections", icon: Banknote },
  { href: "/cash-management/undeposited", label: tillManagementEnabled ? "Undeposited Funds" : "Retained Cash", icon: Wallet },
  { href: "/cash-management/deposits", label: "Deposits", icon: Landmark },
  { href: "/cash-management/approvals", label: "Approvals", icon: ClipboardCheck },
  { href: "/cash-management/reconciliation", label: "Reconciliation", icon: ListChecks, requires: "cash_deposits:approve|banking:approve", till: true },
  { href: "/cash-management/reports", label: "Reports", icon: BarChart2, requires: "cash_deposits:read|cash_deposits:approve|banking:approve" },
  { href: "/cash-management/settings", label: "Settings", icon: Settings, requires: "cash_deposits:update" },
];
export const CASH_NAV = CASH_NAV_ALL.filter((item) => tillManagementEnabled || !item.till).map(({ till: _till, ...item }) => item);
export const CASH_MODULE_NAME = tillManagementEnabled ? "Cash Management" : "Undeposited Funds";

export const MODULE_NAV: Record<ModuleKey, NavConfigItem[]> = {
  expenses: [
    { nameKey: "expenses", href: "/expenses/list", icon: FileText, activeFor: ["/expenses/new"] },
    { nameKey: "categories", href: "/expenses/categories", icon: Tag },
  ],
  sales: [
    { nameKey: "salesHistory", href: "/sales/orders",    icon: FileText },
    { nameKey: "deals", label: "Deals", href: "/sales/deals", icon: ClipboardList },
    { nameKey: "quotations", label: "Quotations", href: "/sales/quotations", icon: ClipboardList },
    { nameKey: "returns",   href: "/sales/returns",   icon: RotateCcw },
    { nameKey: "deliveries", label: "Deliveries", href: "/sales/deliveries", icon: Truck, requires: "deliveries:read", feature: "manufacturer" },
    { nameKey: "containers", label: "Containers", href: "/sales/containers", icon: Package, requires: "orders:read", feature: "manufacturer" },
    { nameKey: "targets",   href: "/sales/targets",   icon: Target },
    { nameKey: "teamPerformance", label: "Team performance", href: "/sales/team-performance", icon: Users, requires: "orders:read" },
  ],
  accounting: ACCOUNTING_NAV.map(item => ({ ...item, nameKey: item.label, label: item.label })),
  debts: DEBT_NAV.map(item => ({ ...item, nameKey: item.label, label: item.label })),
  cash: CASH_NAV.map(item => ({ ...item, nameKey: item.label })),
  tax: TAX_NAV.map(item => ({ ...item, nameKey: item.label })),
  hr: [
    { nameKey: "employees",   href: "/hr",              icon: Users, exact: true },
    { nameKey: "departments", href: "/hr/departments",  icon: Building2 },
    { nameKey: "attendance",  href: "/hr/attendance",   icon: Clock },
    { nameKey: "leave",       href: "/hr/leave",        icon: Award },
    { nameKey: "payroll",     href: "/hr/payroll",      icon: DollarSign },
    { nameKey: "recruiting",  href: "/hr/recruiting",   icon: UserPlus },
  ],
  crm: [
    { nameKey: "contacts", label: "Contacts", href: "/crm/contacts", icon: UserCheck, requires: "contacts:read" },
    { nameKey: "opportunities", label: "Opportunities", href: "/crm/opportunities", icon: Handshake, requires: "opportunities:read" },
    { nameKey: "activities", label: "Activities", href: "/crm/activities", icon: CalendarClock, requires: "activities:read" },
    { nameKey: "campaigns", label: "Campaigns", href: "/crm/campaigns", icon: Megaphone, requires: "campaigns:read" },
    { nameKey: "emails", label: "Emails", href: "/crm/emails", icon: Mail, requires: "campaigns:read" },
  ],
  customers: [
    { nameKey: "allCustomers", href: "/customers",           icon: Users, exact: true },
    { nameKey: "segments",     href: "/customers/segments",  icon: Tag },
    { nameKey: "loyalty",      href: "/customers/loyalty",   icon: Star },
    { nameKey: "analytics",    href: "/customers/analytics", icon: BarChart2 },
  ],
  procurement: [
    { nameKey: "overview", label: "Overview", href: "/procurement", icon: LayoutDashboard, exact: true, requires: "purchase_orders:read" },
    { nameKey: "purchaseHistory", label: "Purchase Orders", href: "/procurement/orders", icon: ShoppingBag, requires: "purchase_orders:read" },
    { nameKey: "goodsReceipts", label: "Goods Receipts", href: "/procurement/receipts", icon: Package, requires: "purchase_orders:read" },
    { nameKey: "supplierBills", label: "Supplier Bills", href: "/procurement/bills", icon: Receipt, requires: "accounts_payable:read" },
    { nameKey: "returns", href: "/procurement/returns", icon: RotateCcw, requires: "purchase_orders:read" },
    { nameKey: "requests", href: "/procurement/requests", icon: ClipboardList },
    { nameKey: "suppliers", href: "/procurement/suppliers", icon: Truck },
  ],
  manufacturing: [
    // Each group is one area (one row under Manufacturing in the main sidebar); its pages are that area's tabs.
    { nameKey: "dashboard", label: "Overview", href: "/manufacturing/dashboard", icon: BarChart2, group: "Overview" },
    { nameKey: "workOrders", label: "Orders", href: "/manufacturing/work-orders", icon: Hammer, group: "Production" },
    { nameKey: "planning", label: "Planning", href: "/manufacturing/planning", icon: ClipboardCheck, group: "Production" },
    { nameKey: "execution", label: "Execution", href: "/manufacturing/execution", icon: Hammer, group: "Production" },
    { nameKey: "schedule", label: "Scheduling", href: "/manufacturing/schedule", icon: CalendarDays, group: "Production", feature: "mfg_scheduling" },
    { nameKey: "bom", label: "Recipes", term: "bom", termPlural: true, href: "/manufacturing/bom", icon: ClipboardList, group: "Recipes", groupTerm: "bom" },
    { nameKey: "skuProfiles", label: "Product details", term: "sku_profile", href: "/manufacturing/sku-profiles", icon: Boxes, group: "Recipes", groupTerm: "bom" },
    { nameKey: "materials", label: "Requirements", href: "/manufacturing/materials", icon: Package, group: "Materials" },
    { nameKey: "mrp", label: "Material planning", href: "/manufacturing/mrp", icon: ListChecks, group: "Materials", requires: "mrp:read", feature: "mfg_mrp" },
    { nameKey: "reservations", label: "Reserved", href: "/manufacturing/reservations", icon: Layers, group: "Materials", requires: "work_orders:read" },
    { nameKey: "wip", label: "Work in progress", href: "/manufacturing/wip", icon: Boxes, group: "Materials" },
    { nameKey: "sources", label: "Sources", href: "/manufacturing/sources", icon: Factory, group: "Resources" },
    { nameKey: "meters", label: "Meters", href: "/manufacturing/meters", icon: Gauge, group: "Resources" },
    { nameKey: "readings", label: "Readings", href: "/manufacturing/readings", icon: ClipboardCheck, group: "Resources" },
    { nameKey: "intake", label: "Intake", href: "/manufacturing/intake", icon: PackagePlus, group: "Resources" },
    { nameKey: "usage", label: "Usage", href: "/manufacturing/usage", icon: ChartColumnIncreasing, group: "Resources" },
    { nameKey: "quality", label: "Quality Control", href: "/manufacturing/quality", icon: ShieldCheck, group: "Quality" },
    { nameKey: "rework", label: "Rework", href: "/manufacturing/rework", icon: RotateCcw, group: "Quality", feature: "mfg_rework_orders" },
    { nameKey: "analytics", label: "Reports", href: "/manufacturing/analytics", icon: BarChart2, group: "Reports" },
    { nameKey: "costRates", label: "Production Costing", href: "/manufacturing/cost-rates", icon: Banknote, group: "Costing", requires: "costing:read", feature: "mfg_conversion_costing" },
    { nameKey: "mfgSettings", label: "Settings", href: "/manufacturing/settings", icon: Settings, group: "Settings" },
  ],
  inventory: [
    { nameKey: "overview",  href: "/inventory",           icon: LayoutDashboard, exact: true },
    { nameKey: "stock",     href: "/inventory/stock",      icon: Layers,
      activeFor: ["/inventory/serials", "/inventory/warranty"] },
    { nameKey: "products",  label: "Products / Items", href: "/inventory/products",   icon: Package, except: ["/inventory/products/settings"] },
    // Pharmacies only: medicine is kept by batch and watched by expiry date (feature "batch_expiry", see backend inventory/service/lots.py).
    { nameKey: "batchManagement", label: "Batch management", href: "/inventory/batches", icon: PackageCheck, feature: "batch_expiry", requires: "stock:read", instead: "/inventory/stock?tab=batches" },
    { nameKey: "expiryManagement", label: "Expiry management", href: "/inventory/expiry", icon: AlarmClock, feature: "batch_expiry", requires: "stock:read" },
    // Right beside Products: a product's price per branch (only where branch prices are switched on, feature "branch_pricing").
    // Every selling price (product and package, retail and wholesale) in each branch, with CSV import and export.
    { nameKey: "priceLists", label: "Price lists", href: "/inventory/price-lists", icon: Tag },
    { nameKey: "branchPrices", label: "Branch prices", href: "/inventory/branch-prices", icon: Tag, feature: "branch_pricing", requires: "branch_prices:manage" },
    // How each product is bought and sold: its base unit and packages (1 Carton = 6 pieces), with their prices.
    { nameKey: "packaging", label: "Packaging & Units", href: "/inventory/packaging", icon: Boxes, activeFor: ["/inventory/units"] },
    { nameKey: "stockMovements", label: "Stock Movements", href: "/inventory/movements", icon: ArrowLeftRight },
    { nameKey: "stockAdjustments", label: "Stock Adjustments", href: "/inventory/adjustments", icon: Scale },
    { nameKey: "transfers", label: "Stock Transfers", href: "/inventory/transfers",  icon: Truck },
    { nameKey: "stockCounts", label: "Stock Counts", href: "/inventory/counts", icon: ClipboardCheck },
    { nameKey: "warehouses", label: "Warehouses", href: "/inventory/warehouses", icon: Warehouse, activeFor: ["/inventory/stock-by-warehouse"] },
    { nameKey: "inventoryReports", label: "Inventory Reports", href: "/inventory/reports", icon: BarChart2 },
    // Categories, brands and attributes: how the catalogue is set up.
    { nameKey: "productSettings", label: "Settings", href: "/inventory/products/settings", icon: Settings,
      activeFor: ["/inventory/categories", "/inventory/brands", "/inventory/variants"] },
  ],
  reports: [
    { nameKey: "overview",   label: "Overview",               href: "/reports",            icon: LayoutDashboard, exact: true, activeFor: ["/reports/branches"], requires: "reports:read" },
    { nameKey: "daily",      label: "Daily report",           href: "/reports/daily",      icon: CalendarDays, requires: "reports:read" },
    { nameKey: "salespeople", label: "Team performance",      href: "/reports/salespeople", icon: Award, requires: "reports:read" },
    { nameKey: "sales",      label: "Sales",                  href: "/reports/sales",      icon: TrendingUp, requires: "reports:read",
      activeFor: ["/reports/sales-report"] },
    { nameKey: "accounting", label: "Finance",                href: "/reports/finance",    icon: DollarSign, requires: "reports:read", feature: "accounting",
      activeFor: ["/reports/accounting", "/reports/accounting-overview", "/reports/expenses-overview", "/reports/debts-overview"] },
    // The Undeposited Funds reports, also kept in Finance → Undeposited Funds → Reports.
    { nameKey: "undeposited", label: "Undeposited funds",     href: "/reports/undeposited", icon: Wallet, feature: "accounting",
      requires: "cash_deposits:read|cash_deposits:approve|banking:approve" },
    { nameKey: "stock",      label: "Stock",                  href: "/reports/stock",      icon: Package, requires: "reports:read", feature: "inventory",
      activeFor: ["/reports/operations", "/reports/inventory", "/reports/inventory-overview", "/reports/inventory-report", "/reports/manufacturing-overview", "/reports/services-overview"] },
    { nameKey: "purchases",  label: "Purchases",              href: "/reports/purchases",  icon: Truck, requires: "reports:read", feature: "procurement",
      activeFor: ["/reports/procurement-overview"] },
    { nameKey: "customers",  label: "Customers",              href: "/reports/customers",  icon: Users, requires: "reports:read" },
  ],
  // Settings has no second sidebar: its pages are in the main sidebar's Administration group and Business Settings has its own tabs.
  settings: [],
  repairs: [
    { nameKey: "allJobs", href: "/repairs", icon: Hammer, exact: true },
  ],
  hospitality: [
    { nameKey: "floor", label: "Floor & orders", href: "/hospitality", icon: LayoutDashboard, exact: true, activeFor: ["/hospitality/orders"] },
    { nameKey: "kitchen", label: "Kitchen & bar", href: "/hospitality/kitchen", icon: ChefHat },
    { nameKey: "reservations", label: "Reservations", href: "/hospitality/reservations", icon: CalendarDays },
    { nameKey: "recipes", label: "Recipes & waste", href: "/hospitality/recipes", icon: BookOpen },
    { nameKey: "reports", label: "Dashboard & reports", href: "/hospitality/reports", icon: BarChart2, requires: "hospitality:approve" },
    { nameKey: "setup", label: "Setup", href: "/hospitality/setup", icon: Settings },
  ],
  insurance: [
    { nameKey: "claims", label: "Claims", href: "/insurance", icon: FileText, exact: true },
    { nameKey: "overview", label: "Overview", href: "/insurance/overview", icon: LayoutDashboard },
    { nameKey: "insurers", label: "Insurers", href: "/insurance/insurers", icon: ShieldCheck },
    { nameKey: "plans", label: "Plans", href: "/insurance/plans", icon: Layers },
    { nameKey: "rules", label: "Coverage rules", href: "/insurance/rules", icon: ListChecks },
    { nameKey: "cards", label: "Patients' cards", href: "/insurance/cards", icon: CreditCard },
  ],
  services: [
    { nameKey: "appointments",     href: "/services/appointments", feature: "appointments",     icon: CalendarDays },
    { nameKey: "walkIns",          href: "/services/walk-ins", feature: "queue",         icon: ListChecks },
    { nameKey: "calendar",         href: "/services/calendar", feature: "appointments",         icon: CalendarClock },
    { nameKey: "catalog",          href: "/services/catalog",          icon: Sparkles },
    { nameKey: "staffCommissions", href: "/services/staff-commissions", icon: UserCheck },
  ],
};

/** Modules run as separate systems: the second sidebar shows only the pages of the area (group) you are in. */
// Manufacturing uses separate workflow areas in its secondary navigation.
export const AREA_MODULES: ReadonlySet<ModuleKey> = new Set<ModuleKey>(["manufacturing"]);

export function isModuleLinkActive(path: string, item: NavConfigItem) {
  if (item.except?.some((prefix) => path === prefix || path.startsWith(prefix + "/"))) return false;
  return (item.exact ? path === item.href : path === item.href || path.startsWith(item.href + "/")) || !!item.activeFor?.some(prefix => path === prefix || path.startsWith(prefix + "/"));
}

export type PrimaryNavItem = {
  name: string; href: string; icon: LucideIcon; feature?: string; module?: ModuleKey; access?: string;
  /** A derived entitlement that must also be on (e.g. "mfg_scheduling": a manufacturing workflow the business switched on). */
  flag?: string;
  /** Permission needed to see the item (e.g. "users:read"); owners always pass. */
  permission?: string;
  /** Match only this exact path (plus `activeFor`) instead of everything beneath it. */
  exact?: boolean; activeFor?: string[];
  /** Only the business owner sees it (the Overview shows business-wide performance, not one person's work). */
  ownerOnly?: boolean;
  /** Kept so the route and its tests stay valid, but not shown in any menu for now. */
  hidden?: boolean;
  /** Stable key for the product tour (`data-tour="nav-<tour>"`). Defaults to the lower-cased name. */
  tour?: string;
  /** Manufacturing: the name is this industry word (plural), e.g. "Recipes" or "Parts lists". */
  term?: MfgTerm;
};
export type PrimaryNavGroup = { id?: string; label?: string; items: PrimaryNavItem[] };

/** The single source of truth for the main sidebar and the mobile menu: grouped by what people are doing, not by module. */
export const PRIMARY_NAV_GROUPS: PrimaryNavGroup[] = [
  { id: "workspace", label: "Workspace", items: [{ name: "Overview", href: "/dashboard", icon: LayoutDashboard, tour: "dashboard", ownerOnly: true }] },
  { id: "operations", label: "Operations", items: [
    { name: "Point of Sale", href: "/pos", icon: ScanLine, feature: "pos", access: "pos" },
    { name: "Restaurant & Bar", href: "/hospitality", icon: UtensilsCrossed, feature: "hospitality", module: "hospitality" },
    { name: "Sales", href: "/sales", icon: ShoppingCart, feature: "sales", module: "sales" },
    { name: "Discounts & Promotions", href: "/sales/discounts", icon: Tag, feature: "discounts", access: "discounts", permission: "discounts:read" },
    { name: "Inventory", href: "/inventory", icon: Warehouse, feature: "inventory", module: "inventory" },
    { name: "Purchases", href: "/procurement", icon: ShoppingBag, feature: "procurement", module: "procurement" },
    { name: "Services", href: "/services", icon: CalendarClock, feature: "services", module: "services" },
  ] },
  // Manufacturing as its own system, in groups by what people do there. Each row is a real page; rows of workflows a business hasn't
  // switched on (Manufacturing › Settings) stay hidden, and the server enforces the same switches and permissions.
  { id: "manufacturing", label: "Manufacturing", items: [
    // One row per area under the Manufacturing heading; the tab bar on each page lists that area's pages.
    { name: "Overview", href: "/manufacturing/dashboard", icon: LayoutDashboard, feature: "manufacturing", module: "manufacturing", tour: "manufacturing-dashboard" },
    { name: "Production", href: "/manufacturing/work-orders", icon: Factory, feature: "manufacturing", module: "manufacturing", tour: "manufacturing",
      activeFor: ["/manufacturing/planning", "/manufacturing/execution", "/manufacturing/schedule"] },
    { name: "Recipes", term: "bom", tour: "recipes", href: "/manufacturing/bom", icon: ClipboardList, feature: "manufacturing", module: "manufacturing", activeFor: ["/manufacturing/sku-profiles"] },
    { name: "Materials", href: "/manufacturing/materials", icon: Package, feature: "manufacturing", module: "manufacturing",
      activeFor: ["/manufacturing/mrp", "/manufacturing/reservations", "/manufacturing/wip"] },
    { name: "Resources", href: "/manufacturing/sources", icon: Gauge, feature: "manufacturing", module: "manufacturing",
      activeFor: ["/manufacturing/meters", "/manufacturing/readings", "/manufacturing/intake", "/manufacturing/usage"] },
    { name: "Quality", href: "/manufacturing/quality", icon: ShieldCheck, feature: "manufacturing", module: "manufacturing", activeFor: ["/manufacturing/rework"] },
    { name: "Production Costing", href: "/manufacturing/cost-rates", icon: Banknote, feature: "manufacturing", flag: "mfg_conversion_costing", module: "manufacturing",
      permission: "costing:read" },
    { name: "Reports", href: "/manufacturing/analytics", icon: BarChart2, feature: "manufacturing", module: "manufacturing" },
    { name: "Manufacturing Settings", href: "/manufacturing/settings", icon: Settings, feature: "manufacturing", module: "manufacturing" },
  ] },
  { id: "relationships", label: "Relationships", items: [
    { name: "Customers", href: "/customers", icon: Users, feature: "sales", module: "customers" },
    { name: "Insurance", href: "/insurance", icon: ShieldPlus, feature: "insurance", module: "insurance" },
    { name: "CRM", href: "/crm", icon: Megaphone, feature: "crm", module: "crm" },
  ] },
  { id: "finance", label: "Finance", items: [
    { name: "Expenses", href: "/expenses", icon: Receipt, feature: "accounting", module: "expenses" },
    { name: "Debt Management", href: "/debts", icon: ArrowLeftRight, feature: "accounting", module: "debts" },
    { name: CASH_MODULE_NAME, href: "/cash-management", icon: Banknote, feature: "accounting", module: "cash" },
    { name: "Tax Management", href: "/tax", icon: ReceiptText, feature: "tax", module: "tax" },
    { name: "Accounting", href: "/accounting", icon: HandCoins, feature: "accounting", module: "accounting" },
  ] },
  { id: "people", label: "People", items: [
    { name: "HR", href: "/hr", icon: UserCog, feature: "hr", module: "hr" },
  ] },
  { id: "insights", label: "Insights & Analytics", items: [
    { name: "Business Reports", href: "/reports", icon: ChartColumnIncreasing, feature: "reports", module: "reports", permission: "reports:read", tour: "reports" },
    { name: "Accounting Reports", href: "/accounting/reports", icon: Landmark, feature: "accounting", access: "accounting", permission: "journal_entries:read", tour: "financial-reports" },
  ] },
  { id: "administration", label: "Administration", items: [
    { name: "Team & Access", href: "/settings/users", icon: UserPlus, permission: "users:read", tour: "team" },
    { name: "Approval Management", href: "/approvals", icon: ClipboardCheck, permission: "approvals:read", tour: "approvals" },
    { name: "Branch Management", href: "/branches", icon: Building2, permission: "branches:read", tour: "branches" },
    { name: "Subscription & Billing", href: "/settings/billing", icon: CreditCard, permission: "billing:read", tour: "billing", hidden: true },
    { name: "Business Settings", href: "/settings", icon: Settings, permission: "tenants:update", exact: true, tour: "settings",
      activeFor: ["/settings/financial", "/settings/sales-pricing", "/settings/online-shop", "/settings/security", "/settings/notifications", "/settings/appearance", "/settings/printers"] },
    { name: "Help & Support", href: "/support", icon: LifeBuoy },
  ] },
];

/** Whether `path` belongs to a primary item. Exact items (the dashboard, Business Settings) don't swallow their siblings. */
export function isPrimaryActive(path: string, item: Pick<PrimaryNavItem, "href" | "exact" | "activeFor">): boolean {
  if (path === item.href) return true;
  if (item.activeFor?.some(prefix => path === prefix || path.startsWith(prefix + "/"))) return true;
  // A standalone feature nested beneath another route owns its active row.
  if (PRIMARY_NAV_GROUPS.some(group => group.items.some(other =>
    other.href.startsWith(item.href + "/") && (path === other.href || path.startsWith(other.href + "/"))
  ))) return false;
  return item.href !== "/dashboard" && !item.exact && path.startsWith(item.href + "/");
}

/** Title, icon and one-line purpose shown at the top of a module's second sidebar. */
export const MODULE_TITLES: Record<ModuleKey, { title: string; icon: LucideIcon; blurb: string }> = {
  sales: { title: "Sales", icon: ShoppingCart, blurb: "Orders, returns and targets" },
  inventory: { title: "Inventory", icon: Warehouse, blurb: "Overview, products, stock and transfers" },
  procurement: { title: "Purchases", icon: ShoppingBag, blurb: "Suppliers and purchase orders" },
  manufacturing: { title: "Manufacturing", icon: Factory, blurb: "Production, recipes, materials, quality, costs and reports" },
  services: { title: "Services", icon: CalendarClock, blurb: "Bookings and staff" },
  customers: { title: "Customers", icon: Users, blurb: "Directory and loyalty" },
  expenses: { title: "Expenses", icon: Receipt, blurb: "Spending and categories" },
  debts: { title: "Debt Management", icon: ArrowLeftRight, blurb: "Who owes whom" },
  cash: { title: CASH_MODULE_NAME, icon: Banknote, blurb: tillManagementEnabled ? "Tills, cash collections, deposits and reconciliation" : "Till cash until it is banked or explained" },
  tax: { title: "Tax Management", icon: ReceiptText, blurb: "Rules, ledger, obligations, returns and payments" },
  accounting: { title: "Accounting", icon: HandCoins, blurb: "Books, banking and tax" },
  hr: { title: "HR", icon: UserCog, blurb: "Team, attendance and payroll" },
  crm: { title: "CRM", icon: Megaphone, blurb: "Contacts and campaigns" },
  reports: { title: "Business Reports", icon: ChartColumnIncreasing, blurb: "Sales, operations and performance" },
  settings: { title: "Settings", icon: Settings, blurb: "Business, team and billing" },
  repairs: { title: "Repairs", icon: Hammer, blurb: "Jobs in progress" },
  hospitality: { title: "Restaurant & Bar", icon: UtensilsCrossed, blurb: "Tables, orders, kitchen and bar" },
  insurance: { title: "Insurance", icon: ShieldPlus, blurb: "Claims, insurers, plans and patients' cards" },
};
export const ADMIN_NAV_ITEMS: PrimaryNavItem[] = [
  {name: "Overview", href: "/admin", icon: LayoutDashboard},
  {name: "Tenants", href: "/admin/tenants", icon: Building2},
  {name: "Users", href: "/admin/users", icon: Users},
  {name: "Plans", href: "/admin/plans", icon: Crown},
  {name: "Usage", href: "/admin/usage", icon: Activity},
  {name: "Settings", href: "/admin/settings", icon: Settings},
];

export function visiblePrimaryNavigation(
  features: Record<string, boolean> | undefined,
  canAccess: (module: string) => boolean,
  can: (permission: string) => boolean = () => true,
  isOwner = true,
): PrimaryNavGroup[] {
  const visible = (item: PrimaryNavItem) =>
    !item.hidden
    && (!item.ownerOnly || isOwner)
    && (!item.feature || features?.[item.feature] === true)
    && (!item.flag || features?.[item.flag] === true)
    && (!item.module || item.access === "" || canAccess(item.access || item.module))
    && (!item.access || canAccess(item.access))
    && (!item.permission || can(item.permission));
  return PRIMARY_NAV_GROUPS.map(group => ({ ...group, items: group.items.filter(visible).map(item => item.module === "services" && features?.appointments !== true ? { ...item, href: visibleModuleLinks("services", can, features)[0]?.href ?? "/services/catalog", activeFor: ["/services"] } : item) })).filter(group => group.items.length);
}

/** Where someone lands when their usual home page isn't theirs: the first page their role gives them. */
export function firstAllowedHref(
  features: Record<string, boolean> | undefined,
  canAccess: (module: string) => boolean,
  can: (permission: string) => boolean,
  isOwner: boolean,
): string {
  // The landing page is never the full-screen till unless the till is all this person may open (a cashier).
  const items = visiblePrimaryNavigation(features, canAccess, can, isOwner).flatMap(g => g.items);
  const workspace = items.find(item => item.href !== "/pos" && !item.href.startsWith("/support"));
  return (workspace ?? items.find(item => item.href === "/pos") ?? items[0])?.href ?? "/support";
}

/** Second-sidebar links the user may see (those with `requires` need that permission). */
export function visibleModuleLinks(module: ModuleKey, can: (permission: string) => boolean = () => true, features?: Record<string, boolean>): NavConfigItem[] {
  return MODULE_NAV[module].filter(link => (!link.requires || link.requires.split("|").some(can)) && (!link.feature || features?.[link.feature] === true)
    && (!link.feature?.startsWith("mfg_") || features?.manufacturing === true));
}
