"""The branch dashboard: one call for every figure of the active branch (validated server-side; see the service)."""
import uuid
from datetime import date

from fastapi import APIRouter

from app.core.deps import ActiveBranchId, CurrentUser, DbSession
from app.core.response import success_response
from app.modules.accounting.service.workspace import encoded
from app.modules.reporting.service.branch_dashboard import branch_dashboard
from app.modules.reporting.service.overview import money_position, overview

router = APIRouter(tags=["Branch dashboard"])


@router.get("/reports/branch-dashboard")
async def get_branch_dashboard(db: DbSession, current_user: CurrentUser, active: ActiveBranchId, from_date: date, to_date: date,
                               branch_id: uuid.UUID | None = None, sections: str | None = None):
    """`branch_id` picks a branch other than the workspace one (checked against the person's branches); `sections` (comma list)
    computes only those, e.g. "profit" for a branch report page."""
    only = {s.strip() for s in sections.split(",") if s.strip()} if sections else None
    data = await branch_dashboard(db, current_user, from_date, to_date, active, branch_id, only)
    return success_response(data=encoded(data), message="Branch dashboard retrieved")


# ── Overview (/dashboard) ────────────────────────────────────────────────────
# `branch_id` picks one branch; without it the business total of the branches this person may see. The workspace branch is
# not used as a fallback: the page always says which branch it wants. Branch staff are limited to their branches in the service.

@router.get("/reports/overview")
async def get_overview(db: DbSession, current_user: CurrentUser, from_date: date, to_date: date, branch_id: uuid.UUID | None = None):
    """Headline figures, Sales by day, Needs your attention, the cards and the latest sales for the period."""
    return success_response(data=encoded(await overview(db, current_user, from_date, to_date, branch_id)), message="Overview retrieved")


@router.get("/reports/money-position")
async def get_money_position(db: DbSession, current_user: CurrentUser, branch_id: uuid.UUID | None = None):
    """Today's balances: cash in hand, mobile money and bank (each with its accounts), receivables, payables and stock."""
    return success_response(data=encoded(await money_position(db, current_user, branch_id)), message="Money position retrieved")
