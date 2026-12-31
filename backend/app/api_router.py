from fastapi import APIRouter, Depends

from app.core.access import require_module_write
from app.core.deps import require_feature
from app.core.dev_accounts import router as dev_accounts_router
from app.modules.accounting.routes import accounting_router
from app.modules.admin.analytics import router as admin_analytics_router
from app.modules.admin.data_management.routes import router as admin_data_management_router
from app.modules.admin.email_problems_routes import router as email_problems_router
from app.modules.admin.features import router as admin_features_router
from app.modules.admin.industries import router as admin_industries_router
from app.modules.admin.industry_modules import router as admin_industry_modules_router
from app.modules.admin.lifecycle import router as admin_lifecycle_router
from app.modules.admin.ownership import router as admin_ownership_router
from app.modules.admin.routes import router as admin_router
from app.modules.admin.transactions import router as admin_transactions_router
from app.modules.admin.usage import router as admin_usage_router
from app.modules.ai.routes import admin_router as ai_admin_router
from app.modules.ai.routes import router as ai_router
from app.modules.approvals.routes import router as approvals_router
from app.modules.audit.routes import router as audit_router
from app.modules.auth.routes import router as auth_router
from app.modules.billing.public import router as billing_public_router
from app.modules.billing.routes import admin_router as billing_admin_router
from app.modules.billing.routes import callback_router as billing_callback_router
from app.modules.billing.routes import tenant_router as billing_tenant_router
from app.modules.crm.routes import crm_router
from app.modules.currency.routes import admin_router as currency_admin_router
from app.modules.currency.routes import tenant_router as currency_tenant_router
from app.modules.discounts.routes import router as discounts_router
from app.modules.hospitality.routes import router as hospitality_router
from app.modules.hr.routes import hr_router
from app.modules.imports.routes import router as imports_router
from app.modules.insurance.routes import router as insurance_router
from app.modules.inventory.routes import inventory_router
from app.modules.manufacturing.routes import manufacturing_router
from app.modules.marketing.routes import public_router as marketing_public_router
from app.modules.marketing.routes import router as marketing_router
from app.modules.notifications.routes import router as notifications_router
from app.modules.procurement.routes import procurement_router
from app.modules.repairs.routes import router as repairs_router
from app.modules.sales.public_receipt import router as public_receipt_router
from app.modules.sales.routes import sales_router
from app.modules.services.routes import services_router
from app.modules.shop.routes import merchant_router as shop_merchant_router
from app.modules.shop.routes import router as shop_router
from app.modules.support.routes import router as support_router
from app.modules.tax.routes import admin_router as tax_admin_router
from app.modules.tenants.routes import global_router, tenants_router
from app.modules.traffic.routes import activity_router as traffic_activity_router
from app.modules.traffic.routes import admin_router as traffic_admin_router
from app.modules.traffic.routes import public_router as traffic_public_router
from app.modules.website.routes import public_router as website_public_router
from app.modules.website.routes import router as website_admin_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(billing_admin_router)
api_router.include_router(approvals_router)
api_router.include_router(notifications_router, prefix="/tenants")
api_router.include_router(billing_public_router)
api_router.include_router(public_receipt_router)
api_router.include_router(shop_router)
api_router.include_router(shop_merchant_router)
api_router.include_router(billing_tenant_router)
api_router.include_router(billing_callback_router)
api_router.include_router(email_problems_router)
api_router.include_router(admin_router)
api_router.include_router(admin_analytics_router)
api_router.include_router(admin_usage_router)
api_router.include_router(admin_transactions_router)
api_router.include_router(admin_lifecycle_router)
api_router.include_router(admin_ownership_router)
api_router.include_router(admin_features_router)
api_router.include_router(admin_industry_modules_router)
api_router.include_router(admin_industries_router)
api_router.include_router(admin_data_management_router)
api_router.include_router(traffic_admin_router)
api_router.include_router(traffic_public_router)
api_router.include_router(traffic_activity_router)
api_router.include_router(marketing_router)
api_router.include_router(marketing_public_router)
api_router.include_router(website_admin_router)
api_router.include_router(tax_admin_router)
api_router.include_router(website_public_router)
api_router.include_router(currency_admin_router)
api_router.include_router(ai_router)
api_router.include_router(imports_router)
api_router.include_router(ai_admin_router)
api_router.include_router(currency_tenant_router)
api_router.include_router(audit_router)
api_router.include_router(support_router)
api_router.include_router(auth_router)
api_router.include_router(dev_accounts_router)  # local development only: answers nothing elsewhere (see the module)
api_router.include_router(inventory_router, prefix="/tenants", dependencies=[Depends(require_feature("inventory")), Depends(require_module_write("inventory"))])
api_router.include_router(sales_router, prefix="/tenants", dependencies=[Depends(require_feature("sales")), Depends(require_module_write("sales"))])
api_router.include_router(accounting_router, prefix="/tenants", dependencies=[Depends(require_feature("accounting")), Depends(require_module_write("accounting"))])
api_router.include_router(hr_router, prefix="/tenants", dependencies=[Depends(require_feature("hr")), Depends(require_module_write("hr"))])
api_router.include_router(procurement_router, prefix="/tenants", dependencies=[Depends(require_feature("procurement")), Depends(require_module_write("procurement"))])
api_router.include_router(crm_router, prefix="/tenants", dependencies=[Depends(require_feature("crm")), Depends(require_module_write("crm"))])
api_router.include_router(manufacturing_router, prefix="/tenants", dependencies=[Depends(require_feature("manufacturing")), Depends(require_module_write("manufacturing"))])
api_router.include_router(repairs_router, prefix="/tenants", dependencies=[Depends(require_feature("repairs")), Depends(require_module_write("repairs"))])
api_router.include_router(services_router, prefix="/tenants", dependencies=[Depends(require_feature("services")), Depends(require_module_write("services"))])
api_router.include_router(insurance_router, prefix="/tenants", dependencies=[Depends(require_feature("sales")), Depends(require_feature("insurance")), Depends(require_module_write("insurance"))])
api_router.include_router(hospitality_router, prefix="/tenants", dependencies=[Depends(require_feature("pos")), Depends(require_feature("hospitality")), Depends(require_module_write("hospitality"))])
# Registered last so the generic /tenants/{tenant_id} routes can never shadow a module's own /tenants/<module> path (e.g. /tenants/repairs).
api_router.include_router(tenants_router)
api_router.include_router(global_router)

api_router.include_router(discounts_router, prefix="/tenants", dependencies=[Depends(require_module_write("discounts")), Depends(require_feature("sales")), Depends(require_feature("discounts"))])
