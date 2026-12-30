import type { DiscountRuleFilters } from "./discounts";
import { branchStockApi, type BranchSort, type BranchStockSettingsInput } from "./branchStock";
import { taxApi } from "./tax";
import { pricesApi, type PriceChangeInput } from "./prices";
import { productHistoryApi, type ProductHistoryFilters } from "./productHistory";
import { accessApi, type AccessFilters } from "./access";
import { branchWorkspaceApi, type BranchFilters } from "./branchWorkspace";
import { companyRolesApi } from "./companyRoles";
import { dailyReportsApi, type DailyFilters } from "./dailyReports";
import { expenseWorkspaceApi, type ExpenseFilters, type ExpenseInput, type ExpenseCategory } from "./expenseWorkspace";
// TanStack Query hooks for the API integration layer.
//
// Every data-fetching page/component should use these hooks instead of
// hand-rolled `useEffect` + `setState` calls. Caching, dedup, background
// refetch and invalidation are handled here, keyed per resource so mutations
// only invalidate what they actually touch.
//
// Queries return the unwrapped `data` payload (via `select`), so e.g.
// `useProducts().data?.items` is the list directly.

import { deliveriesApi } from "./deliveries";
import {
  useQuery,
  useMutation,
  useQueryClient,
  keepPreviousData,
  type QueryClient,
  type UseMutationOptions,
} from "@tanstack/react-query";
import {
  inventoryApi, salesApi, crmApi, accountingApi, hrApi, departmentsApi, adminApi, procurementApi,
  repairsApi, batchesApi, serialsApi, transfersApi, branchesApi, warrantyApi, manufacturingApi,
  tenantsApi, currencyApi, aiApi,
  usersApi,
  serviceCategoriesApi, servicesApi, employeeServicesApi, appointmentsApi, queueApi,
  type ApiSerial, type ApiStockTransfer, type ApiWarrantyClaim, type ApiProductionOrder, type BomFilters, type ProductionCompletion, type WorkOrderAction, type OutputRun, type MfgReport, type MfgFilters,
  type ApiProduct, type ApiVariant, type ApiVariantListItem, type BranchSettingInput, type VariantBranchInput, type BulkPriceInput, type BranchPriceShow, type ProductMoreFilters,
  type ApiCategory, type ApiBrand, type ApiUnit, type ApiSupplier,
  type InventoryValuationReport,
  type ApiCustomer, type ApiDeal, type ApiOrder, type ApiOrderPayment, type ApiReturn, type ApiTarget,
  type ReceivablesSummary,
  type TrialBalance, type IncomeStatement, type BalanceSheet,
  type CashFlowStatement, type GeneralLedger,
  type AccountingAccount, type AccountingExpense, type AccountingTransaction,
  type ApiDepartment, type ApiDepartmentTemplate, type ApiDepartmentTemplates, type ApiDepartmentImportResult,
  type ApiEmployee, type ApiAttendance,
  type ApiLeave, type ApiPayroll, type ApiApplicant,
  type AdminTenant, type AdminTenantUsage, type AdminTenantStats, type AdminPlatformStats, type AdminTenantAnalytics, type AdminFeatureUsage, type AdminUsageBreakdown, type AdminUser,
  type AdminUserRow, type AdminDepartment, type AdminRole, type AdminBranch, type AdminUserFilters,
  type AnalyticsOverview, type AnalyticsMetric, type AnalyticsGrowth, type PlatformStatus, type RecentTenant,
  type InsightDimension, type InsightBlock, type AnalyticsGroupBy, type AnalyticsFilters, type AnalyticsQuery, type FilterOptions,
  type PurchaseOrder, type PurchaseItem, type PurchaseItemInput, type PurchaseCreateInput,
  type Requisition, type RequisitionCreateInput, type PurchaseReturn, type PurchaseReturnCreateInput,
  type RepairJob, type InventoryBatch,
  type ApiUser, type ApiAuditLog, type UserCreatePayload, type UserUpdatePayload, type UserListFilters,
  type CrmActivityFilters, type QuotationInput,
  warehousesApi, type WarehouseInput, type MovementFilters,
  dataManagementRequestsApi,
  pharmacyApi,
  type InsuranceProviderInput, type InsurancePlanInput, type InsuranceRuleInput, type InsuranceCoverageInput, type InsurancePreviewInput, type InsuranceClaimFilters, type InsuranceClaimDecision, type InsuranceClaimPayment,
} from "@/lib/api";
import { withRequestSignal } from "./client";

// ── helpers ──────────────────────────────────────────────────────────────────

type QueryOpts = { placeholderData?: undefined; enabled?: boolean; refetchInterval?: number; refetchOnWindowFocus?: boolean; staleTime?: number; retry?: boolean | number };

function useQ<TResponse, TSelected, TKey extends unknown[]>(
  key: TKey,
  queryFn: () => Promise<TResponse>,
  select: (res: TResponse) => TSelected,
  opts?: QueryOpts,
) {
  return useQuery({
    queryKey: key,
    // React Query's signal reaches request() so a query nobody needs any more (an earlier search term, a closed
    // screen) is cancelled instead of finishing in the background.
    queryFn: ({ signal }) => withRequestSignal(signal, queryFn),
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
        const keys = invalidateKeys.some(key => key[0] === "accounting") ? [...invalidateKeys, ["accounting", "workspace"]] : invalidateKeys;
        await Promise.all(keys.map((key) => qc.invalidateQueries({ queryKey: key })));
        options?.onSuccess?.(data, variables, context, mutationContext);
      },
    });
  };
}

// ── Inventory ────────────────────────────────────────────────────────────────

const PRODUCTS = ["inventory", "products"] as const;
const VARIANTS = ["inventory", "variants"] as const;
const VALUATION = ["inventory", "reports", "valuation"] as const;
const CATEGORIES = ["inventory", "categories"] as const;
const BRANDS = ["inventory", "brands"] as const;
const UNITS = ["inventory", "units"] as const;
const SUPPLIERS = ["inventory", "suppliers"] as const;

export const useProducts = (page = 1, pageSize = 100, search?: string, isActive?: boolean, opts?: QueryOpts, period?: PeriodRange, categoryId?: string, vat?: string, forSale?: boolean, perBranch?: boolean, more?: ProductMoreFilters) =>
  useQ([...PRODUCTS, page, pageSize, search ?? "", isActive ?? "any", periodKey(period), categoryId, vat ?? "", forSale ? "for-sale" : "", perBranch ? "per-branch" : "", more ? JSON.stringify(more) : ""], () => inventoryApi.listProducts(page, pageSize, search, isActive, period, categoryId, vat, forSale, perBranch, more), (r) => r.data, opts);
export const useProductVatSummary = () => useQ([...PRODUCTS, "vat-summary"], () => inventoryApi.vatSummary(), (r) => r.data);
export const useClassifyProductVat = mutation(inventoryApi.classifyVat, [[...PRODUCTS]]);

/** Count + list of products at/below their own minimum stock, computed on the server over ALL products. */
export const useLowStockReport = (opts?: QueryOpts) => useQ([...PRODUCTS, "low-stock-report"], () => inventoryApi.lowStockReport(), (r) => r.data, opts);

export const useAllVariants = (page = 1, pageSize = 200, opts?: QueryOpts) =>
  useQ([...VARIANTS, page, pageSize], () => inventoryApi.listAllVariants(page, pageSize), (r) => r.data, opts);

export const useProduct = (id: string | undefined, opts?: QueryOpts) => useQ([...PRODUCTS, "detail", id], () => inventoryApi.getProduct(id!), r => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true), placeholderData: undefined });

export const useProductVariants = (productId: string | undefined, opts?: QueryOpts) =>
  useQ([...PRODUCTS, productId, "variants"], () => inventoryApi.listVariants(productId!), (r) => r.data, { ...opts, enabled: !!productId && (opts?.enabled ?? true) });

export const useCategories = (opts?: QueryOpts) =>
  useQ([...CATEGORIES], () => inventoryApi.listCategories(), (r) => r.data, opts);

export const useCategoryTemplates = (opts?: QueryOpts) =>
  useQ([...CATEGORIES, "templates"], () => inventoryApi.categoryTemplates(), (r) => r.data, opts);

export const useBrands = (opts?: QueryOpts) =>
  useQ([...BRANDS], () => inventoryApi.listBrands(), (r) => r.data, opts);

export const useUnits = (opts?: QueryOpts) =>
  useQ([...UNITS], () => inventoryApi.listUnits(), (r) => r.data, opts);

export const useUnitSuggestions = (opts?: QueryOpts) =>
  useQ([...UNITS, "suggestions"], () => inventoryApi.unitSuggestions(), (r) => r.data, opts);

export const useSuppliers = (page = 1, pageSize = 200, search?: string, opts?: QueryOpts) =>
  useQ([...SUPPLIERS, page, pageSize, search ?? ""], () => inventoryApi.listSuppliers(page, pageSize, search), (r) => r.data, opts);

/** Keyed by period; reset on a branch switch like every stock figure (the branch is the X-Branch-Id the server checks). */
export const useInventoryOverview = (from: string, to: string) =>
  useQ([...VALUATION, "overview", from, to], () => inventoryApi.overview(from, to), (r) => r.data);
export const useValuationReport = (page = 1, status = "all", opts?: QueryOpts, search?: string, pageSize = 50) =>
  useQ([...VALUATION, page, status, search ?? "", pageSize], () => inventoryApi.valuationReport(page, status, search, pageSize), (r) => r.data, opts);

// Stock by branch (see lib/api/branchStock.ts). Keyed under "inventory" so stock changes and branch switches reset them.
export const useBranchStockSummary = (page = 1, sort: BranchSort = "name", descending = false, opts?: QueryOpts, pageSize = 50) =>
  useQ(["inventory", "branch-summary", page, sort, descending, pageSize], () => branchStockApi.summary(page, sort, descending, pageSize), (r) => r.data, opts);
export const useProductsPerBranch = (page = 1, pageSize = 25, search?: string, opts?: QueryOpts) =>
  useQ([...PRODUCTS, "per-branch", page, pageSize, search ?? ""], () => branchStockApi.products(page, pageSize, search), (r) => r.data, opts);
export const useNeedsStock = (limit = 50, opts?: QueryOpts) =>
  useQ(["inventory", "needs-stock", limit], () => branchStockApi.needsStock(limit), (r) => r.data, opts);
export const useProductStockByBranch = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...PRODUCTS, "stock-by-branch", id], () => branchStockApi.product(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });
export const useSetProductBranchStock = mutation(({ id, branchId, data }: { id: string; branchId: string; data: BranchStockSettingsInput }) =>
  branchStockApi.setProductBranch(id, branchId, data), [[...PRODUCTS], [...VALUATION], ["inventory", "branch-summary"]]);

export const useCreateProduct = mutation((d: object) => inventoryApi.createProduct(d), [[...PRODUCTS], [...VALUATION], ["accounting", "reports"], ["accounting", "transactions"]]);
export const useBulkCreateProducts = mutation((items: object[]) => inventoryApi.bulkCreateProducts(items), [[...PRODUCTS], [...VALUATION], ["accounting", "reports"]]);
export const useUpdateProduct = mutation(({ id, data }: { id: string; data: object }) => inventoryApi.updateProduct(id, data), [[...PRODUCTS], [...VALUATION], ["accounting", "reports"], ["accounting", "transactions"]]);
export const useDeleteProduct = mutation((id: string) => inventoryApi.deleteProduct(id), [[...PRODUCTS], [...VALUATION], ["accounting", "reports"]]);
export const useRestockProduct = mutation(({ id, data }: { id: string; data: { qty: number; mode: string; reason?: string; notes?: string; warehouse_id?: string } }) => inventoryApi.restockProduct(id, data),
  [[...PRODUCTS], [...VALUATION], ["accounting", "reports"], ["accounting", "transactions"], ["inventory", "warehouses"], ["inventory", "stock-by-warehouse"], ["inventory", "branches"]]);
// Branch prices (only businesses Pesaa switched it on for; everyone else gets 403 and never sees the screens).
const BRANCH_PRICES = ["inventory", "branch-prices"] as const;
export const useProductBranches = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...PRODUCTS, id, "branches"], () => inventoryApi.productBranches(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });
export const useUpdateProductBranches = mutation(({ id, branches }: { id: string; branches: BranchSettingInput[] }) => inventoryApi.updateProductBranches(id, branches), [[...PRODUCTS], [...BRANCH_PRICES]]);
export const useVariantBranches = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...PRODUCTS, id, "variant-branches"], () => inventoryApi.variantBranches(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });
export const useUpdateVariantBranches = mutation(({ id, changes }: { id: string; changes: VariantBranchInput[] }) => inventoryApi.updateVariantBranches(id, changes), [[...PRODUCTS], [...BRANCH_PRICES]]);
export const useBranchPrices = (page: number, pageSize: number, search: string | undefined, show: BranchPriceShow, categoryId?: string, opts?: QueryOpts) =>
  useQ([...BRANCH_PRICES, page, pageSize, search ?? "", show, categoryId ?? ""], () => inventoryApi.branchPrices(page, pageSize, search, show, categoryId), (r) => r.data, opts);
// Inventory > Price lists (inventory_prices): effective prices per branch, bulk save, CSV import.
const PRICE_LISTS = ["inventory", "price-lists"] as const;
export const usePriceList = (page: number, pageSize: number, branchId: string | null, search?: string, opts?: QueryOpts) =>
  useQ([...PRICE_LISTS, page, pageSize, branchId ?? "default", search ?? ""], () => pricesApi.list(page, pageSize, branchId, search), (r) => r.data, opts);
export const useProductPrices = (productId: string | undefined, opts?: QueryOpts) =>
  useQ([...PRICE_LISTS, "product", productId], () => pricesApi.product(productId!), (r) => r.data, { ...opts, enabled: !!productId && (opts?.enabled ?? true) });
export const useOpeningStock = mutation(({ id, entries }: { id: string; entries: { branch_id: string; packaging_id: string | null; quantity: number }[] }) =>
  pricesApi.openingStock(id, entries), [[...PRODUCTS], [...PRICE_LISTS]]);
export const useSavePrices = mutation((changes: PriceChangeInput[]) => pricesApi.save(changes), [[...PRICE_LISTS], [...PRODUCTS], [...BRANCH_PRICES]]);
export const useImportPrices = mutation(({ file, apply }: { file: File; apply: boolean }) => pricesApi.importCsv(file, apply), [[...PRICE_LISTS], [...PRODUCTS], [...BRANCH_PRICES]]);
export const useBranchPricingStatus = (opts?: QueryOpts) => useQ([...BRANCH_PRICES, "status"], () => inventoryApi.branchPricingStatus(), (r) => r.data, opts);
// Switching it changes the menu (entitlements), the till's prices and every branch-price screen.
export const useSwitchBranchPricing = mutation((enabled: boolean) => inventoryApi.switchBranchPricing(enabled), [[...BRANCH_PRICES], [...PRODUCTS], ["tenants", "me"]]);
export const useSetBranchVisibility = mutation(inventoryApi.setBranchVisibility, [[...PRODUCTS], [...BRANCH_PRICES]]);
export const useUpdateBranchPrices = mutation((changes: (BranchSettingInput & { product_id: string })[]) => inventoryApi.updateBranchPrices(changes), [[...PRODUCTS], [...BRANCH_PRICES]]);
// A preview changes nothing, so only a save refreshes the price screens.
export const useBulkBranchPrices = mutation((body: BulkPriceInput) => inventoryApi.bulkBranchPrices(body), [[...PRODUCTS], [...BRANCH_PRICES]]);
export const useBranchPriceHistory = (page: number, productId?: string, opts?: QueryOpts) =>
  useQ([...BRANCH_PRICES, "history", page, productId ?? ""], () => inventoryApi.branchPriceHistory(page, 20, productId), (r) => r, opts);
export const useProductGallery = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...PRODUCTS, id, "gallery"], () => inventoryApi.productGallery(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });
export const useImportProductPictures = mutation((file: File) => inventoryApi.importProductPictures(file), [[...PRODUCTS]]);
export const useAddGalleryImage = mutation(({ id, file }: { id: string; file: File }) => inventoryApi.addGalleryImage(id, file), [[...PRODUCTS]]);
export const useRemoveGalleryImage = mutation(({ id, imageId }: { id: string; imageId: string }) => inventoryApi.removeGalleryImage(id, imageId), [[...PRODUCTS]]);
export const useMakeMainImage = mutation(({ id, imageId }: { id: string; imageId: string }) => inventoryApi.makeMainImage(id, imageId), [[...PRODUCTS]]);
export const useUploadProductImage = mutation(({ id, file }: { id: string; file: File }) => inventoryApi.uploadProductImage(id, file), [[...PRODUCTS]]);

export const useCreateVariant = mutation(({ productId, data }: { productId: string; data: object }) => inventoryApi.createVariant(productId, data), [[...PRODUCTS], [...VARIANTS], [...VALUATION]]);
export const useUpdateVariant = mutation(({ productId, id, data }: { productId: string; id: string; data: object }) => inventoryApi.updateVariant(productId, id, data), [[...PRODUCTS], [...VARIANTS], [...VALUATION]]);
export const useRestockVariant = mutation(({ productId, id, data }: { productId: string; id: string; data: { qty: number; mode: string; warehouse_id?: string } }) => inventoryApi.restockVariant(productId, id, data),
  [[...PRODUCTS], [...VARIANTS], [...VALUATION], ["inventory", "warehouses"], ["inventory", "stock-by-warehouse"], ["inventory", "branches"]]);
export const useDeleteVariant = mutation(({ productId, id }: { productId: string; id: string }) => inventoryApi.deleteVariant(productId, id), [[...PRODUCTS], [...VARIANTS], [...VALUATION]]);

export const useCreateCategory = mutation((d: object) => inventoryApi.createCategory(d), [[...CATEGORIES], [...VALUATION]]);
export const useUpdateCategory = mutation(({ id, data }: { id: string; data: object }) => inventoryApi.updateCategory(id, data), [[...CATEGORIES], [...VALUATION]]);
export const useDeleteCategory = mutation((id: string) => inventoryApi.deleteCategory(id), [[...CATEGORIES], [...VALUATION]]);
export const useImportCategories = mutation((names: string[]) => inventoryApi.importCategories(names), [[...CATEGORIES], [...VALUATION]]);

export const useCreateBrand = mutation((d: object) => inventoryApi.createBrand(d), [[...BRANDS], [...VALUATION]]);
export const useUpdateBrand = mutation(({ id, data }: { id: string; data: object }) => inventoryApi.updateBrand(id, data), [[...BRANDS], [...VALUATION]]);
export const useDeleteBrand = mutation((id: string) => inventoryApi.deleteBrand(id), [[...BRANDS], [...VALUATION]]);

export const useCreateUnit = mutation((d: object) => inventoryApi.createUnit(d), [[...UNITS], [...VALUATION]]);
export const useUpdateUnit = mutation(({ id, data }: { id: string; data: object }) => inventoryApi.updateUnit(id, data), [[...UNITS], [...VALUATION]]);
export const useDeleteUnit = mutation((id: string) => inventoryApi.deleteUnit(id), [[...UNITS], [...VALUATION]]);
export const useImportUnits = mutation((units: { name: string; abbreviation: string | null }[]) => inventoryApi.importUnits(units), [[...UNITS], [...VALUATION]]);

export const useCreateSupplier = mutation((d: object) => inventoryApi.createSupplier(d), [[...SUPPLIERS]]);
export const useBulkCreateSuppliers = mutation((items: object[]) => inventoryApi.bulkCreateSuppliers(items), [[...SUPPLIERS]]);
export const useUpdateSupplier = mutation(({ id, data }: { id: string; data: object }) => inventoryApi.updateSupplier(id, data), [[...SUPPLIERS]]);
export const useDeleteSupplier = mutation((id: string) => inventoryApi.deleteSupplier(id), [[...SUPPLIERS]]);

// ── Sales ────────────────────────────────────────────────────────────────────

const CUSTOMERS = ["sales", "customers"] as const;
const DEALS = ["sales", "deals"] as const;
const ORDERS = ["sales", "orders"] as const;
const RETURNS = ["sales", "returns"] as const;
const TARGETS = ["sales", "targets"] as const;

const PHARMACY_INSURANCE = ["pharmacy", "insurance"] as const;

export const usePharmacyInsuranceOverview = (opts?: QueryOpts) =>
  useQ([...PHARMACY_INSURANCE, "overview"], () => pharmacyApi.overview(), (r) => r.data, opts);
export const usePharmacyInsuranceProviders = (page = 1, search?: string, active?: boolean, opts?: QueryOpts) =>
  useQ([...PHARMACY_INSURANCE, "providers", page, search ?? "", active ?? "all"], () => pharmacyApi.providers(page, search, active), (r) => r.data, opts);
export const useCreatePharmacyInsuranceProvider = mutation((data: InsuranceProviderInput) => pharmacyApi.createProvider(data), [[...PHARMACY_INSURANCE, "providers"], [...PHARMACY_INSURANCE, "overview"]]);
export const useUpdatePharmacyInsuranceProvider = mutation(({ id, data }: { id: string; data: Partial<InsuranceProviderInput> }) => pharmacyApi.updateProvider(id, data), [[...PHARMACY_INSURANCE, "providers"], [...PHARMACY_INSURANCE, "overview"]]);
export const usePharmacyInsurancePlans = (page = 1, search?: string, active?: boolean, opts?: QueryOpts) =>
  useQ([...PHARMACY_INSURANCE, "plans", page, search ?? "", active ?? "all"], () => pharmacyApi.plans(page, search, active), (r) => r.data, opts);
export const useCreatePharmacyInsurancePlan = mutation((data: InsurancePlanInput) => pharmacyApi.createPlan(data), [[...PHARMACY_INSURANCE, "plans"], [...PHARMACY_INSURANCE, "overview"]]);
export const useUpdatePharmacyInsurancePlan = mutation(({ id, data }: { id: string; data: Partial<InsurancePlanInput> }) => pharmacyApi.updatePlan(id, data), [[...PHARMACY_INSURANCE, "plans"], [...PHARMACY_INSURANCE, "overview"]]);
export const usePharmacyInsuranceRules = (page = 1, search?: string, active?: boolean, opts?: QueryOpts) =>
  useQ([...PHARMACY_INSURANCE, "rules", page, search ?? "", active ?? "all"], () => pharmacyApi.rules(page, search, active), (r) => r.data, opts);
export const useCreatePharmacyInsuranceRule = mutation((data: InsuranceRuleInput) => pharmacyApi.createRule(data), [[...PHARMACY_INSURANCE, "rules"], [...PHARMACY_INSURANCE, "overview"]]);
export const useUpdatePharmacyInsuranceRule = mutation(({ id, data }: { id: string; data: Partial<InsuranceRuleInput> }) => pharmacyApi.updateRule(id, data), [[...PHARMACY_INSURANCE, "rules"], [...PHARMACY_INSURANCE, "overview"]]);
/** One customer's insurance cards. Never shows another customer's while a new one loads. */
export const useCustomerInsurance = (customerId: string | null | undefined, opts?: QueryOpts) =>
  useQ([...PHARMACY_INSURANCE, "coverages", customerId ?? ""], () => pharmacyApi.coverages(1, { customer_id: customerId! }), (r) => r.data.items, { placeholderData: undefined, ...opts, enabled: !!customerId && (opts?.enabled ?? true) });
export const useSaveCustomerInsurance = mutation(({ id, data }: { id?: string; data: InsuranceCoverageInput }) => {
  const { customer_id, ...changes } = data;
  return id ? pharmacyApi.updateCoverage(id, changes) : pharmacyApi.createCoverage({ customer_id, ...changes });
}, [[...PHARMACY_INSURANCE]]);
/** What the insurer and the customer each pay for a cart. Always the current cart's answer, never an earlier one's. */
export const useInsurancePreview = (input: InsurancePreviewInput | null) =>
  useQ([...PHARMACY_INSURANCE, "preview", input], () => pharmacyApi.preview(input!), (r) => r.data, { enabled: !!input, placeholderData: undefined, staleTime: 0, retry: false });
export const usePharmacyInsuranceClaims = (page = 1, filters: InsuranceClaimFilters = {}, opts?: QueryOpts) =>
  useQ([...PHARMACY_INSURANCE, "claims", page, filters], () => pharmacyApi.claims(page, filters), (r) => r.data, opts);
export const usePharmacyInsuranceClaim = (id: string | null) =>
  useQ([...PHARMACY_INSURANCE, "claims", "one", id], () => pharmacyApi.claim(id!), (r) => r.data, { enabled: !!id, placeholderData: undefined });
// An insurer's answer or payment also moves the sale's balance, the customer's debt and the books.
const CLAIM_MONEY = [[...PHARMACY_INSURANCE], [...ORDERS], [...CUSTOMERS], ["debts"], ["accounting", "transactions"], ["accounting", "reports"], ["accounting", "receivables"]];
export const useSubmitInsuranceClaim = mutation((id: string) => pharmacyApi.submitClaim(id), [[...PHARMACY_INSURANCE]]);
export const useSaveInsuranceClaimNotes = mutation(({ id, notes }: { id: string; notes: string | null }) => pharmacyApi.updateClaimNotes(id, notes), [[...PHARMACY_INSURANCE, "claims"]]);
export const useDecideInsuranceClaim = mutation(({ id, data }: { id: string; data: InsuranceClaimDecision }) => pharmacyApi.decideClaim(id, data), CLAIM_MONEY);
export const usePayInsuranceClaim = mutation(({ id, data }: { id: string; data: InsuranceClaimPayment }) => pharmacyApi.payClaim(id, data), CLAIM_MONEY);
export const useReverseInsuranceClaimPayment = mutation(({ id, reason }: { id: string; reason: string }) => pharmacyApi.reverseClaimPayment(id, reason), CLAIM_MONEY);

export const useCustomers = (page = 1, pageSize = 200, search?: string, customerType?: string, opts?: QueryOpts, period?: PeriodRange, status?: CustomerStatusFilter, figures?: boolean) =>
  useQ([...CUSTOMERS, page, pageSize, search ?? "", customerType ?? "all", periodKey(period), status ?? "current", figures ? "figures" : ""], () => salesApi.listCustomers(page, pageSize, search, customerType, period, status, figures), (r) => r.data, opts);
export const useCustomerActivity = (id: string, page = 1) => useQ([...CUSTOMERS, id, "activity", page], () => salesApi.customerActivity(id, page), (r) => r.data);
export const useCustomerDependencies = (id: string | null) => useQ([...CUSTOMERS, id ?? "", "dependencies"], () => salesApi.customerDependencies(id!), (r) => r.data, { enabled: !!id });
export const useSetCustomerStatus = mutation(({ id, status }: { id: string; status: CustomerStatus }) => salesApi.setCustomerStatus(id, status), [[...CUSTOMERS], ["sales", "customer-profile"]]);

export const useDeals = (page = 1, pageSize = 100, stage?: string, opts?: QueryOpts) =>
  useQ([...DEALS, page, pageSize, stage ?? "all"], () => salesApi.listDeals(page, pageSize, stage), (r) => r.data, opts);

export const useOrders = (page = 1, pageSize = 100, status?: string, search?: string, paymentStatus?: string, opts?: QueryOpts, period?: PeriodRange, archived = false, salespersonId?: string, paymentMethod?: string, backdated?: boolean) =>
  useQ([...ORDERS, page, pageSize, status ?? "all", search ?? "", paymentStatus ?? "all", periodKey(period), archived ? "archived" : "live", salespersonId ?? "", paymentMethod ?? "", backdated ? "backdated" : ""], () => salesApi.listOrders(page, pageSize, status, search, paymentStatus, period, archived, salespersonId, paymentMethod, backdated), (r) => r.data, opts);
export const useOrdersSummary = (f: { search?: string; period?: PeriodRange; salespersonId?: string; paymentMethod?: string; backdated?: boolean }) =>
  useQ([...ORDERS, "summary", f.search ?? "", periodKey(f.period), f.salespersonId ?? "", f.paymentMethod ?? "", f.backdated ? "backdated" : ""], () => salesApi.ordersSummary(f), (r) => r.data);

export const useOrderPayments = (orderId: string | undefined, opts?: QueryOpts) =>
  useQ([...ORDERS, orderId, "payments"], () => salesApi.listOrderPayments(orderId!), (r) => r.data, { ...opts, enabled: !!orderId && (opts?.enabled ?? true) });

export const useReturns = (page = 1, pageSize = 100, status?: string, opts?: QueryOpts, period?: PeriodRange) =>
  useQ([...RETURNS, page, pageSize, status ?? "all", periodKey(period)], () => salesApi.listReturns(page, pageSize, status, period), (r) => r.data, opts);

export const useTargets = (page = 1, pageSize = 100, period?: string, opts?: QueryOpts) =>
  useQ([...TARGETS, page, pageSize, period ?? "all"], () => salesApi.listTargets(page, pageSize, period), (r) => r.data, opts);

export const useCreateCustomer = mutation((d: object) => salesApi.createCustomer(d), [[...CUSTOMERS], [...PHARMACY_INSURANCE]]);
export const useBulkCreateCustomers = mutation((items: object[]) => salesApi.bulkCreateCustomers(items), [[...CUSTOMERS]]);
export const useUpdateCustomer = mutation(({ id, data }: { id: string; data: object }) => salesApi.updateCustomer(id, data), [[...CUSTOMERS]]);
export const useDeleteCustomer = mutation((id: string) => salesApi.deleteCustomer(id), [[...CUSTOMERS]]);

export const useCreateDeal = mutation((d: object) => salesApi.createDeal(d), [[...DEALS]]);
export const useUpdateDeal = mutation(({ id, data }: { id: string; data: object }) => salesApi.updateDeal(id, data), [[...DEALS]]);
export const useDeleteDeal = mutation((id: string) => salesApi.deleteDeal(id), [[...DEALS]]);

// ── CRM ─────────────────────────────────────────────────────────────────────

const CRM = ["crm"] as const;

export const useCrmContacts = (page = 1, pageSize = 25, search?: string, customerType?: string, opts?: QueryOpts) =>
  useQ([...CRM, "contacts", page, pageSize, search ?? "", customerType ?? "all"], () => crmApi.listContacts(page, pageSize, search, customerType), r => r.data, opts);

export const useCrmContact = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...CRM, "contacts", "detail", id], () => crmApi.getContact(id!), r => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true), placeholderData: undefined });

export const useCrmOpportunities = (page = 1, pageSize = 25, stage?: string, search?: string, opts?: QueryOpts) =>
  useQ([...CRM, "opportunities", page, pageSize, stage ?? "all", search ?? ""], () => crmApi.listOpportunities(page, pageSize, stage, search), r => r.data, opts);

export const useCrmActivities = (page = 1, pageSize = 25, filters: CrmActivityFilters = {}, opts?: QueryOpts) =>
  useQ([...CRM, "activities", page, pageSize, filters], () => crmApi.listActivities(page, pageSize, filters), r => r.data, opts);

export const useCrmCampaigns = (page = 1, pageSize = 25, search?: string, status?: string, opts?: QueryOpts) =>
  useQ([...CRM, "campaigns", page, pageSize, search ?? "", status ?? "all"], () => crmApi.listCampaigns(page, pageSize, search, status), r => r.data, opts);

export const useCrmEmails = (page = 1, pageSize = 25, search?: string, status?: string, opts?: QueryOpts) =>
  useQ([...CRM, "emails", page, pageSize, search ?? "", status ?? "all"], () => crmApi.listEmails(page, pageSize, search, status), r => r.data, opts);

const CRM_CONTACTS = [...CRM, "contacts"];
const CRM_OPPORTUNITIES = [...CRM, "opportunities"];
export const useCreateCrmContact = mutation((data: object) => crmApi.createContact(data), [CRM_CONTACTS, [...CUSTOMERS]]);
export const useUpdateCrmContact = mutation(({ id, data }: { id: string; data: object }) => crmApi.updateContact(id, data), [CRM_CONTACTS, [...CUSTOMERS]]);
export const useDeleteCrmContact = mutation((id: string) => crmApi.deleteContact(id), [CRM_CONTACTS, [...CUSTOMERS]]);
export const useCreateCrmOpportunity = mutation((data: object) => crmApi.createOpportunity(data), [CRM_OPPORTUNITIES, [...DEALS]]);
export const useUpdateCrmOpportunity = mutation(({ id, data }: { id: string; data: object }) => crmApi.updateOpportunity(id, data), [CRM_OPPORTUNITIES, [...DEALS]]);
export const useDeleteCrmOpportunity = mutation((id: string) => crmApi.deleteOpportunity(id), [CRM_OPPORTUNITIES, [...DEALS]]);
export const useCreateCrmActivity = mutation((data: object) => crmApi.createActivity(data), [[...CRM]]);
export const useUpdateCrmActivity = mutation(({ id, data }: { id: string; data: object }) => crmApi.updateActivity(id, data), [[...CRM]]);
export const useDeleteCrmActivity = mutation((id: string) => crmApi.deleteActivity(id), [[...CRM]]);
export const useCreateCrmCampaign = mutation((data: object) => crmApi.createCampaign(data), [[...CRM]]);
export const useUpdateCrmCampaign = mutation(({ id, data }: { id: string; data: object }) => crmApi.updateCampaign(id, data), [[...CRM]]);
export const useDeleteCrmCampaign = mutation((id: string) => crmApi.deleteCampaign(id), [[...CRM]]);
export const useCreateCrmEmailLog = mutation((data: object) => crmApi.createEmail(data), [[...CRM]]);
export const useUpdateCrmEmailLog = mutation(({ id, data }: { id: string; data: object }) => crmApi.updateEmail(id, data), [[...CRM]]);
export const useDeleteCrmEmailLog = mutation((id: string) => crmApi.deleteEmail(id), [[...CRM]]);

export const useCreateOrder = mutation((d: object) => salesApi.createOrder(d), [["debts"], [...PHARMACY_INSURANCE], [...ORDERS], ["accounting", "transactions"], ["accounting", "reports"], [...PRODUCTS], [...VALUATION]]);
export const useBulkCreateOrders = mutation((items: object[]) => salesApi.bulkCreateOrders(items), [[...ORDERS], [...CUSTOMERS], ["accounting", "transactions"], ["accounting", "reports"], [...PRODUCTS], [...VALUATION]]);
export const useApproveOrder = mutation(({ id, note }: { id: string; note?: string }) => salesApi.approveOrder(id, note), [[...ORDERS], [...PHARMACY_INSURANCE], ["accounting", "transactions"], ["accounting", "reports"], ["inventory"]]);
export const useRejectOrder = mutation(({ id, note }: { id: string; note?: string }) => salesApi.rejectOrder(id, note), [[...ORDERS]]);
export const useSalesTeam = (opts?: QueryOpts) => useQ(["sales", "team"], () => salesApi.team(), (r) => r.data, { staleTime: 5 * 60_000, ...opts });
export const useChangeSalesperson = mutation((v: { id: string; salespersonId: string; reason: string }) => salesApi.changeSalesperson(v.id, v.salespersonId, v.reason), [[...ORDERS], ["reports"]]);

const QUOTATIONS = ["sales", "quotations"] as const;
export const useQuotations = (page = 1, f: { status?: string; search?: string; salesperson_id?: string } = {}, opts?: QueryOpts) =>
  useQ([...QUOTATIONS, page, f.status ?? "all", f.search ?? "", f.salesperson_id ?? ""], () => salesApi.listQuotations(page, 25, f), (r) => r.data, { placeholderData: undefined, ...opts });
export const useQuotation = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...QUOTATIONS, id], () => salesApi.getQuotation(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });
export const useQuotationActivity = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...QUOTATIONS, id, "activity"], () => salesApi.quotationActivity(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });
export const useCreateQuotation = mutation((data: QuotationInput) => salesApi.createQuotation(data), [[...QUOTATIONS]]);
export const useUpdateQuotation = mutation((v: { id: string; data: Partial<QuotationInput> }) => salesApi.updateQuotation(v.id, v.data), [[...QUOTATIONS]]);
export const useQuotationAction = mutation((v: { id: string; action: "send" | "accept" | "convert" }) => salesApi.quotationAction(v.id, v.action), [[...QUOTATIONS], [...ORDERS]]);
export const useRejectQuotation = mutation((v: { id: string; reason: string }) => salesApi.rejectQuotation(v.id, v.reason), [[...QUOTATIONS]]);

export const useUpdateOrder = mutation(({ id, data }: { id: string; data: object }) => salesApi.updateOrder(id, data), [[...ORDERS], ["accounting", "transactions"], ["accounting", "reports"]]);
export const useCorrectOrder = mutation((v: { id: string; data: object }) => salesApi.correctOrder(v.id, v.data), [[...ORDERS], ["accounting", "transactions"], ["accounting", "reports"], ["inventory"]]);
export const useVoidOrder = mutation((v: { id: string; reason: string }) => salesApi.voidOrder(v.id, v.reason), [[...ORDERS], [...PHARMACY_INSURANCE], ["accounting", "transactions"], ["accounting", "reports"], ["inventory"]]);
export const useRequestVoid = mutation((v: { id: string; reason: string }) => salesApi.requestVoid(v.id, v.reason), [["approvals"]]);
export const useArchiveOrder = mutation((v: { id: string; reason: string }) => salesApi.archiveOrder(v.id, v.reason), [[...ORDERS]]);
export const useRestoreOrder = mutation((id: string) => salesApi.restoreOrder(id), [[...ORDERS]]);
export const useDeleteOrder = mutation((id: string) => salesApi.deleteOrder(id), [[...ORDERS], ["accounting", "transactions"], ["accounting", "reports"]]);

const ORDER_PAYMENT_INVALIDATIONS = [[...ORDERS], [...CUSTOMERS], ["accounting", "transactions"], ["accounting", "reports"], ["accounting", "receivables"]];
export const useRecordOrderPayment = mutation(({ orderId, data }: { orderId: string; data: object }) => salesApi.recordOrderPayment(orderId, data), ORDER_PAYMENT_INVALIDATIONS);
export const useReverseOrderPayment = mutation(({ paymentId, reason }: { paymentId: string; reason?: string }) => salesApi.reverseOrderPayment(paymentId, reason), ORDER_PAYMENT_INVALIDATIONS);

export const useCreateReturn = mutation((d: object) => salesApi.createReturn(d), [[...RETURNS], [...PHARMACY_INSURANCE], ["accounting", "transactions"], ["accounting", "reports"], [...PRODUCTS], [...VALUATION]]);
export const useUpdateReturn = mutation(({ id, data }: { id: string; data: object }) => salesApi.updateReturn(id, data), [[...RETURNS], [...PHARMACY_INSURANCE], ["accounting", "transactions"], ["accounting", "reports"]]);
export const useDeleteReturn = mutation((id: string) => salesApi.deleteReturn(id), [[...RETURNS], ["accounting", "transactions"], ["accounting", "reports"]]);

export const useCreateTarget = mutation((d: object) => salesApi.createTarget(d), [[...TARGETS]]);
export const useUpdateTarget = mutation(({ id, data }: { id: string; data: object }) => salesApi.updateTarget(id, data), [[...TARGETS]]);
export const useDeleteTarget = mutation((id: string) => salesApi.deleteTarget(id), [[...TARGETS]]);

// ── Accounting ──────────────────────────────────────────────────────────────────

const REPORTS = ["accounting", "reports"] as const;
const ACCOUNTS = ["accounting", "accounts"] as const;
const EXPENSES = ["accounting", "expenses"] as const;
const TRANSACTIONS = ["accounting", "transactions"] as const;

export const useReceivablesSummary = (opts?: QueryOpts) =>
  useQ(["accounting", "receivables"], () => accountingApi.receivablesSummary(), (r) => r.data, opts);

export const useTrialBalance = (from?: string, to?: string, opts?: QueryOpts) =>
  useQ([...REPORTS, "trial-balance", from ?? "all", to ?? "all"], () => accountingApi.trialBalance(from, to), (r) => r.data, opts);

export const useIncomeStatement = (from?: string, to?: string, opts?: QueryOpts) =>
  useQ([...REPORTS, "income-statement", from ?? "all", to ?? "all"], () => accountingApi.incomeStatement(from, to), (r) => r.data, opts);
/** Overview dashboard revenue (sales, other income, total). Under REPORTS so posting or voiding a journal refreshes it. */
export const useRevenueSummary = (from: string, to: string, opts?: QueryOpts) =>
  useQ([...REPORTS, "revenue-summary", from, to], () => financialApi.revenueSummary(from, to), (r) => r.data, opts);

export const useBalanceSheet = (asOf?: string, opts?: QueryOpts) =>
  useQ([...REPORTS, "balance-sheet", asOf ?? "all"], () => accountingApi.balanceSheet(asOf), (r) => r.data, opts);

export const useCashFlow = (from?: string, to?: string, opts?: QueryOpts) =>
  useQ([...REPORTS, "cash-flow", from ?? "all", to ?? "all"], () => accountingApi.cashFlow(from, to), (r) => r.data, opts);

export const useGeneralLedger = (from?: string, to?: string, accountId?: string, opts?: QueryOpts) =>
  useQ([...REPORTS, "general-ledger", from ?? "all", to ?? "all", accountId ?? "all"], () => accountingApi.generalLedger(from, to, accountId), (r) => r.data, opts);

export const useAccounts = (type?: string, opts?: QueryOpts) =>
  useQ([...ACCOUNTS, type ?? "all"], () => accountingApi.listAccounts(type), (r) => r.data, opts);

export const useExpenses = (status?: string, page = 1, pageSize = 50, search?: string, opts?: QueryOpts) =>
  useQ([...EXPENSES, status ?? "all", page, pageSize, search ?? ""], () => accountingApi.listExpenses(status, page, pageSize, search), (r) => r.data, opts);

export const useTransactions = (type?: string, status?: string, opts?: QueryOpts) =>
  useQ([...TRANSACTIONS, type ?? "all", status ?? "all"], () => accountingApi.listTransactions(type, status), (r) => r.data, opts);

export const useCreateAccount = mutation((d: Parameters<typeof accountingApi.createAccount>[0]) => accountingApi.createAccount(d), [[...ACCOUNTS], [...REPORTS]]);
export const useUpdateAccount = mutation(({ id, data }: { id: string; data: Parameters<typeof accountingApi.updateAccount>[1] }) => accountingApi.updateAccount(id, data), [[...ACCOUNTS], [...REPORTS], ["reports"], ["daily-branches"]]);
export const useDeleteAccount = mutation((id: string) => accountingApi.deleteAccount(id), [[...ACCOUNTS], [...REPORTS]]);
export const useSeedAccounts = mutation(() => accountingApi.seedAccounts(), [[...ACCOUNTS], [...REPORTS]]);

export const useCreateExpense = mutation((d: Parameters<typeof accountingApi.createExpense>[0]) => accountingApi.createExpense(d), [[...EXPENSES], [...REPORTS], [...TRANSACTIONS]]);
export const useBulkCreateExpenses = mutation((items: object[]) => accountingApi.bulkCreateExpenses(items), [[...EXPENSES], [...REPORTS], [...TRANSACTIONS]]);
export const useApproveExpense = mutation((id: string) => accountingApi.approveExpense(id), [[...EXPENSES], [...REPORTS], [...TRANSACTIONS]]);
export const useRejectExpense = mutation((id: string) => accountingApi.rejectExpense(id), [[...EXPENSES], [...REPORTS], [...TRANSACTIONS]]);
export const useDeleteExpense = mutation((id: string) => accountingApi.deleteExpense(id), [[...EXPENSES], [...REPORTS], [...TRANSACTIONS]]);

export const useCreateTransaction = mutation((d: Parameters<typeof accountingApi.createTransaction>[0]) => accountingApi.createTransaction(d), [[...TRANSACTIONS], [...REPORTS], [...ACCOUNTS], [...EXPENSES]]);
export const usePostTransaction = mutation((id: string) => accountingApi.postTransaction(id), [[...TRANSACTIONS], [...REPORTS], [...ACCOUNTS], [...EXPENSES]]);
export const useVoidTransaction = mutation((id: string) => accountingApi.voidTransaction(id), [[...TRANSACTIONS], [...REPORTS], [...ACCOUNTS], [...EXPENSES]]);
export const useBackfillSales = mutation(() => accountingApi.backfillSales(), [[...TRANSACTIONS], [...REPORTS], [...ACCOUNTS], [...EXPENSES]]);

// ── HR ───────────────────────────────────────────────────────────────────────

const EMPLOYEES = ["hr", "employees"] as const;
const ATTENDANCE = ["hr", "attendance"] as const;
const LEAVE = ["hr", "leave"] as const;
const PAYROLL = ["hr", "payroll"] as const;
const APPLICANTS = ["hr", "applicants"] as const;
const DEPARTMENTS = ["hr", "departments"] as const;

export const useDepartments = (opts?: QueryOpts) =>
  useQ([...DEPARTMENTS], () => departmentsApi.list(), (r) => r.data, opts);

export const useDepartmentTemplates = (opts?: QueryOpts) =>
  useQ([...DEPARTMENTS, "templates"], () => departmentsApi.templates(), (r) => r.data, opts);

// Tenant self-service department CRUD — distinct from useCreateDepartment /
// useDeleteDepartment above, which are the super-admin console's versions
// (they take a tenantId and hit the /admin/tenants/{id}/departments routes).
export const useCreateOwnDepartment = mutation((d: Parameters<typeof departmentsApi.create>[0]) => departmentsApi.create(d), [[...DEPARTMENTS]]);
export const useUpdateOwnDepartment = mutation(({ id, data }: { id: string; data: Parameters<typeof departmentsApi.update>[1] }) => departmentsApi.update(id, data), [[...DEPARTMENTS]]);
export const useDeleteOwnDepartment = mutation((id: string) => departmentsApi.delete(id), [[...DEPARTMENTS]]);
export const useImportDepartments = mutation((names: string[]) => departmentsApi.import(names), [[...DEPARTMENTS]]);

export const useEmployees = (status?: string, opts?: QueryOpts) =>
  useQ([...EMPLOYEES, status ?? "all"], () => hrApi.listEmployees(status), (r) => r.data, opts);

export const useAttendance = (status?: string, opts?: QueryOpts) =>
  useQ([...ATTENDANCE, status ?? "all"], () => hrApi.listAttendance(status), (r) => r.data, opts);

export const useLeave = (status?: string, opts?: QueryOpts) =>
  useQ([...LEAVE, status ?? "all"], () => hrApi.listLeave(status), (r) => r.data, opts);

export const usePayroll = (period?: string, status?: string, opts?: QueryOpts) =>
  useQ([...PAYROLL, period ?? "all", status ?? "all"], () => hrApi.listPayroll(period, status), (r) => r.data, opts);

export const useApplicants = (stage?: string, opts?: QueryOpts) =>
  useQ([...APPLICANTS, stage ?? "all"], () => hrApi.listApplicants(stage), (r) => r.data, opts);

export const useCreateEmployee = mutation((d: Parameters<typeof hrApi.createEmployee>[0]) => hrApi.createEmployee(d), [[...EMPLOYEES]]);
export const useUpdateEmployee = mutation(({ id, data }: { id: string; data: Parameters<typeof hrApi.updateEmployee>[1] }) => hrApi.updateEmployee(id, data), [[...EMPLOYEES]]);
export const useDeleteEmployee = mutation((id: string) => hrApi.deleteEmployee(id), [[...EMPLOYEES]]);

export const useCreateAttendance = mutation((d: Parameters<typeof hrApi.createAttendance>[0]) => hrApi.createAttendance(d), [[...ATTENDANCE]]);
export const useUpdateAttendance = mutation(({ id, data }: { id: string; data: Parameters<typeof hrApi.updateAttendance>[1] }) => hrApi.updateAttendance(id, data), [[...ATTENDANCE]]);
export const useDeleteAttendance = mutation((id: string) => hrApi.deleteAttendance(id), [[...ATTENDANCE]]);

export const useCreateLeave = mutation((d: Parameters<typeof hrApi.createLeave>[0]) => hrApi.createLeave(d), [[...LEAVE]]);
export const useApproveLeave = mutation((id: string) => hrApi.approveLeave(id), [[...LEAVE]]);
export const useRejectLeave = mutation((id: string) => hrApi.rejectLeave(id), [[...LEAVE]]);
export const useDeleteLeave = mutation((id: string) => hrApi.deleteLeave(id), [[...LEAVE]]);

export const useCreatePayroll = mutation((d: Parameters<typeof hrApi.createPayroll>[0]) => hrApi.createPayroll(d), [[...PAYROLL]]);
export const useMarkPaid = mutation((id: string) => hrApi.markPaid(id), [[...PAYROLL]]);
export const useDeletePayroll = mutation((id: string) => hrApi.deletePayroll(id), [[...PAYROLL]]);

export const useCreateApplicant = mutation((d: Parameters<typeof hrApi.createApplicant>[0]) => hrApi.createApplicant(d), [[...APPLICANTS]]);
export const useUpdateApplicant = mutation(({ id, data }: { id: string; data: Parameters<typeof hrApi.updateApplicant>[1] }) => hrApi.updateApplicant(id, data), [[...APPLICANTS]]);
export const useDeleteApplicant = mutation((id: string) => hrApi.deleteApplicant(id), [[...APPLICANTS]]);

// ── Procurement ──────────────────────────────────────────────────────────────

const PURCHASES = ["procurement", "purchase-orders"] as const;

export const usePurchaseOrders = (status?: string, page = 1, pageSize = 100, opts?: QueryOpts, filters?: import("./procurement").PurchaseHistoryFilters, scope = "") =>
  useQ([...PURCHASES, scope, status ?? "all", page, pageSize, filters], () => procurementApi.listPurchaseOrders(status, page, pageSize, filters), (r) => r.data, opts);

export const usePurchaseOrder = (id: string | undefined, opts?: QueryOpts, scope = "") =>
  useQ([...PURCHASES, scope, id], () => procurementApi.getPurchaseOrder(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });

export const useCreatePurchaseOrder = mutation((d: PurchaseCreateInput) => procurementApi.createPurchaseOrder(d), [["procurement"], ["debts"], [...PURCHASES], [...PRODUCTS], [...VARIANTS], [...VALUATION], ["accounting", "transactions"], ["accounting", "reports"]]);
export const useUpdatePurchaseOrder = mutation(({ id, data }: { id: string; data: object }) => procurementApi.updatePurchaseOrder(id, data), [["procurement"], ["debts"]]);
export const useReceivePurchaseOrder = mutation((input: string | { id: string; dueDate?: string }) => typeof input === "string" ? procurementApi.receivePurchaseOrder(input) : procurementApi.receivePurchaseOrder(input.id, input.dueDate), [["debts"], [...PURCHASES], [...PRODUCTS], [...VARIANTS], [...VALUATION], ["accounting", "transactions"], ["accounting", "reports"]]);
export const useCancelPurchaseOrder = mutation((id: string) => procurementApi.cancelPurchaseOrder(id), [[...PURCHASES]]);
export const useDeletePurchaseOrder = mutation((id: string) => procurementApi.deletePurchaseOrder(id), [[...PURCHASES], [...PRODUCTS], [...VALUATION]]);

const REQUISITIONS = ["procurement", "requisitions"] as const;

export const useRequisitions = (status?: string, opts?: QueryOpts) =>
  useQ([...REQUISITIONS, status ?? "all"], () => procurementApi.listRequisitions(status), (r) => r.data, opts);

export const useCreateRequisition = mutation((d: RequisitionCreateInput) => procurementApi.createRequisition(d), [[...REQUISITIONS]]);
export const useApproveRequisition = mutation((id: string) => procurementApi.approveRequisition(id), [[...REQUISITIONS]]);
export const useRejectRequisition = mutation((id: string) => procurementApi.rejectRequisition(id), [[...REQUISITIONS]]);
export const useDeleteRequisition = mutation((id: string) => procurementApi.deleteRequisition(id), [[...REQUISITIONS]]);

const PURCHASE_RETURNS = ["procurement", "purchase-returns"] as const;

export const usePurchaseReturns = (opts?: QueryOpts, page = 1, search = "", scope = "") =>
  useQ([...PURCHASE_RETURNS, scope, page, search], () => procurementApi.listPurchaseReturns(page, 25, search), (r) => r.data, opts);

export const useCreatePurchaseReturn = mutation((d: PurchaseReturnCreateInput) => procurementApi.createPurchaseReturn(d), [["procurement"], ["accounting"], [...PRODUCTS], [...VARIANTS], [...VALUATION]]);
export const useRefundPurchaseReturn = mutation(({id, data}: {id: string; data: object}) => procurementApi.refundPurchaseReturn(id, data), [["procurement"], ["inventory"], ["accounting"], ["debts"]]);
export const useReplacePurchaseReturn = mutation((id: string) => procurementApi.replacePurchaseReturn(id), [["procurement"], ["inventory"], ["accounting"]]);
export const useDeletePurchaseReturn = mutation((id: string) => procurementApi.deletePurchaseReturn(id), [["procurement"], ["accounting"], [...PRODUCTS], [...VARIANTS], [...VALUATION]]);

// ── Admin ────────────────────────────────────────────────────────────────────

const ADMIN_STATS = ["admin", "stats"] as const;
const ADMIN_ANALYTICS = ["admin", "analytics"] as const;
const TENANTS = ["admin", "tenants"] as const;

export const useAdminStats = (opts?: QueryOpts) =>
  useQ([...ADMIN_STATS], () => adminApi.stats(), (r) => r.data, opts);

export const useAdminTenantAnalytics = (opts?: QueryOpts) =>
  useQ(["admin", "tenant-analytics"], () => adminApi.tenantAnalytics(), (r) => r.data, opts);

export const useAdminFeatureUsage = (opts?: QueryOpts) =>
  useQ(["admin", "feature-usage"], () => adminApi.featureUsage(), (r) => r.data, opts);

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

export const useAnalyticsRecentTenants = (q: Parameters<typeof adminApi.analyticsRecentTenants>[0], opts?: QueryOpts) =>
  useQ(analyticsKey("recent-tenants", q), () => adminApi.analyticsRecentTenants(q), (r) => r.data.items, { ...ANALYTICS_OPTS, ...opts });

// Filter dropdown values change rarely — keep them for 5 minutes.
export const useAnalyticsFilterOptions = (q: Parameters<typeof adminApi.analyticsFilterOptions>[0], opts?: QueryOpts) =>
  useQ(analyticsKey("filter-options", q), () => adminApi.analyticsFilterOptions(q), (r) => r.data, { staleTime: 5 * 60_000, ...opts });

export const useUsers = (page = 1, pageSize = 50, filters: AdminUserFilters = {}, opts?: QueryOpts) =>
  useQ(["admin", "users", page, pageSize, filters], () => adminApi.listUsers(page, pageSize, filters), (r) => r.data, opts);

export const useTenants = (page = 1, pageSize = 20, opts?: QueryOpts) =>
  useQ([...TENANTS, page, pageSize], () => adminApi.listTenants(page, pageSize), (r) => r.data, opts);

export const useTenant = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...TENANTS, id], () => adminApi.getTenant(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });

export const useTenantStats = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...TENANTS, id, "stats"], () => adminApi.tenantStats(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });

export const useTenantUsers = (id: string | undefined, page = 1, opts?: QueryOpts) =>
  useQ([...TENANTS, id, "users", page], () => adminApi.tenantUsers(id!, page), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });

export const useTenantDepartments = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...TENANTS, id, "departments"], () => adminApi.tenantDepartments(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });

export const useTenantRoles = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...TENANTS, id, "roles"], () => adminApi.tenantRoles(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });

export const useTenantBranches = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...TENANTS, id, "branches"], () => adminApi.tenantBranches(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });

export const useCreateTenant = mutation((d: Parameters<typeof adminApi.createTenant>[0]) => adminApi.createTenant(d), [[...TENANTS], [...ADMIN_STATS], [...ADMIN_ANALYTICS]]);
export const useUpdateTenant = mutation(({ id, data }: { id: string; data: Parameters<typeof adminApi.updateTenant>[1] }) => adminApi.updateTenant(id, data), [[...TENANTS], [...ADMIN_STATS], [...ADMIN_ANALYTICS]]);
export const useSuspendTenant = mutation((id: string) => adminApi.suspendTenant(id), [[...TENANTS], [...ADMIN_STATS], [...ADMIN_ANALYTICS]]);
export const useActivateTenant = mutation(({ id }: { id: string }) => adminApi.activateTenant(id), [[...TENANTS], [...ADMIN_STATS], [...ADMIN_ANALYTICS]]);
export const useDeleteTenant = mutation((id: string) => adminApi.deleteTenant(id), [[...TENANTS], [...ADMIN_STATS], [...ADMIN_ANALYTICS]]);
export const useResetTenantData = mutation(({ id, confirmName }: { id: string; confirmName: string }) => adminApi.resetTenantData(id, confirmName), [[...TENANTS], [...ADMIN_STATS], [...ADMIN_ANALYTICS]]);
export const useInviteUser = mutation(({ tenantId, data }: { tenantId: string; data: Parameters<typeof adminApi.inviteUser>[1] }) => adminApi.inviteUser(tenantId, data), [[...TENANTS], [...ADMIN_ANALYTICS]]);
export const useDeleteUser = mutation(({ tenantId, userId }: { tenantId: string; userId: string }) => adminApi.deleteUser(tenantId, userId), [[...TENANTS], [...ADMIN_ANALYTICS]]);

export const useCreateDepartment = mutation(({ tenantId, data }: { tenantId: string; data: Parameters<typeof adminApi.createDepartment>[1] }) => adminApi.createDepartment(tenantId, data), [[...TENANTS]]);
export const useDeleteDepartment = mutation(({ tenantId, departmentId }: { tenantId: string; departmentId: string }) => adminApi.deleteDepartment(tenantId, departmentId), [[...TENANTS]]);

export const useCreateRole = mutation(({ tenantId, data }: { tenantId: string; data: Parameters<typeof adminApi.createRole>[1] }) => adminApi.createRole(tenantId, data), [[...TENANTS]]);
export const useDeleteRole = mutation(({ tenantId, roleId }: { tenantId: string; roleId: string }) => adminApi.deleteRole(tenantId, roleId), [[...TENANTS]]);

export const useCreateBranch = mutation(({ tenantId, data }: { tenantId: string; data: Parameters<typeof adminApi.createBranch>[1] }) => adminApi.createBranch(tenantId, data), [[...TENANTS]]);
export const useDeleteBranch = mutation(({ tenantId, branchId }: { tenantId: string; branchId: string }) => adminApi.deleteBranch(tenantId, branchId), [[...TENANTS]]);

export const useTenantFeatures = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...TENANTS, id, "features"], () => adminApi.tenantFeatures(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });

export const useTenantLimits = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...TENANTS, id, "limits"], () => adminApi.tenantLimits(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });

export const useSetTenantFeatures = mutation(({ tenantId, features }: { tenantId: string; features: Record<string, boolean> }) => adminApi.setTenantFeatures(tenantId, { features }), [[...TENANTS]]);
export const useResetTenantFeatures = mutation((tenantId: string) => adminApi.resetTenantFeatures(tenantId), [[...TENANTS]]);
export const useSetTenantLimits = mutation(({ tenantId, data }: { tenantId: string; data: Parameters<typeof adminApi.setTenantLimits>[1] }) => adminApi.setTenantLimits(tenantId, data), [[...TENANTS]]);
export const useResetUserPassword = mutation(({ tenantId, userId }: { tenantId: string; userId: string }) => adminApi.resetUserPassword(tenantId, userId), [[...TENANTS]]);

// ── Current tenant entitlements ───────────────────────────────────────────────

const ENTITLEMENTS = ["tenants", "me", "entitlements"] as const;
const CURRENT_TENANT = ["tenants", "me", "current"] as const;

export const useMyEntitlements = (opts?: QueryOpts) =>
  useQ([...ENTITLEMENTS], () => tenantsApi.entitlements(), (r) => r.data, { refetchInterval: 15_000, refetchOnWindowFocus: true, ...opts });

/** Starts the entitlements request without subscribing to it, so it runs alongside the profile at sign-in instead of after
 *  it. `useMyEntitlements` shares the same cache entry: it picks up the request in flight rather than sending another. */
export const prefetchMyEntitlements = (client: QueryClient) =>
  client.prefetchQuery({ queryKey: [...ENTITLEMENTS], queryFn: () => tenantsApi.entitlements() });

const MODULES = ["tenants", "me", "modules"] as const;

export const useMyModules = (opts?: QueryOpts) =>
  useQ([...MODULES], () => tenantsApi.modules(), (r) => r.data, opts);

/** Turning a module on or off changes what the sidebar and every guarded page allow, so both views refresh. */
export const useSetMyModule = mutation(
  ({ key, enabled }: { key: string; enabled: boolean }) => tenantsApi.setModule(key, enabled),
  [[...MODULES], [...ENTITLEMENTS], ["users"], ["company-roles"]],
);

export const useCurrentTenant = (opts?: QueryOpts) =>
  useQ([...CURRENT_TENANT], () => tenantsApi.getCurrent(), (r) => r.data, opts);

export const useUpdateMyTenant = mutation(
  ({ id, data }: { id: string; data: Parameters<typeof tenantsApi.update>[1] }) => tenantsApi.update(id, data),
  [[...CURRENT_TENANT]],
);

export const useUploadMyTenantLogo = mutation(
  ({ id, file }: { id: string; file: File }) => tenantsApi.uploadLogo(id, file),
  [[...CURRENT_TENANT]],
);

// ── Owner data removal requests ──────────────────────────────────────────────
const DATA_REMOVAL_REQUESTS = ["tenants", "data-removal-requests"] as const;
export const useDataRemovalModules = (opts?: QueryOpts) =>
  useQ([...DATA_REMOVAL_REQUESTS, "modules"], () => dataManagementRequestsApi.modules(), (r) => r.data, opts);
export const useDataRemovalRequests = (page = 1, opts?: QueryOpts) =>
  useQ([...DATA_REMOVAL_REQUESTS, page], () => dataManagementRequestsApi.list(page), (r) => r.data, opts);
export const useCreateDataRemovalRequest = mutation(
  (data: Parameters<typeof dataManagementRequestsApi.create>[0]) => dataManagementRequestsApi.create(data),
  [[...DATA_REMOVAL_REQUESTS]],
);

// ── Currency ────────────────────────────────────────────────────────────────────────────────────

const CURRENCY_KEY = ["currency"] as const;

/** Base currency of the current business + whether it can still be changed. */
export const useCurrencySettings = (opts?: QueryOpts) =>
  useQ([...CURRENCY_KEY, "settings"], () => currencyApi.settings(), (r) => r.data, opts);

export const useExchangeRates = (page = 1, pageSize = 20, opts?: QueryOpts) =>
  useQ([...CURRENCY_KEY, "rates", page, pageSize], () => currencyApi.listRates(page, pageSize), (r) => r.data, opts);

export const useCreateExchangeRate = mutation((d: Parameters<typeof currencyApi.createRate>[0]) => currencyApi.createRate(d), [[...CURRENCY_KEY]]);

/** The rate a new document in `from` would get (→ base currency by default). Errors when none is set. */
export const useLookupRate = (from: string | undefined, to?: string, at?: string, opts?: QueryOpts) =>
  useQ([...CURRENCY_KEY, "lookup", from, to ?? "base", at ?? "now"], () => currencyApi.lookup(from!, to, at), (r) => r.data, {
    ...opts, enabled: !!from && (opts?.enabled ?? true), retry: false,
  });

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

// ── Pesaa AI ────────────────────────────────────────────────────────────────────────────────────

const AI_KEY = ["ai"] as const;

export const useAiStatus = (opts?: QueryOpts) => useQ([...AI_KEY, "status"], () => aiApi.status(), (r) => r.data, { staleTime: 30_000, ...opts });
export const useAiSuggestions = (module: string, opts?: QueryOpts) =>
  useQ([...AI_KEY, "suggestions", module], () => aiApi.suggestions(module), (r) => r.data, { staleTime: 5 * 60_000, ...opts });
export const useAiConversations = (opts?: QueryOpts) => useQ([...AI_KEY, "conversations"], () => aiApi.conversations(), (r) => r.data, opts);
export const useAiChat = mutation(
  (d: Parameters<typeof aiApi.chat>[0]) => aiApi.chat(d),
  [[...AI_KEY, "conversations"], [...AI_KEY, "status"]],
);
export const useAiInsights = (opts?: QueryOpts) => useQ([...AI_KEY, "insights"], () => aiApi.insights(), (r) => r.data, { staleTime: 5 * 60_000, ...opts });
export const useConfirmAiAction = mutation((id: string) => aiApi.confirmAction(id), [["sales"], ["orders"], ["procurement"], [...AI_KEY, "insights"]]);
export const useCancelAiAction = mutation((id: string) => aiApi.cancelAction(id), []);
export const useDeleteAiConversation = mutation((id: string) => aiApi.deleteConversation(id), [[...AI_KEY, "conversations"]]);

// Super-admin
export const useAiAdminSettings = (opts?: QueryOpts) => useQ([...AI_KEY, "admin", "settings"], () => aiApi.adminSettings(), (r) => r.data, opts);
export const useUpdateAiSettings = mutation(
  (d: Parameters<typeof aiApi.updateAdminSettings>[0]) => aiApi.updateAdminSettings(d),
  [[...AI_KEY]],
);
export const useAiAdminUsage = (days = 30, opts?: QueryOpts) => useQ([...AI_KEY, "admin", "usage", days], () => aiApi.adminUsage(days), (r) => r.data, opts);

// ── Repairs ────────────────────────────────────────────────────────────────────────────────────

const REPAIRS_KEY = ["repairs"] as const;

export const useRepairJobs = (status?: string, page = 1, pageSize = 50, opts?: QueryOpts) =>
  useQ([...REPAIRS_KEY, status ?? "all", page, pageSize], () => repairsApi.list(status, page, pageSize), (r) => r.data, opts);

export const useCreateRepairJob = mutation((d: object) => repairsApi.create(d), [[...REPAIRS_KEY]]);
export const useUpdateRepairJob = mutation(({ id, data }: { id: string; data: object }) => repairsApi.update(id, data), [[...REPAIRS_KEY]]);
export const useDeleteRepairJob = mutation((id: string) => repairsApi.delete(id), [[...REPAIRS_KEY]]);

// ── Batches ────────────────────────────────────────────────────────────────────────────────────

const BATCHES_KEY = ["inventory", "batches"] as const;

export const useBatches = (productId?: string, expiringInDays?: number, page = 1, pageSize = 100, opts?: QueryOpts, period?: PeriodRange) =>
  useQ([...BATCHES_KEY, productId ?? "all", expiringInDays ?? "all", page, pageSize, periodKey(period)], () => batchesApi.list(productId, expiringInDays, page, pageSize, period), (r) => r.data, opts);

export const useCreateBatch = mutation((d: object) => batchesApi.create(d), [[...BATCHES_KEY]]);
export const useUpdateBatch = mutation(({ id, data }: { id: string; data: object }) => batchesApi.update(id, data), [[...BATCHES_KEY]]);
export const useDeleteBatch = mutation((id: string) => batchesApi.delete(id), [[...BATCHES_KEY]]);
export const useVoidBatch = mutation(({ id, reason }: { id: string; reason: string }) => batchesApi.void(id, reason), [[...BATCHES_KEY], ["manufacturing", "quality"]]);

// ── Serials ───────────────────────────────────────────────────────────────────────────────────

const SERIALS_KEY = ["inventory", "serials"] as const;

export const useSerials = (page = 1, pageSize = 100, productId?: string, status?: string, opts?: QueryOpts) =>
  useQ([...SERIALS_KEY, page, pageSize, productId ?? "all", status ?? "all"], () => serialsApi.list(page, pageSize, productId, status), (r) => r.data, opts);

export const useCreateSerials = mutation((items: object[]) => serialsApi.bulkCreate(items), [[...SERIALS_KEY]]);
export const useDeleteSerial = mutation((id: string) => serialsApi.delete(id), [[...SERIALS_KEY]]);

// ── Transfers ─────────────────────────────────────────────────────────────────

const TRANSFERS_KEY = ["inventory", "transfers"] as const;
const BRANCHES_KEY = ["inventory", "branches"] as const;

export const useTransferDestinations = (opts?: QueryOpts) =>
  useQ([...TRANSFERS_KEY, "destinations"], () => transfersApi.destinations(), (r) => r.data, opts);

export const useTransfers = (page = 1, pageSize = 100, status?: string, opts?: QueryOpts, period?: PeriodRange) =>
  useQ([...TRANSFERS_KEY, page, pageSize, status ?? "all", periodKey(period)], () => transfersApi.list(page, pageSize, status, period), (r) => r.data, opts);

/** One named branch's figures (a branch report page), whatever the workspace branch is; the server checks access. */
export const useBranchProfit = (branchId: string, from: string, to: string, opts?: QueryOpts, sections = "profit") =>
  useQ(["reports", "branch-dashboard", sections, branchId, from, to], () => reportsApi.branchDashboard(from, to, { branch: branchId, sections }), (r) => r.data, opts);

/** The Overview's two requests, keyed by period and branch (reset on a branch switch like every report). */
export const useOverview = (from: string, to: string, branch: string | null) =>
  useQ(["reports", "overview", from, to, branch ?? "all"], () => reportsApi.overview(from, to, branch), (r) => r.data);
export const useMoneyPosition = (branch: string | null) =>
  useQ(["reports", "money-position", branch ?? "all"], () => reportsApi.moneyPosition(branch), (r) => r.data);
export const usePerformance = (q: PerformanceQuery, opts?: QueryOpts) =>
  useQ(["reports", "performance", q.from ?? "", q.to ?? "", q.branch ?? "", q.compare, q.compareFrom ?? "", q.compareTo ?? ""], () => reportsApi.performance(q), (r) => r.data, opts);

export const useSalespeopleReport = (q: { from?: string; to?: string; branch?: string }, f: SalespersonFilters = {}, source: "reports" | "sales" = "reports") =>
  useQ(["reports", "salespeople", source, q.from ?? "", q.to ?? "", q.branch ?? "", f], () => source === "sales" ? reportsApi.salesTeamPerformance(q, f) : reportsApi.salespeople(q, f), (r) => r.data);

export const useSalesBreakdown = (q: { from?: string; to?: string; branch?: string }, dimension: SalesDimension) =>
  useQ(["reports", "sales", dimension, q.from ?? "", q.to ?? "", q.branch ?? ""], () => reportsApi.salesBreakdown(q, dimension), (r) => r.data);
export const useOperationsReport = (q: { from?: string; to?: string; branch?: string }) =>
  useQ(["reports", "operations", q.from ?? "", q.to ?? "", q.branch ?? ""], () => reportsApi.operations(q), (r) => r.data);
export const useFinancialBreakdown = (q: { from?: string; to?: string; branch?: string }, opts?: QueryOpts) =>
  useQ(["reports", "financial", q.from ?? "", q.to ?? "", q.branch ?? ""], () => reportsApi.financial(q), (r) => r.data, opts);

const APPROVALS = ["approvals"] as const;
export const useApprovals = (page: number, filters: { status?: ApprovalStatus; kind?: string; mine?: boolean }) =>
  useQ([...APPROVALS, "list", page, filters], () => approvalsApi.list(page, filters), (r) => r.data);
export const useApprovalSummary = (opts?: QueryOpts) => useQ([...APPROVALS, "summary"], () => approvalsApi.summary(), (r) => r.data, { refetchInterval: 60000, ...opts });
export const useDecideApproval = mutation(({ id, approve, note }: { id: string; approve: boolean; note?: string }) => (approve ? approvalsApi.approve(id, note) : approvalsApi.reject(id, note ?? "")), [[...APPROVALS], [...PRODUCTS]]);
export const useCancelApproval = mutation((id: string) => approvalsApi.cancel(id), [[...APPROVALS]]);
export const useCreateApproval = mutation((d: NewApproval) => approvalsApi.create(d), [[...APPROVALS]]);

export const useMyBranches = (opts?: QueryOpts) =>
  useQ([...BRANCHES_KEY], () => branchesApi.list(), (r) => r.data, opts);

export const useWorkspaceBranches = (page: number, opts?: QueryOpts) =>
  useQ([...BRANCHES_KEY, "workspace", page], () => branchesApi.list(page), (r) => r.data, { ...opts, placeholderData: undefined });

export const useMyBranch = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...BRANCHES_KEY, id], () => branchesApi.get(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });

export const useMyBranchStats = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...BRANCHES_KEY, id, "stats"], () => branchesApi.stats(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });

export const useCreateMyBranch = mutation((d: object) => branchesApi.create(d), [[...BRANCHES_KEY]]);
export const useUpdateMyBranch = mutation(({ id, data }: { id: string; data: object }) => branchesApi.update(id, data), [[...BRANCHES_KEY]]);
export const useDeleteMyBranch = mutation((id: string) => branchesApi.delete(id), [[...BRANCHES_KEY]]);
// Branch workspace: they sit under the branches key, so every branch mutation (edit, create, delete, make main) refreshes them.
export const useBranchOverview = (f: BranchFilters, opts?: QueryOpts) => useQ([...BRANCHES_KEY, "overview", f], () => branchWorkspaceApi.overview(f), (r) => r.data, opts);
export const useBranchSales = (id: string | undefined, from: string | undefined, to: string | undefined, opts?: QueryOpts) =>
  useQ([...BRANCHES_KEY, id, "sales", from ?? "", to ?? ""], () => branchWorkspaceApi.sales(id!, from, to), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });
export const useBranchActivity = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...BRANCHES_KEY, id, "activity"], () => branchWorkspaceApi.activity(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });
export const useSetMainBranch = mutation((id: string) => branchesApi.setMain(id), [[...BRANCHES_KEY]]);

export const useCreateTransfer = mutation((d: object) => transfersApi.create(d), [[...TRANSFERS_KEY]]);
// Dispatching or receiving moves stock: every view of where stock is refreshes too.
export const useUpdateTransfer = mutation(({ id, data }: { id: string; data: object }) => transfersApi.update(id, data),
  [[...TRANSFERS_KEY], ["inventory", "warehouses"], ["inventory", "stock-by-warehouse"], ["inventory", "movements"], ["inventory", "products"], ["inventory", "branches"]]);
export const useDeleteTransfer = mutation((id: string) => transfersApi.delete(id), [[...TRANSFERS_KEY]]);

// ── Warranty ──────────────────────────────────────────────────────────────────

const WARRANTY_KEY = ["inventory", "warranty"] as const;

export const useWarrantyClaims = (page = 1, pageSize = 100, status?: string, opts?: QueryOpts) =>
  useQ([...WARRANTY_KEY, page, pageSize, status ?? "all"], () => warrantyApi.list(page, pageSize, status), (r) => r.data, opts);

export const useCreateWarrantyClaim = mutation((d: object) => warrantyApi.create(d), [[...WARRANTY_KEY]]);
export const useUpdateWarrantyClaim = mutation(({ id, data }: { id: string; data: object }) => warrantyApi.update(id, data), [[...WARRANTY_KEY]]);

// ── Manufacturing ─────────────────────────────────────────────────────────────

const PRODUCTION_KEY = ["manufacturing", "orders"] as const;

export const useProductionOrders = (page = 1, pageSize = 100, opts?: QueryOpts) =>
  useQ([...PRODUCTION_KEY, page, pageSize], () => manufacturingApi.listProductionOrders(page, pageSize), (r) => r.data, opts);

export const useCreateProductionOrder = mutation((d: object) => manufacturingApi.createProductionOrder(d), [[...PRODUCTION_KEY], [...PRODUCTS], [...VALUATION]]);
export const useCompleteProductionOrder = mutation(({ id, data }: { id: string; data: ProductionCompletion }) => manufacturingApi.completeProductionOrder(id, data),
  [[...PRODUCTION_KEY], [...PRODUCTS], [...VALUATION], ["manufacturing", "quality"]]);
export const useProductionOrderAction = mutation(({ id, action, reason }: { id: string; action: WorkOrderAction; reason?: string }) =>
  manufacturingApi.productionOrderAction(id, action, reason), [[...PRODUCTION_KEY], [...PRODUCTS]]);

const QUALITY_KEY = ["manufacturing", "quality"] as const;
export const useQualityBatches = (page = 1, pageSize = 100, status?: string, opts?: QueryOpts) =>
  useQ([...QUALITY_KEY, "batches", page, pageSize, status ?? ""], () => manufacturingApi.listQualityBatches(page, pageSize, status), (r) => r.data, opts);
export const useQualityBatch = (id: string | null, opts?: QueryOpts) =>
  useQ([...QUALITY_KEY, "batch", id ?? ""], () => manufacturingApi.getQualityBatch(id as string), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });
export const useRecordQualityCheck = mutation(({ id, data }: { id: string; data: object }) => manufacturingApi.recordQualityCheck(id, data), [[...QUALITY_KEY]]);
export const useBatchAction = mutation(({ id, action, data }: { id: string; action: "release" | "hold" | "reject" | "rework"; data: object }) =>
  manufacturingApi.batchAction(id, action, data), [[...QUALITY_KEY], [...PRODUCTS], [...VALUATION]]);
export const useDeleteProductionOrder = mutation((id: string) => manufacturingApi.deleteProductionOrder(id), [[...PRODUCTION_KEY]]);
const SEGREGATION_KEY = ["manufacturing", "segregation"] as const;
export const useSegregationPolicy = (opts?: QueryOpts) => useQ([...SEGREGATION_KEY], () => manufacturingApi.getSegregation(), (r) => r.data, opts);
export const useSetSegregationPolicy = mutation((data: Parameters<typeof manufacturingApi.setSegregation>[0]) => manufacturingApi.setSegregation(data), [[...SEGREGATION_KEY]]);

const BOMS_KEY = ["manufacturing", "boms"] as const;

export const useBoms = (page = 1, pageSize = 100, filters?: BomFilters, opts?: QueryOpts) =>
  useQ([...BOMS_KEY, page, pageSize, JSON.stringify(filters ?? {})], () => manufacturingApi.listBoms(page, pageSize, filters), (r) => r.data, opts);

export const useCreateBom = mutation((d: object) => manufacturingApi.createBom(d), [[...BOMS_KEY]]);
export const useUpdateBom = mutation(({ id, data }: { id: string; data: object }) => manufacturingApi.updateBom(id, data), [[...BOMS_KEY]]);
export const useApproveBom = mutation((id: string) => manufacturingApi.approveBom(id), [[...BOMS_KEY]]);
export const useDeleteBom = mutation((id: string) => manufacturingApi.deleteBom(id), [[...BOMS_KEY]]);

export const useBomCost = (id: string | null, quantity = 1, opts?: QueryOpts) =>
  useQ([...BOMS_KEY, "cost", id, quantity], () => manufacturingApi.getBomCost(id as string, quantity), (r) => r.data, { enabled: !!id, ...opts });

// ── Newer manufacturing workflows (each needs its switch in Manufacturing › Settings; the server enforces it) ──
const MFG_SETTINGS_KEY = ["manufacturing", "settings"] as const;
const MFG_PLAN_KEY = ["manufacturing", "plan"] as const;  // dashboard, reports, MRP, schedule, reservations, rates, work centres
const MFG_INVALIDATE: (unknown[])[] = [[...PRODUCTION_KEY], [...QUALITY_KEY], [...MFG_PLAN_KEY], ["inventory"], ["accounting"]];

export const useMfgSettings = (opts?: QueryOpts) =>
  useQ([...MFG_SETTINGS_KEY], () => manufacturingApi.getSettings(), (r) => r.data, { staleTime: 30_000, ...opts });
export const useMfgTermsQuery = (opts?: QueryOpts) =>
  useQ([...MFG_SETTINGS_KEY, "terms"], () => manufacturingApi.getTerms(), (r) => r.data, { staleTime: 5 * 60_000, ...opts });
export const useUpdateMfgSettings = mutation((d: Parameters<typeof manufacturingApi.updateSettings>[0]) => manufacturingApi.updateSettings(d),
  [[...MFG_SETTINGS_KEY], [...ENTITLEMENTS]]);
export const useMfgDashboard = (filters: MfgFilters = {}, opts?: QueryOpts) =>
  useQ([...MFG_PLAN_KEY, "dashboard", JSON.stringify(filters)], () => manufacturingApi.getDashboard(filters), (r) => r.data, opts);
export const useMfgReport = (kind: MfgReport, page = 1, pageSize = 50, filters: MfgFilters = {}, opts?: QueryOpts) =>
  useQ([...MFG_PLAN_KEY, "report", kind, page, pageSize, JSON.stringify(filters)], () => manufacturingApi.getReport(kind, page, pageSize, filters), (r) => r.data, opts);
export const usePauseOrder = mutation(({ id, reason }: { id: string; reason: string }) => manufacturingApi.pauseOrder(id, reason), [[...PRODUCTION_KEY], [...MFG_PLAN_KEY]]);
export const useResumeOrder = mutation((id: string) => manufacturingApi.resumeOrder(id), [[...PRODUCTION_KEY], [...MFG_PLAN_KEY]]);
export const useCopyBom = mutation(({ id, data }: { id: string; data?: { product_id?: string | null; name?: string | null } }) => manufacturingApi.copyBom(id, data),
  [[...BOMS_KEY]]);
export const useSetBomActive = mutation(({ id, active }: { id: string; active: boolean }) => manufacturingApi.setBomActive(id, active), [[...BOMS_KEY]]);
export const useMfgOverview = (filters: MfgFilters = {}, opts?: QueryOpts) =>
  useQ([...MFG_PLAN_KEY, "overview", JSON.stringify(filters)], () => manufacturingApi.getOverview(filters), (r) => r.data, { staleTime: 30_000, ...opts });
export const useOrderPreview = (data: { product_id: string; quantity: number; bom_id?: string | null; production_warehouse_id?: string | null } | null, opts?: QueryOpts) =>
  useQ([...PRODUCTION_KEY, "preview", JSON.stringify(data)], () => manufacturingApi.previewOrder(data!), (r) => r.data, { enabled: !!data?.product_id && (data?.quantity ?? 0) > 0, ...opts });
export const useOrderActivity = (id: string | null, opts?: QueryOpts) =>
  useQ([...PRODUCTION_KEY, "activity", id], () => manufacturingApi.orderActivity(id as string), (r) => r.data, { enabled: !!id, ...opts });
export const useOrderBatches = (id: string | null, opts?: QueryOpts) =>
  useQ([...PRODUCTION_KEY, "batches", id], () => manufacturingApi.orderBatches(id as string), (r) => r.data, { enabled: !!id, ...opts });
export const useDemand = (opts?: QueryOpts) => useQ([...MFG_PLAN_KEY, "demand"], () => manufacturingApi.getDemand(), (r) => r.data, opts);
export const usePlans = (page = 1, pageSize = 50, status?: string, opts?: QueryOpts) =>
  useQ([...MFG_PLAN_KEY, "plans", page, pageSize, status], () => manufacturingApi.listPlans(page, pageSize, status), (r) => r.data, opts);
export const useSavePlan = mutation(({ id, data }: { id?: string; data: Parameters<typeof manufacturingApi.savePlan>[0] }) => manufacturingApi.savePlan(data, id),
  [[...MFG_PLAN_KEY]]);
export const usePlanCheck = (id: string | null, opts?: QueryOpts) =>
  useQ([...MFG_PLAN_KEY, "plan-check", id], () => manufacturingApi.checkPlan(id as string), (r) => r.data, { enabled: !!id, ...opts });
export const usePlanAction = mutation(({ id, action, reason }: { id: string; action: "approve" | "generate" | "cancel"; reason?: string }) =>
  manufacturingApi.planAction(id, action, reason), [[...MFG_PLAN_KEY], [...PRODUCTION_KEY]]);
export const useWip = (opts?: QueryOpts) => useQ([...MFG_PLAN_KEY, "wip"], () => manufacturingApi.getWip(), (r) => r.data, opts);
export const useQualitySummary = (opts?: QueryOpts) => useQ([...QUALITY_KEY, "summary"], () => manufacturingApi.getQualitySummary(), (r) => r.data, opts);
export const useProductionRuns = (id: string | null, opts?: QueryOpts) =>
  useQ([...PRODUCTION_KEY, "runs", id], () => manufacturingApi.getRuns(id as string), (r) => r.data, { enabled: !!id, ...opts });
export const useRecordOutput = mutation(({ id, data }: { id: string; data: OutputRun }) => manufacturingApi.recordOutput(id, data), MFG_INVALIDATE);
export const useFinishOrder = mutation(({ id, cancelReason }: { id: string; cancelReason?: string | null }) => manufacturingApi.finishOrder(id, cancelReason),
  MFG_INVALIDATE);
export const useIssueMaterials = mutation(({ id, lines, note }: { id: string; lines: { item_id: string; quantity: number }[]; note?: string | null }) =>
  manufacturingApi.issueMaterials(id, lines, note), MFG_INVALIDATE);
export const useReturnMaterials = mutation(({ id, lines }: { id: string; lines: { item_id: string; quantity: number; condition: "good" | "damaged"; reason?: string | null }[] }) =>
  manufacturingApi.returnMaterials(id, lines), MFG_INVALIDATE);
export const useReservations = (page = 1, pageSize = 50, opts?: QueryOpts) =>
  useQ([...MFG_PLAN_KEY, "reservations", page, pageSize], () => manufacturingApi.listReservations(page, pageSize), (r) => r.data, opts);
export const useReleaseReservations = mutation(({ orderId, reason }: { orderId: string; reason: string }) => manufacturingApi.releaseReservations(orderId, reason),
  MFG_INVALIDATE);
export const useCostRates = (opts?: QueryOpts) => useQ([...MFG_PLAN_KEY, "rates"], () => manufacturingApi.listCostRates(), (r) => r.data, opts);
export const useSaveCostRate = mutation(({ id, data }: { id?: string; data: Parameters<typeof manufacturingApi.saveCostRate>[0] }) =>
  manufacturingApi.saveCostRate(data, id), [[...MFG_PLAN_KEY]]);
export const useMrp = (horizonDays = 30, opts?: QueryOpts) =>
  useQ([...MFG_PLAN_KEY, "mrp", horizonDays], () => manufacturingApi.getMrp(horizonDays), (r) => r.data, opts);
export const useRaiseRequisitions = mutation((lines: { product_id: string; quantity: number }[]) => manufacturingApi.raiseRequisitions(lines),
  [[...MFG_PLAN_KEY], ["procurement"], ["requisitions"]]);
export const useWorkCentres = (activeOnly = false, opts?: QueryOpts) =>
  useQ([...MFG_PLAN_KEY, "centres", activeOnly], () => manufacturingApi.listWorkCentres(activeOnly), (r) => r.data, opts);
export const useSaveWorkCentre = mutation(({ id, data }: { id?: string; data: object }) => manufacturingApi.saveWorkCentre(data, id), [[...MFG_PLAN_KEY]]);
export const useAddDowntime = mutation(({ centreId, data }: { centreId: string; data: Parameters<typeof manufacturingApi.addDowntime>[1] }) =>
  manufacturingApi.addDowntime(centreId, data), [[...MFG_PLAN_KEY]]);
export const useRemoveDowntime = mutation((id: string) => manufacturingApi.removeDowntime(id), [[...MFG_PLAN_KEY]]);
export const useSchedule = (start: string, end: string, opts?: QueryOpts) =>
  useQ([...MFG_PLAN_KEY, "schedule", start, end], () => manufacturingApi.getSchedule(start, end), (r) => r.data, opts);
export const useScheduleOrder = mutation(({ id, data }: { id: string; data: Parameters<typeof manufacturingApi.scheduleOrder>[1] }) =>
  manufacturingApi.scheduleOrder(id, data), [[...MFG_PLAN_KEY], [...PRODUCTION_KEY]]);
export const useUnscheduleOrder = mutation((id: string) => manufacturingApi.unscheduleOrder(id), [[...MFG_PLAN_KEY], [...PRODUCTION_KEY]]);
export const useStages = (orderId: string | null, opts?: QueryOpts) =>
  useQ([...PRODUCTION_KEY, "stages", orderId], () => manufacturingApi.getStages(orderId as string), (r) => r.data, { enabled: !!orderId, ...opts });
export const useStageAction = mutation(({ stageId, action, data }: { stageId: string; action: "start" | "finish" | "skip"; data?: object }) =>
  manufacturingApi.stageAction(stageId, action, data), [[...PRODUCTION_KEY], [...MFG_PLAN_KEY]]);
export const useCreateReworkOrder = mutation(({ batchId, data }: { batchId: string; data: Parameters<typeof manufacturingApi.createReworkOrder>[1] }) =>
  manufacturingApi.createReworkOrder(batchId, data), [[...PRODUCTION_KEY], [...QUALITY_KEY]]);

const SKU_PROFILES_KEY = ["manufacturing", "sku-profiles"] as const;

export const useSkuProfiles = (page = 1, pageSize = 100, isActive?: boolean, opts?: QueryOpts) =>
  useQ([...SKU_PROFILES_KEY, page, pageSize, isActive ?? "all"], () => manufacturingApi.listSkuProfiles(page, pageSize, isActive), (r) => r.data, opts);

export const useCreateSkuProfile = mutation((d: object) => manufacturingApi.createSkuProfile(d), [[...SKU_PROFILES_KEY]]);
export const useUpdateSkuProfile = mutation(({ id, data }: { id: string; data: object }) => manufacturingApi.updateSkuProfile(id, data), [[...SKU_PROFILES_KEY]]);
export const useDeleteSkuProfile = mutation((id: string) => manufacturingApi.deleteSkuProfile(id), [[...SKU_PROFILES_KEY]]);

const SOURCES_KEY = ["manufacturing", "water-sources"] as const;

export const useSupplySources = (page = 1, pageSize = 100, status?: string, opts?: QueryOpts) =>
  useQ([...SOURCES_KEY, page, pageSize, status ?? "all"], () => manufacturingApi.listSupplySources(page, pageSize, status), (r) => r.data, opts);

export const useCreateSupplySource = mutation((d: object) => manufacturingApi.createSupplySource(d), [[...SOURCES_KEY]]);
export const useUpdateSupplySource = mutation(({ id, data }: { id: string; data: object }) => manufacturingApi.updateSupplySource(id, data), [[...SOURCES_KEY]]);
export const useDeleteSupplySource = mutation((id: string) => manufacturingApi.deleteSupplySource(id), [[...SOURCES_KEY]]);

const MFG_RESOURCE_METERS_KEY = ["manufacturing", "water-meters"] as const;

export const useMeters = (page = 1, pageSize = 100, waterSourceId?: string, opts?: QueryOpts) =>
  useQ([...MFG_RESOURCE_METERS_KEY, page, pageSize, waterSourceId ?? "all"], () => manufacturingApi.listMeters(page, pageSize, waterSourceId), (r) => r.data, opts);

export const useCreateMeter = mutation((d: object) => manufacturingApi.createMeter(d), [[...MFG_RESOURCE_METERS_KEY]]);
export const useUpdateMeter = mutation(({ id, data }: { id: string; data: object }) => manufacturingApi.updateMeter(id, data), [[...MFG_RESOURCE_METERS_KEY]]);
export const useDeleteMeter = mutation((id: string) => manufacturingApi.deleteMeter(id), [[...MFG_RESOURCE_METERS_KEY]]);

const METER_READINGS_KEY = ["manufacturing", "meter-readings"] as const;

export const useMeterReadings = (page = 1, pageSize = 100, meterId?: string, status?: string, opts?: QueryOpts) =>
  useQ([...METER_READINGS_KEY, page, pageSize, meterId ?? "all", status ?? "all"], () => manufacturingApi.listMeterReadings(page, pageSize, meterId, status), (r) => r.data, opts);

export const useCreateMeterReading = mutation(({ meterId, data }: { meterId: string; data: object }) => manufacturingApi.createMeterReading(meterId, data), [[...METER_READINGS_KEY], [...MFG_RESOURCE_METERS_KEY]]);
export const useReviewMeterReading = mutation(({ id, data }: { id: string; data: object }) => manufacturingApi.reviewMeterReading(id, data), [[...METER_READINGS_KEY]]);

const MFG_RESOURCE_INTAKES_KEY = ["manufacturing", "water-intakes"] as const;

export const useMaterialIntakes = (page = 1, pageSize = 100, waterSourceId?: string, opts?: QueryOpts) =>
  useQ([...MFG_RESOURCE_INTAKES_KEY, page, pageSize, waterSourceId ?? "all"], () => manufacturingApi.listMaterialIntakes(page, pageSize, waterSourceId), (r) => r.data, opts);

export const useCreateMaterialIntake = mutation((d: object) => manufacturingApi.createMaterialIntake(d), [[...MFG_RESOURCE_INTAKES_KEY]]);

const USAGE_KEY = ["manufacturing", "water-balance"] as const;

export const useUsageEntries = (page = 1, pageSize = 100, category?: string, periodStart?: string, periodEnd?: string, opts?: QueryOpts) =>
  useQ([...USAGE_KEY, page, pageSize, category ?? "all", periodStart ?? "", periodEnd ?? ""], () => manufacturingApi.listUsage(page, pageSize, category, periodStart, periodEnd), (r) => r.data, opts);

export const useCreateUsageEntry = mutation((d: object) => manufacturingApi.createUsage(d), [[...USAGE_KEY]]);

export const useUsageSummary = (periodStart: string, periodEnd: string, resource = "water", opts?: QueryOpts) =>
  useQ([...USAGE_KEY, "summary", periodStart, periodEnd, resource], () => manufacturingApi.usageSummary(periodStart, periodEnd, resource), (r) => r.data, { ...opts, enabled: !!periodStart && !!periodEnd && (opts?.enabled ?? true) });

// ── Users & roles (tenant company access) ───────────────────────────────────

const USERS = ["users"] as const;
const MY_PROFILE = ["users", "me"] as const;

export interface UserQuery extends UserListFilters {
  page?: number;
  pageSize?: number;
}

export const useCompanyUsers = ({ page = 1, pageSize = 20, search, isActive, roleId }: UserQuery = {}, opts?: QueryOpts) =>
  useQ(
    [...USERS, "list", page, pageSize, search ?? "", isActive === undefined ? "any" : isActive, roleId ?? "any"],
    () => usersApi.list(page, pageSize, { search, isActive, roleId }),
    (r) => r.data,
    opts,
  );

export const useCompanyUser = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...USERS, "detail", id], () => usersApi.get(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });

/** The signed-in user's own record — never permission-gated on the backend. */
export const useMyProfile = (opts?: QueryOpts) =>
  useQ([...MY_PROFILE], () => usersApi.me(), (r) => r.data, opts);

/** Self-service profile edit — its own endpoint so it works for members who
 *  lack the `users:update` permission an admin edit requires. */
export const useUpdateMyProfile = mutation(
  (data: Pick<UserUpdatePayload, "full_name" | "phone">) => usersApi.updateMe(data),
  [[...MY_PROFILE]],
);

/** Audit trail for one user: their own actions plus admin actions on their
 *  account. Only fetched once the profile drawer opens on the Activity tab. */
export const useCompanyUserActivity = (id: string | undefined, page = 1, pageSize = 20, opts?: QueryOpts) =>
  useQ(
    [...USERS, "activity", id, page, pageSize],
    () => usersApi.activity(id!, page, pageSize),
    (r) => r.data,
    { ...opts, enabled: !!id && (opts?.enabled ?? true) },
  );

// Every user mutation invalidates the list and the per-user keys, since a
// rename/role/status change is visible in both.
const USER_INVALIDATIONS = [[...USERS], [...MY_PROFILE]];

export const useCreateCompanyUser = mutation((d: UserCreatePayload) => usersApi.create(d), USER_INVALIDATIONS);
export const useUpdateCompanyUser = mutation(({ id, data }: { id: string; data: UserUpdatePayload }) => usersApi.update(id, data), USER_INVALIDATIONS);
export const useActivateCompanyUser = mutation((id: string) => usersApi.activate(id), USER_INVALIDATIONS);
export const useDeactivateCompanyUser = mutation((id: string) => usersApi.deactivate(id), USER_INVALIDATIONS);
export const useDeleteCompanyUser = mutation((id: string) => usersApi.remove(id), USER_INVALIDATIONS);
export const useResetCompanyUserPassword = mutation(({ id, sendEmail, password }: { id: string; sendEmail?: boolean; password?: string }) => usersApi.resetPassword(id, sendEmail ?? true, password), USER_INVALIDATIONS);

// ── Services (appointments/walk-ins/catalog/staff commissions) ─────────────

const SERVICE_CATEGORIES = ["services", "categories"] as const;
const SERVICES = ["services", "catalog"] as const;
const EMPLOYEE_SERVICES = ["services", "staff-commissions"] as const;

export const useServiceCategories = (page = 1, pageSize = 100, opts?: QueryOpts) =>
  useQ([...SERVICE_CATEGORIES, page, pageSize], () => serviceCategoriesApi.list(page, pageSize), (r) => r.data, opts);

export const useCreateServiceCategory = mutation((d: object) => serviceCategoriesApi.create(d), [[...SERVICE_CATEGORIES]]);
export const useUpdateServiceCategory = mutation(({ id, data }: { id: string; data: object }) => serviceCategoriesApi.update(id, data), [[...SERVICE_CATEGORIES]]);
export const useDeleteServiceCategory = mutation((id: string) => serviceCategoriesApi.delete(id), [[...SERVICE_CATEGORIES]]);

export const useServices = (page = 1, pageSize = 20, search?: string, categoryId?: string, isActive?: boolean, opts?: QueryOpts) =>
  useQ([...SERVICES, page, pageSize, search ?? "", categoryId ?? "all", isActive ?? "any"], () => servicesApi.list(page, pageSize, search, categoryId, isActive), (r) => r.data, opts);

export const useAllServices = (opts?: QueryOpts) =>
  useQ([...SERVICES, "all"], () => servicesApi.listAll(), (r) => r.data, opts);

export const useCreateService = mutation((d: object) => servicesApi.create(d), [[...SERVICES]]);
export const useUpdateService = mutation(({ id, data }: { id: string; data: object }) => servicesApi.update(id, data), [[...SERVICES]]);
export const useDeleteService = mutation((id: string) => servicesApi.delete(id), [[...SERVICES]]);

export const useServiceTemplates = (opts?: QueryOpts) =>
  useQ([...SERVICES, "templates"], () => servicesApi.templates(), (r) => r.data, opts);

export const useImportServices = mutation(
  (items: Parameters<typeof servicesApi.import>[0]) => servicesApi.import(items),
  [[...SERVICES], [...SERVICE_CATEGORIES]],
);

export const useEmployeeServices = (opts?: QueryOpts) =>
  useQ([...EMPLOYEE_SERVICES], () => employeeServicesApi.list(), (r) => r.data, opts);

export const useEmployeeServicesForEmployee = (employeeId: string | undefined, opts?: QueryOpts) =>
  useQ([...EMPLOYEE_SERVICES, "employee", employeeId], () => employeeServicesApi.listForEmployee(employeeId!), (r) => r.data, { ...opts, enabled: !!employeeId && (opts?.enabled ?? true) });

export const useCreateEmployeeService = mutation((d: object) => employeeServicesApi.create(d), [[...EMPLOYEE_SERVICES]]);
export const useUpdateEmployeeService = mutation(({ id, data }: { id: string; data: object }) => employeeServicesApi.update(id, data), [[...EMPLOYEE_SERVICES]]);
export const useDeleteEmployeeService = mutation((id: string) => employeeServicesApi.delete(id), [[...EMPLOYEE_SERVICES]]);

const APPOINTMENTS = ["services", "appointments"] as const;
const QUEUE = ["services", "queue"] as const;

type AppointmentFilters = Parameters<typeof appointmentsApi.list>[2];

export const useAppointments = (page = 1, pageSize = 20, filters?: AppointmentFilters, opts?: QueryOpts) =>
  useQ([...APPOINTMENTS, page, pageSize, JSON.stringify(filters ?? {})], () => appointmentsApi.list(page, pageSize, filters), (r) => r.data, opts);

export const useAppointment = (id: string | undefined, opts?: QueryOpts) =>
  useQ([...APPOINTMENTS, id], () => appointmentsApi.get(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });

export const useCreateAppointment = mutation((d: object) => appointmentsApi.create(d), [[...APPOINTMENTS], [...QUEUE]]);
export const useUpdateAppointment = mutation(({ id, data }: { id: string; data: object }) => appointmentsApi.update(id, data), [[...APPOINTMENTS]]);
export const useDeleteAppointment = mutation((id: string) => appointmentsApi.delete(id), [[...APPOINTMENTS]]);

export const useQueue = (status?: string, opts?: QueryOpts) =>
  useQ([...QUEUE, status ?? "all"], () => queueApi.list(status), (r) => r.data, opts);

export const useCreateQueueEntry = mutation((d: object) => queueApi.create(d), [[...QUEUE]]);
export const useUpdateQueueEntry = mutation(({ id, data }: { id: string; data: object }) => queueApi.update(id, data), [[...QUEUE]]);
export const useDeleteQueueEntry = mutation((id: string) => queueApi.delete(id), [[...QUEUE]]);

// ── Re-export the response types for convenience ────────────────────────────

export type {
  ApiProduct, ApiVariant, ApiVariantListItem, ApiCategory, ApiBrand, ApiUnit, ApiSupplier,
  InventoryValuationReport,
  ApiCustomer, ApiDeal, ApiOrder, ApiOrderPayment, ApiReturn, ApiTarget,
  ReceivablesSummary,
  TrialBalance, IncomeStatement, BalanceSheet, CashFlowStatement, GeneralLedger,
  AccountingAccount, AccountingExpense, AccountingTransaction,
  ApiDepartment, ApiDepartmentTemplate, ApiDepartmentTemplates, ApiDepartmentImportResult,
  ApiEmployee, ApiAttendance, ApiLeave, ApiPayroll, ApiApplicant,
  AdminTenant, AdminTenantUsage, AdminTenantStats, AdminPlatformStats, AdminTenantAnalytics, AdminFeatureUsage, AdminUsageBreakdown, AdminUser,
  AdminUserRow, AdminDepartment, AdminRole, AdminBranch, AdminUserFilters,
  AnalyticsOverview, AnalyticsMetric, AnalyticsGrowth, PlatformStatus, RecentTenant,
  InsightDimension, InsightBlock, AnalyticsGroupBy, AnalyticsFilters, AnalyticsQuery, FilterOptions,
  PurchaseOrder, PurchaseItem, PurchaseItemInput, PurchaseCreateInput,
  Requisition, RequisitionCreateInput, PurchaseReturn, PurchaseReturnCreateInput,
  RepairJob, InventoryBatch, ApiSerial, ApiStockTransfer, ApiWarrantyClaim, ApiProductionOrder,
  ApiUser, ApiAuditLog,
};
export type {
  ApiServiceCategory, ApiService, ApiEmployeeService, ApiAppointment, ApiAppointmentService, ApiQueueEntry,
  ApiServiceTemplateItem, ApiServiceTemplateGroup, ApiServiceTemplate, ApiServiceTemplates, ApiServiceImportResult,
} from "./services";


// Authoritative platform subscription billing (separate from ERP sales invoices).
import { createBillingApi, type BillingKind, type BillingFilters, type ChangePlanInput, type SubscriptionActionInput, type BillingPlan, type BillingSettings } from "./billing";
export const billingApi = createBillingApi("/tenants/billing");
const BILLING = ["platform-billing"];
export const useBillingRecords = <K extends BillingKind>(kind: K, filters: BillingFilters, enabled = true) => useQ([...BILLING, kind, filters], () => billingApi.records(kind, filters), r => r.data, { enabled });
export const useBillingOverview = (tenantId?: string) => useQ([...BILLING, "overview", tenantId], () => billingApi.overview(tenantId), r => r.data);
export const useBillingDetail = <K extends BillingKind>(kind: K, id: string) => useQ([...BILLING, kind, id], () => billingApi.detail(kind, id), r => r.data, { enabled: !!id });
export const useBillingMethods = () => useQ([...BILLING, "methods"], () => billingApi.methods(), r => r.data);
export const useBillingPreview = mutation((v: { data: ChangePlanInput; tenantId?: string }) => billingApi.preview(v.data, v.tenantId), []);
export const useBillingConfirm = mutation((v: { quoteId: string; key: string; tenantId?: string }) => billingApi.confirm(v.quoteId, v.key, v.tenantId), [BILLING, ["tenants"]]);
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

// Accounting workspace: every query includes branch scope so a selector change cannot reuse another branch's values.
import { financialApi, type DomainKind, type ReportInput, type AccountInput } from "./financialWorkspace";
const FINANCIAL = ["accounting", "workspace"];
export const useFinancialOverview = (branch?: string | null) => useQ([...FINANCIAL, "overview", branch], financialApi.overview, r => r.data);
export const useFinancialPreferences = () => useQ([...FINANCIAL, "preferences"], financialApi.preferences, r => r.data);
export const useFinancialRecords = (view: DomainKind, page = 1, period?: string, branch?: string | null, enabled = true) => useQ([...FINANCIAL, view, page, period, branch], () => financialApi.records(view, page, period), r => r.data, { enabled });
export const useFinancialAccounts = (page = 1, search = "", type?: string, active?: boolean, cashOnly = false) => useQ([...ACCOUNTS, "workspace", page, search, type, active, cashOnly], () => financialApi.accounts(page, search, type, active, cashOnly), r => r.data);
export const useFinancialReport = (id: string | null, page = 1) => useQ([...FINANCIAL, "snapshot", id, page], () => financialApi.report(id!, page), r => r.data, { enabled: !!id });
export const useFinancialJournal = (id: string | null) => useQ([...FINANCIAL, "journal", id], () => financialApi.journal(id!), r => r.data, { enabled: !!id });
export const useGenerateFinancialReport = mutation((data: ReportInput) => financialApi.generate(data), []);
export const useImportFinancialAccounts = mutation((items: AccountInput[]) => financialApi.importAccounts(items), [[...ACCOUNTS], FINANCIAL]);
export const useCreateCashAccount = mutation((data: { name: string; kind: "cash" | "bank" | "mobile" }) => financialApi.createCashAccount(data), [FINANCIAL, [...ACCOUNTS]]);
export const useFinancialTransfer = mutation((data: Record<string, unknown>) => financialApi.transfer(data), [FINANCIAL, [...REPORTS], [...TRANSACTIONS]]);
export const useFinancialReconcile = mutation((data: Record<string, unknown>) => financialApi.reconcile(data), [FINANCIAL]);
export const useFinancialAsset = mutation((data: Record<string, unknown>) => financialApi.registerAsset(data), [FINANCIAL]);
export const useFinancialAssetAction = mutation(({ id, data }: { id: string; data: Record<string, unknown> }) => financialApi.assetAction(id, data), [FINANCIAL, [...REPORTS], [...TRANSACTIONS]]);
export const useFinancialPayrollPost = mutation(({ id, cashId }: { id: string; cashId: string }) => financialApi.postPayroll(id, cashId), [FINANCIAL, [...REPORTS], [...TRANSACTIONS]]);
export const useFinancialBillTerms = mutation(({ id, dueDate }: { id: string; dueDate: string | null }) => financialApi.billTerms(id, dueDate), [["debts"], FINANCIAL]);
export const useFinancialPeriodLockSave = mutation((v: { date: string | null; reason: string }) => financialApi.savePeriodLock(v.date, v.reason), [FINANCIAL]);
export const useFinancialPreferencesSave = mutation((month: number) => financialApi.savePreferences(month), [FINANCIAL]);
import { sourceApi } from "./financialWorkspace";
export const useFinancialInvoice = (id: string | null) => useQ([...ORDERS, "financial-document", id], () => sourceApi.invoice(id!), r => r.data, { enabled: !!id });
export const useFinancialBill = (id: string | null) => useQ([...FINANCIAL, "bill", id], () => sourceApi.bill(id!), r => r.data, { enabled: !!id });
export const useFinancialBillPayment = mutation(({ id, data }: { id: string; data: object }) => sourceApi.payBill(id, data), [["debts"], FINANCIAL, [...REPORTS], [...TRANSACTIONS]]);
export const useExportFinancialAccounts = mutation(() => financialApi.exportAccounts(), []);

export const useFinancialTaxPayment = mutation((data: object) => financialApi.taxPayment(data), [FINANCIAL]);

export const useFinancialIncome = (page: number, from?: string, to?: string, status?: string, branch?: string | null) => useQ([...FINANCIAL, "income", page, from, to, status, branch], () => financialApi.income(page, from, to, status), r => r.data);

export const useCreateIncomeReceipt = mutation((data: object) => financialApi.createIncome(data), [FINANCIAL, [...TRANSACTIONS], [...REPORTS]]);

export const useCashPosition = (id: string | undefined, branch?: string | null, enabled = true) => useQ([...FINANCIAL, "cash-position", id, branch], () => financialApi.cashPosition(id!), r => r.data, { enabled: !!id && enabled });

// Debt workspace: bounded source-subledger reads; branch belongs in every cache key.
import { debtApi } from "./debts";
import type { CustomerSection, CustomerStatus, CustomerStatusFilter, TaxPreviewInput } from "./sales";
import type { DebtEditInput, DebtFilters, DebtKind, ManualDebtInput } from "@/lib/debts";
import type { DebtPaymentInput } from "@/lib/debts";
import { periodKey, type PeriodRange } from "@/lib/period";
import { reportsApi, type PerformanceQuery, type SalesDimension } from "./reports";
import type { SalespersonFilters } from "./sales";
import { approvalsApi, type ApprovalStatus, type NewApproval } from "./approvals";
export const useDebtOverview = (branch: string | null, enabled = true, tenant?: string | null) => useQ(["debts", tenant, "overview", branch], debtApi.overview, r => r.data, { enabled });
export const useDebtRecords = (kind: DebtKind, filters: DebtFilters, branch: string | null, enabled = true, tenant?: string | null) => useQ(["debts", tenant, kind, filters, branch], () => debtApi.list(kind, filters), r => r.data, { enabled });
export const useDebtDetail = (kind: DebtKind, id: string | null, page: number, branch: string | null, enabled = true, tenant?: string | null) => useQ(["debts", tenant, kind, id, page, branch], () => debtApi.detail(kind, id!, page), r => r.data, { enabled: !!id && enabled, placeholderData: undefined });
export const useDebtPayment = mutation((v: { kind: DebtKind; id: string; data: DebtPaymentInput }) => debtApi.pay(v.kind, v.id, v.data), [["debts"], ["sales", "orders"], ["sales", "customers"], ["procurement"], ["accounting", "workspace"], ["accounting", "reports"], ["accounting", "transactions"], ["accounting", "receivables"]]);
const debtKeys: unknown[][] = [["debts"], ["sales", "orders"], ["sales", "customers"], ["procurement"], ["accounting", "workspace"], ["accounting", "reports"], ["accounting", "transactions"], ["accounting", "receivables"]];
export const useDebtEdit = mutation((v: { kind: DebtKind; id: string; data: DebtEditInput }) => debtApi.edit(v.kind, v.id, v.data), debtKeys);
export const useDebtWriteOff = mutation((v: { kind: DebtKind; id: string; reason: string; amount?: number }) => debtApi.writeOff(v.kind, v.id, v.reason, v.amount), debtKeys);
export const useDebtVoid = mutation((v: { kind: DebtKind; id: string; reason: string }) => debtApi.void(v.kind, v.id, v.reason), debtKeys);
export const useCreateManualDebt = mutation((v: { kind: DebtKind; data: ManualDebtInput }) => debtApi.createManual(v.kind, v.data), debtKeys);
export const useDebtRemind = mutation((v: { ids: string[]; message: string }) => debtApi.remind(v.ids, v.message), [["debts"]]);
export const useSendStatement = mutation((v: { partyId: string; from: string; to: string }) => debtApi.sendStatement(v.partyId, v.from, v.to), [["debts"]]);
export const useDebtStatement = (kind: DebtKind, partyId: string | null, from: string, to: string, branch: string | null, tenant?: string | null) => useQ(["debts", tenant, "statement", kind, partyId, from, to, branch], () => debtApi.statement(kind, partyId!, from, to), r => r.data, { enabled: !!partyId });

export const usePayablePurchases = (page: number, branch: string | null, tenant: string | null | undefined, enabled: boolean) =>
  useQ(["debts", tenant, branch, "draft-purchases", page], () => debtApi.purchases(page), r => r.data, { enabled });
export const useReceivePayable = mutation(({ id, dueDate }: { id: string; dueDate: string }) => debtApi.receive(id, dueDate), [["debts"], ["procurement"], ["inventory"], ["accounting"]]);

// Expense Management reuses accounting expense records and invalidates their legacy readers.
export const useExpenseWorkspace = (filters: ExpenseFilters, page: number, scope: string, enabled = true) => useQ(["expense-workspace", scope, "list", filters, page], () => expenseWorkspaceApi.list(filters, page), r => r.data, { enabled });
export const useExpenseOverview = (filters: ExpenseFilters, scope: string, enabled = true) => useQ(["expense-workspace", scope, "overview", filters], () => expenseWorkspaceApi.overview(filters), r => r.data, { enabled });
export const useExpenseDetail = (id: string | null, page: number, scope: string, enabled = true) => useQ(["expense-workspace", scope, "detail", id, page], () => expenseWorkspaceApi.detail(id!, page), r => r.data, { enabled: !!id && enabled, placeholderData: undefined });
export const useExpenseCategories = (page: number, search: string, scope: string, enabled = true) => useQ(["expense-workspace", scope, "categories", page, search], () => expenseWorkspaceApi.categories(page, search), r => r.data, { enabled });
const EXPENSE_INVALIDATE = [["expense-workspace"], [...EXPENSES], [...REPORTS], [...TRANSACTIONS], ["accounting", "workspace"]];
export const useSaveExpense = mutation(({id, data}: { id?: string; data: ExpenseInput }) => id ? expenseWorkspaceApi.edit(id, data) : expenseWorkspaceApi.create(data), EXPENSE_INVALIDATE);
export const useExpenseAction = mutation(({id, action}: {id: string; action: string}) => expenseWorkspaceApi.action(id, action), EXPENSE_INVALIDATE);
export const useExpenseReclassify = mutation(({id, account_id, reason}: {id: string; account_id: string; reason: string}) => expenseWorkspaceApi.reclassify(id, account_id, reason), EXPENSE_INVALIDATE);
export const useExpensePay = mutation(({id, method}: {id: string; method: string}) => expenseWorkspaceApi.pay(id, method), EXPENSE_INVALIDATE);
export const useExpenseRefund = mutation(({id, ...data}: {id: string; amount: string; method: string; reason: string}) => expenseWorkspaceApi.refund(id, data), EXPENSE_INVALIDATE);
export const useExpenseSettings = () => useQ(["expense-workspace", "settings"], () => expenseWorkspaceApi.settings(), r => r.data);
export const useSaveExpenseSettings = mutation((limit: string | null) => expenseWorkspaceApi.saveSettings(limit), [["expense-workspace"]]);
export const useRecurringExpenses = () => useQ(["expense-workspace", "recurring"], () => expenseWorkspaceApi.recurring(), r => r.data);
export const useCreateRecurringExpense = mutation((data: object) => expenseWorkspaceApi.createRecurring(data), [["expense-workspace"]]);
export const useToggleRecurringExpense = mutation((id: string) => expenseWorkspaceApi.toggleRecurring(id), [["expense-workspace"]]);
export const useRunRecurringExpenses = mutation(() => expenseWorkspaceApi.runRecurring(), EXPENSE_INVALIDATE);
export const useExpenseReverse = mutation(({id, reason}: {id: string; reason: string}) => expenseWorkspaceApi.reverse(id, reason), EXPENSE_INVALIDATE);
export const useSaveExpenseCategory = mutation(({id, data}: {id?: string; data: Omit<ExpenseCategory, "id">}) => expenseWorkspaceApi.saveCategory(data, id), EXPENSE_INVALIDATE);
export const useExpenseReceipt = mutation(({id, file}: {id: string; file: File}) => expenseWorkspaceApi.attach(id, file), EXPENSE_INVALIDATE);

export const useDailyBranchReport = (filters: DailyFilters, page: number, opts?: QueryOpts, pageSize = 25) => useQ(["daily-branches", filters, page, pageSize], () => dailyReportsApi.get(filters, page, pageSize), (res) => res.data, { placeholderData: undefined, ...opts });

export const useCompanyRoles = (page: number) => useQ(["company-roles", page], () => companyRolesApi.list(page), (res) => res.data);
export const useRolePermissions = (id: string | undefined) => useQ(["company-roles", id, "permissions"], () => companyRolesApi.permissions(id!), (res) => res.data, { enabled: !!id, placeholderData: undefined });
export const usePermissionCatalog = (page: number) => useQ(["permission-catalog", page], () => companyRolesApi.catalog(page), (res) => res.data);
export const useCreateCompanyRole = mutation(({name, description}: {name: string; description?: string}) => companyRolesApi.create(name, description), [["company-roles"]]);
// A role's permissions decide what its holders can do, so anything derived from them (people's access, module access) refreshes too.
const ROLE_INVALIDATIONS = [["company-roles"], ["company-users"], ["users"], [...["tenants", "me", "modules"]]];
export const useAssignRolePermissions = mutation(({id, permissions}: {id: string; permissions: string[]}) => companyRolesApi.assign(id, permissions), ROLE_INVALIDATIONS);

// Users → Access Management and Roles & Permissions.
export const useAccessSummary = (f: AccessFilters, opts?: QueryOpts) => useQ(["users", "access", "summary", f], () => accessApi.summary(f), (r) => r.data, opts);
export const useUserAccess = (id: string | undefined, opts?: QueryOpts) => useQ(["users", "access", "one", id], () => accessApi.user(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });
export const useRoleAccess = (id: string | undefined, opts?: QueryOpts) => useQ(["company-roles", "access", id], () => accessApi.role(id!), (r) => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });
export const useRoleSummaries = (opts?: QueryOpts) => useQ(["company-roles", "summary"], () => accessApi.roles(), (r) => r.data, opts);
export const useUpdateRole = mutation(({id, data}: {id: string; data: Parameters<typeof accessApi.updateRole>[1]}) => accessApi.updateRole(id, data), ROLE_INVALIDATIONS);
export const useSeedDefaultRoles = mutation((_: void) => accessApi.seedDefaults(), ROLE_INVALIDATIONS);
export const useDeleteCompanyRole = mutation((id: string) => accessApi.deleteRole(id), ROLE_INVALIDATIONS);
export const useModuleDetail = (key: string | undefined, opts?: QueryOpts) => useQ(["tenants", "me", "modules", "detail", key], () => accessApi.module(key!), (r) => r.data, { ...opts, enabled: !!key && (opts?.enabled ?? true) });

/** The VAT the business really charges (from its tax settings), so the till never assumes a rate. */
export const useVatRate = () => useQ(["sales", "vat-rate"], () => salesApi.vatRate(), r => r.data, { staleTime: 300000 });
export const useVatReport = (from: string, to: string, branchId?: string | null) => useQ(["accounting", "tax", "vat-report", from, to, branchId ?? ""], () => taxApi.vatReport(from, to, branchId), r => r.data, { enabled: !!from && !!to });
export const useTaxPreview = (input: TaxPreviewInput, enabled: boolean) => useQ(["sales", "tax-preview", input], () => salesApi.taxPreview(input), r => r.data, { enabled, placeholderData: undefined, staleTime: 0, retry: false });

/** What one customer owes right now and their daily credit limit, for the till's credit card. Only fetched when needed. */
export const useCustomerDebtSnapshot = (id: string | null, enabled: boolean) =>
  useQ(["sales", "customers", "debt-snapshot", id], () => salesApi.customerProfile(id!), r => r.data, { enabled: !!id && enabled, staleTime: 15000 });
export const useCustomerProfile = (id: string, branch: string | null, tenant?: string | null) => useQ(["sales", "customers", tenant, "profile", id, branch], () => salesApi.customerProfile(id), r => r.data);
export const useCustomerRecords = (id: string, section: CustomerSection, page: number, branch: string | null, enabled: boolean, tenant?: string | null) => useQ(["sales", "customers", tenant, "records", id, section, page, branch], () => salesApi.customerRecords(id, section, page), r => r.data, { enabled });

export const useOrder = (id: string | null, opts?: QueryOpts) => useQ(["sales", "orders", "one", id], () => salesApi.getOrder(id!), r => r.data, { ...opts, enabled: !!id && (opts?.enabled ?? true) });


// Connected purchasing workspace; mutations invalidate accounting and stock sources as well.
export const usePurchasingOverview = (filters: import("./procurement").PurchaseHistoryFilters, scope: string) => useQ(["procurement", "overview", scope, filters], () => procurementApi.overview(filters), r => r.data);
export const useGoodsReceipts = (page: number, scope: string, orderId?: string) => useQ(["procurement", "receipts", scope, orderId, page], () => procurementApi.receipts(page, orderId), r => r.data);
export const usePurchasingBills = (page: number, scope: string, orderId?: string, status?: string, enabled = true) => useQ(["procurement", "bills", scope, orderId, status, page], () => procurementApi.bills(page, orderId, status), r => r.data, {enabled});
export const usePurchasingBill = (id: string, scope: string) => useQ(["procurement", "bill", scope, id], () => procurementApi.bill(id), r => r.data);
export const usePurchasingPayments = (id: string, scope: string, page = 1) => useQ(["procurement", "payments", scope, id, page], () => procurementApi.payments(id, page), r => r.data);
const purchasingKeys: unknown[][] = [["procurement"], ["inventory"], ["debts"], ["accounting"]];
export const useConfirmGoodsReceipt = mutation(({id, data}: {id: string; data: import("./procurement").ReceiptInput}) => procurementApi.confirmReceipt(id, data), purchasingKeys);
export const usePurchaseAction = mutation(({id, action}: {id: string; action: string}) => procurementApi.action(id, action), purchasingKeys);
export const usePayPurchasingBill = mutation(({id, data}: {id: string; data: object}) => procurementApi.payBill(id, data), purchasingKeys);

export const usePurchaseActivity = (id: string, page: number, scope: string) => useQ(["procurement", "activity", scope, id, page], () => procurementApi.activity(id, page), r => r.data);

export const useUpdatePurchasingBill = mutation(({id, data}: {id: string; data: object}) => procurementApi.updateBill(id, data), purchasingKeys);

export const usePurchaseAttachments = (id: string, scope: string) => useQ(["procurement", "attachments", scope, id], () => procurementApi.attachments(id), r => r.data);
export const useAttachPurchaseFile = mutation(({id, file}: {id: string; file: File}) => procurementApi.attach(id, file), [["procurement"]]);

// Product history shares the product cache prefix so existing edits/restocks invalidate it.
export const useProductDetails = (id: string) =>
  useQ([...PRODUCTS, id, "details"], () => productHistoryApi.details(id), r => r.data, {placeholderData: undefined});
export const useProductHistory = (id: string, page: number, filters: ProductHistoryFilters) =>
  useQ([...PRODUCTS, id, "history", page, filters], () => productHistoryApi.history(id, page, filters), r => r.data, {placeholderData: undefined});
export const useStockTransfer = (id: string) => useQ([...TRANSFERS_KEY, "one", id], () => transfersApi.get(id), r=>r.data, {placeholderData: undefined});


// ── Warehouses, stock by warehouse, movements and counts ─────────────────────
const WAREHOUSES = ["inventory", "warehouses"] as const;
const STOCKLEDGER = [["inventory", "warehouses"], ["inventory", "stock-by-warehouse"], ["inventory", "movements"], ["inventory", "counts"], ["inventory", "transfers"], ["inventory", "products"]];
/** Every active stock location by name and branch, for a transfer's destination (anyone may send to any of them). */
export const useTransferLocations = (opts?: QueryOpts) => useQ([...WAREHOUSES, "transfer-locations"], () => transfersApi.locations(), (r) => r.data, opts);
export const useWarehouses = (opts?: QueryOpts) => useQ([...WAREHOUSES], () => warehousesApi.list(), (r) => r.data, opts);
export const useStockByWarehouse = (page = 1, f: { warehouse_id?: string; search?: string; status?: string } = {}, opts?: QueryOpts, pageSize = 25) =>
  useQ(["inventory", "stock-by-warehouse", page, f, pageSize], () => warehousesApi.stock(page, f, pageSize), (r) => r.data, opts);
export const useStockMovements = (page = 1, f: MovementFilters = {}) => useQ(["inventory", "movements", page, f], () => warehousesApi.movements(page, f), (r) => r.data);
export const useStockCounts = (page = 1, status?: string) => useQ(["inventory", "counts", page, status ?? "all"], () => warehousesApi.counts(page, status), (r) => r.data);
export const useSetupWarehouses = mutation(() => warehousesApi.setup(), STOCKLEDGER);
export const useCreateWarehouse = mutation((data: WarehouseInput) => warehousesApi.create(data), STOCKLEDGER);
export const useUpdateWarehouse = mutation((v: { id: string; data: Partial<WarehouseInput> }) => warehousesApi.update(v.id, v.data), STOCKLEDGER);
export const useWarehouseAction = mutation((v: { id: string; action: "activate" | "deactivate" | "make-default" }) => warehousesApi.action(v.id, v.action), STOCKLEDGER);
export const useReceiveStock = mutation((v: { id: string; data: Parameters<typeof warehousesApi.receive>[1] }) => warehousesApi.receive(v.id, v.data), [...STOCKLEDGER, ["inventory"]]);
export const useSubmitCount = mutation((data: Parameters<typeof warehousesApi.submitCount>[0]) => warehousesApi.submitCount(data), [...STOCKLEDGER, ["inventory"]]);
export const useDecideCount = mutation((v: { id: string; approve: boolean; note?: string }) => warehousesApi.decideCount(v.id, v.approve, v.note), [...STOCKLEDGER, ["inventory"]]);

// Discounts use the same tenant/branch query cache and mutation invalidation as sales.
import { discountsApi, type DiscountPriceInput, type CatalogPriceInput } from "./discounts";
export const useDiscountSettings = () => useQ(["discounts", "settings"], discountsApi.settings, r => r.data, { refetchInterval: 15000, refetchOnWindowFocus: true });
export const useSaveDiscountSettings = mutation(discountsApi.saveSettings, [["discounts"], ["tenants"]]);
export const useDiscountRules = (page = 1, enabled = true, filters: DiscountRuleFilters = {}) => useQ(["discounts", "rules", page, filters], () => discountsApi.rules(page, filters), r => r.data, { enabled });
export const useDiscountRule = (id: string) => useQ(["discounts", "rule", id], () => discountsApi.rule(id), r => r.data, { enabled: !!id, refetchOnWindowFocus: false });
export const useDiscountRuleUsage = (id: string, page = 1, enabled = true) => useQ(["discounts", "rule", id, "usage", page], () => discountsApi.ruleUsage(id, page), r => r.data, { enabled: !!id && enabled });
export const useDiscountRuleHistory = (id: string, enabled = true) => useQ(["discounts", "rule", id, "history"], () => discountsApi.ruleHistory(id), r => r.data, { enabled: !!id && enabled });
export const useDiscountCampaigns = (page = 1, enabled = true, status?: string) => useQ(["discounts", "campaigns", page, status ?? ""], () => discountsApi.campaigns(page, status), r => r.data, { enabled });
export const useDiscountCoupons = (page = 1, enabled = true) => useQ(["discounts", "coupons", page], () => discountsApi.coupons(page), r => r.data, { enabled });
export const useSaveDiscountRule = mutation(discountsApi.saveRule, [["discounts"]]);
export const useSaveDiscountCampaign = mutation(discountsApi.saveCampaign, [["discounts"]]);
export const useGenerateDiscountCoupons = mutation(discountsApi.generateCoupons, [["discounts"]]);
export const useDiscountStatus = mutation(discountsApi.status, [["discounts"]]);
export const useDiscountPrice = (input: DiscountPriceInput, enabled: boolean, context?: string) => useQ(["discounts", "price", input, context], () => discountsApi.price(input), r => r.data, { enabled, placeholderData: undefined, staleTime: 0, refetchInterval: 15000, retry: false });
export const useRequestDiscountApproval = mutation(discountsApi.requestApproval, [["approvals"]]);
export const useDiscountAnalytics = (enabled: boolean, start?: string, end?: string) => useQ(["discounts", "analytics", start, end], () => discountsApi.analytics(start, end), r => r.data, { enabled });

export const useDiscountOverview = (enabled: boolean) => useQ(["discounts", "overview"], discountsApi.overview, r => r.data, { enabled });

export const useCatalogPrices = (input: CatalogPriceInput, enabled: boolean, context?: string) => useQ(["discounts", "catalog", input, context], () => discountsApi.catalog(input), r => r.data, { enabled, placeholderData: undefined, staleTime: 0, refetchInterval: 15000, retry: false });

// ── Deliveries and returnable containers ──────────────────────────────────────
const DELIVERIES_KEY = ["sales", "deliveries"] as const;
const CONTAINERS_KEY = ["sales", "containers"] as const;
export const useDeliveries = (status?: string, opts?: QueryOpts) =>
  useQ([...DELIVERIES_KEY, status ?? ""], () => deliveriesApi.list(status), (r) => r.data, opts);
export const useCreateDelivery = mutation((d: object) => deliveriesApi.create(d), [[...DELIVERIES_KEY]]);
export const useDeliveryAction = mutation(({ id, action, data }: { id: string; action: "load" | "dispatch" | "delivered" | "authorise" | "close" | "cancel"; data?: object }) =>
  deliveriesApi.action(id, action, data), [[...DELIVERIES_KEY], [...CONTAINERS_KEY]]);
export const useContainerBalances = (opts?: QueryOpts) => useQ([...CONTAINERS_KEY, "balances"], () => deliveriesApi.balances(), (r) => r.data, opts);
export const useContainerPool = (opts?: QueryOpts) => useQ([...CONTAINERS_KEY, "pool"], () => deliveriesApi.pool(), (r) => r.data, opts);
export const useContainerEntries = (status?: string, opts?: QueryOpts) =>
  useQ([...CONTAINERS_KEY, "entries", status ?? ""], () => deliveriesApi.entries(status), (r) => r.data, opts);
export const useRecordContainerEntry = mutation((d: object) => deliveriesApi.record(d), [[...CONTAINERS_KEY]]);
export const useInspectEmpties = mutation(({ id, grades }: { id: string; grades: object }) => deliveriesApi.inspect(id, grades), [[...CONTAINERS_KEY]]);
export const useDecideContainerEntry = mutation(({ id, approve, note }: { id: string; approve: boolean; note?: string }) =>
  deliveriesApi.decide(id, approve, note), [[...CONTAINERS_KEY]]);
