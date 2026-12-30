// Core client
export {
  request,
  downloadFile,
  downloadFilePost,
  getStoredToken, setStoredToken,
  getStoredRefreshToken, setStoredRefreshToken,
  getActiveBranchId, setActiveBranchId,
  clearStoredTokens,
  clearApiCache,
  setSessionExpiredHandler,
} from "./client";

// Shared response types
export type { PaginatedResponse, SingleResponse } from "./types";

// Auth
export type { ApiTokenUserInfo, ApiTokenResponse, ApiRegisterRequest } from "./auth";
export { authApi } from "./auth";

// Inventory
export type { ApiProduct, ApiVariant, ApiVariantListItem, ApiCategory, ApiCategoryTemplate, ApiCategoryTemplateGroup, ApiCategoryTemplates, ApiCategoryImportResult, ApiBrand, ApiUnit, ApiUnitSuggestion, ApiUnitSuggestions, ApiUnitImportResult, ApiSupplier, InventoryValuationReport, ProductGallery, PictureImportResult, ApiBranchSetting, ApiProductBranches, BranchSettingInput, ApiBranchPriceRow, ApiBranchPriceList, BranchPriceShow, BranchPricingStatus, ApiVariantBranches, ApiVariantBranchCell, VariantBranchInput, BulkPriceAction, BulkPriceInput, BulkPriceResult, ApiPriceHistoryItem, ProductMoreFilters } from "./inventory";
export { inventoryApi } from "./inventory";

// Pharmacy insurance
export type {
  ApiInsuranceProvider, ApiInsurancePlan, ApiInsuranceRule,
  ApiInsuranceClaimItem, ApiInsuranceClaim, ApiInsuranceOverview,
  ApiInsuranceCoverage, InsurancePreview, InsurancePreviewInput, InsuranceCoverageInput,
  InsuranceProviderInput, InsurancePlanInput, InsuranceRuleInput, InsuranceClaimStatus, InsuranceClaimAction, InsuranceClaimFilters, InsuranceClaimDecision, InsuranceClaimPayment,
} from "./pharmacy";
export { pharmacyApi } from "./pharmacy";

// Sales
export type { ApiCustomer, ApiDeal, ApiOrderItem, ApiOrder, ApiSalesSummary, ApiOrderPayment, ApiReturnItem, ApiReturn, ApiTarget, ApiQuotation, QuotationInput, QuotationItem, QuotationStatus, QuotationActivity, TeamMember, SalespersonReport, SalespersonRow, SalespersonOrder, SalespersonTarget, SalespersonFilters } from "./sales";
export { salesApi } from "./sales";
export type { ApiCrmActivity, ApiCrmContact, ApiCrmOpportunity, ApiCampaign, ApiEmailLog, CrmActivityFilters } from "./crm";
export { crmApi } from "./crm";

// Accounting
export type {
  TrialBalance, TrialBalanceLine,
  IncomeStatement, StatementLine,
  BalanceSheet, BalanceSheetSection,
  CashFlowStatement, CashFlowSection, CashFlowLine,
  GeneralLedger, LedgerEntry,
  AccountingAccount, AccountingExpense, AccountingTransaction, AccountingTransactionLine,
  ReceivablesSummary,
} from "./accounting";
export { accountingApi } from "./accounting";

// Tax
export type {
  TaxConfig, TaxCalculation, TaxPayment,
  PAYEResult, VATResult, WithholdingResult, PensionResult,
  CorporateTaxResult, ConsumptionTaxResult, TaxSummary, RwandaTaxRates,
} from "./tax";
export { taxApi } from "./tax";

// HR
export type {
  ApiDepartment, DepartmentCreatePayload,
  ApiDepartmentTemplateGroup, ApiDepartmentTemplate, ApiDepartmentTemplates, ApiDepartmentImportResult,
  ApiEmployee, EmployeeCreatePayload,
  ApiAttendance, AttendanceCreatePayload,
  ApiLeave, LeaveCreatePayload,
  ApiPayroll, PayrollCreatePayload,
  ApiApplicant, ApplicantCreatePayload,
} from "./hr";
export { hrApi, departmentsApi } from "./hr";

// Procurement
export type {
  PurchaseOrder, PurchaseItem, PurchaseItemInput, PurchaseCreateInput,
  Requisition, RequisitionCreateInput, PurchaseReturn, PurchaseReturnCreateInput,
} from "./procurement";
export { procurementApi } from "./procurement";

// Repairs, Batches, Serials, Transfers & Warranty
export type { RepairJob, RepairJobPart, InventoryBatch, ApiSerial, ApiStockTransfer, ApiStockTransferItem, TransferLocation, ApiBranch, ApiBranchUser, ApiBranchTransfer, ApiBranchStats, ApiWarrantyClaim } from "./repairs";
export { repairsApi, batchesApi, serialsApi, transfersApi, branchesApi, warrantyApi } from "./repairs";

// Manufacturing
export type {
  ApiProductionOrder, ApiProductionItem, ApiBom, ApiBomItem, ApiSkuProfile, ApiSupplySource,
  ApiMeter, ApiMeterReading, ApiMaterialIntake, ApiUsageEntry, ApiUsageSummary, BomFilters,
  ProductionCompletion, WorkOrderAction, WorkOrderStatus, ApiBatch, ApiBatchDetail, ApiQualityCheck, ApiBatchEvent,
  OutputRun, MfgReport, MfgSwitch, ApiMfgSettings, ApiRuns, ApiCostRate, ApiWorkCentre, ApiSchedule, ApiMrp, ApiMfgDashboard, ApiStage, ApiBomCost,
  ApiReservationMaterial, MaterialUse, CostInput, MfgFilters, ApiPlan, ApiPlanLine, ApiDemand, ApiPlanCheck, ApiWip, ApiQualitySummary,
} from "./manufacturing";
export { manufacturingApi } from "./manufacturing";

// Services (appointments/walk-ins/catalog/staff commissions)
export type {
  ApiServiceCategory, ApiService, ApiEmployeeService, ApiAppointment, ApiAppointmentService, ApiQueueEntry,
  ApiServiceTemplateItem, ApiServiceTemplateGroup, ApiServiceTemplate, ApiServiceTemplates, ApiServiceImportResult,
} from "./services";
export { serviceCategoriesApi, servicesApi, employeeServicesApi, appointmentsApi, queueApi } from "./services";

// Pesaa AI
export type { AiCard, AiFollowup, AiSuggestion, AiAction, AiActionResult, AiInsight, AiBlock, AiReply, AiStatus, AiConversationSummary, AiStoredMessage, AiAdminSettings, AiAdminUsage } from "./ai";
export { aiApi } from "./ai";

// Currency (exchange rates, base currency)
export type { ExchangeRate, ExchangeRateInput, TenantCurrencySettings, ResolvedRate, PlatformCurrencySettings } from "./currency";
export { currencyApi } from "./currency";

// Admin
export type {
  AdminTenant, AdminTenantUsage, AdminTenantStats, AdminPlatformStats, AdminTenantAnalytics, AdminFeatureUsage, AdminUsageBreakdown, AdminUser,
  AdminUserRow, AdminDepartment, AdminRole, AdminBranch, AdminUserFilters,
  AnalyticsRange, AnalyticsGroupBy, AnalyticsFilters, AnalyticsQuery, AnalyticsMetric, AnalyticsOverview,
  GrowthMetric, GrowthPoint, AnalyticsGrowth, PlatformStatus, InsightDimension, InsightItem, InsightBlock,
  RecentTenant, FilterOption, FilterOptions,
} from "./admin";
export { adminApi } from "./admin";

// Tenants (current company: profile, entitlements)
export type { TenantEntitlements, Tenant, TenantUpdateInput, TenantModules, TenantModule, ModuleStatus, ModuleLink } from "./tenants";
export { tenantsApi } from "./tenants";
export type { DataRemovalModule, DataRemovalRequest } from "./dataManagementRequests";
export { dataManagementRequestsApi } from "./dataManagementRequests";

// Users & roles (tenant-scoped company access)
export type {
  ApiUser, ApiAuditLog, UserCreatePayload, UserUpdatePayload, UserListFilters, PasswordResetResult,
} from "./users";
export { usersApi } from "./users";

export type { AccessModule, AccessRow, AccessSummary, AccessFilters, UserAccess, RoleAccess, RoleSummary, PermissionGroup, PermissionResource, PermissionCell, BranchScope, ModuleDetail } from "./access";
export type { BranchRow, BranchSummary, BranchFilters, BranchSales, BranchEvent } from "./branchWorkspace";

export { warehousesApi, MOVEMENT_LABEL } from "./warehouses";
export type { Warehouse, LocationKind, WarehouseList, WarehouseInput, StockRow, StockMovementRow, StockCountRead, StockCountLineRead, MovementFilters } from "./warehouses";
