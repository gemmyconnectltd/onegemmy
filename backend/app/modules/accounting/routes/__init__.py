from fastapi import APIRouter

from app.modules.accounting.routes.account import router as account_router
from app.modules.accounting.routes.budget import router as budget_router
from app.modules.accounting.routes.expense import router as expense_router
from app.modules.accounting.routes.report import router as report_router
from app.modules.accounting.routes.tax import router as tax_router
from app.modules.accounting.routes.transaction import router as transaction_router

accounting_router = APIRouter()
accounting_router.include_router(account_router)
accounting_router.include_router(transaction_router)
accounting_router.include_router(expense_router)
accounting_router.include_router(budget_router)
accounting_router.include_router(report_router)
accounting_router.include_router(tax_router)
from app.modules.accounting.routes.workspace import router as workspace_router

accounting_router.include_router(workspace_router)

from app.modules.accounting.routes.debt import router as debt_router

accounting_router.include_router(debt_router)

from app.modules.accounting.routes.expense_workspace import router as expense_workspace_router

accounting_router.include_router(expense_workspace_router)

from app.modules.accounting.routes.cash_control import router as cash_control_router

accounting_router.include_router(cash_control_router)

from app.modules.tax.routes import router as tax_management_router

accounting_router.include_router(tax_management_router)
