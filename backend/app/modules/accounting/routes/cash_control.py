"""Undeposited funds and cash accountability. Rules and permissions: service/cash_control.py."""
import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import FileResponse

from app.core.deps import CurrentUser, DbSession
from app.core.exceptions import ValidationError
from app.core.pagination import PageQuery
from app.core.response import paginated_response, success_response
from app.modules.accounting.schemas.cash_control import (
    Acknowledge,
    CaseCreate,
    CaseDecision,
    CaseResponse,
    DepositCreate,
    DepositDecision,
    MovementCreate,
    PolicyUpdate,
    ReconciliationCreate,
    ReconciliationReview,
    TillClose,
    TillOpen,
    TillRespond,
    TillReview,
)
from app.modules.accounting.service import cash_control as service
from app.modules.accounting.service import cash_tills
from app.modules.accounting.service.workspace import encoded

router = APIRouter(prefix="/accounting/cash-control", tags=["Accounting - Undeposited funds"])

TILL_REPORTS = ("till_sessions", "till_variances", "handovers", "reconciliations")


def till_management_on() -> None:
    """Till Management (tills, cash movements, cash counts against the books) is behind FEATURE_TILL_MANAGEMENT: off, its
    endpoints don't exist (404) and Undeposited Funds works on its own."""
    from app.core.config import settings
    from app.core.exceptions import NotFoundError
    if not settings.FEATURE_TILL_MANAGEMENT:
        raise NotFoundError("Not found")


TillOn = Depends(till_management_on)


def _filters(branch_id=None, cashier_id=None, start=None, end=None, search=None, status=None, reason=None, band=None, open_only=False) -> dict:
    if start and end and start > end:
        raise ValidationError("The start date must be on or before the end date")
    return {"branch_id": branch_id, "cashier_id": cashier_id, "start": start, "end": end, "search": search, "status": status,
            "reason": reason, "band": band, "open": open_only}


def _ok(data, **kw):
    return success_response(data=encoded(data), **kw)


@router.get("/options")
async def options(db: DbSession, user: CurrentUser):
    return _ok(await service.options(db, user))


@router.get("/dashboard")
async def dashboard(db: DbSession, user: CurrentUser, start: date | None = None, end: date | None = None):
    if start is None or end is None:
        start, end = service.default_period(service._today(await service._zone(db, user.tenant_id)))
    return _ok(await service.dashboard(db, user, start, end))


@router.get("/collections")
async def collections(db: DbSession, user: CurrentUser, page: PageQuery, branch_id: uuid.UUID | None = None, cashier_id: uuid.UUID | None = None,
                      start: date | None = None, end: date | None = None, search: str | None = Query(None, max_length=80),
                      open_only: bool = False, batch: str | None = Query(None, max_length=120), sort: Literal["paid_at", "-paid_at", "collected", "-collected", "outstanding", "-outstanding"] = "-paid_at"):
    filters = _filters(branch_id, cashier_id, start, end, search, open_only=open_only)
    if batch:  # one collection batch: that cashier's cash in that branch on that business day
        day, filters["branch_id"], filters["cashier_id"] = service.parse_batch(batch)
        filters["start"] = filters["end"] = day
    data = await service.collections(db, user, filters, page.offset, page.limit, sort)
    return paginated_response(items=encoded(data["items"]), total=data["total"], page=page.page, page_size=page.page_size,
                              message="Cash collections", summary=encoded(data["summary"]))


@router.get("/collections/{payment_id}")
async def collection(payment_id: uuid.UUID, db: DbSession, user: CurrentUser):
    return _ok(await service.collection_detail(db, user, payment_id))


@router.get("/batches")
async def batches(db: DbSession, user: CurrentUser, branch_id: uuid.UUID | None = None, cashier_id: uuid.UUID | None = None,
                  start: date | None = None, end: date | None = None, open_only: bool = False):
    return _ok(await service.batches(db, user, _filters(branch_id, cashier_id, start, end, open_only=open_only)))


@router.get("/deposits")
async def deposits(db: DbSession, user: CurrentUser, page: PageQuery, branch_id: uuid.UUID | None = None, start: date | None = None,
                   end: date | None = None, status: Literal["pending", "confirmed", "rejected", "reversed"] | None = None,
                   search: str | None = Query(None, max_length=80)):
    data = await service.deposits(db, user, _filters(branch_id, None, start, end, search, status), page.offset, page.limit)
    return paginated_response(items=encoded(data["items"]), total=data["total"], page=page.page, page_size=page.page_size,
                              message="Cash deposits", summary=encoded(data["summary"]))


@router.post("/deposits", status_code=201)
async def create_deposit(data: DepositCreate, db: DbSession, user: CurrentUser):
    if data.handover_id is not None:  # banking a till handover: only with Till Management on, and only this business's handover
        till_management_on()
        await cash_tills.check_handover(db, user, data.handover_id)
    return _ok(await service.create_deposit(db, user, data), message="Deposit recorded", status_code=201)


@router.get("/deposits/{deposit_id}")
async def deposit(deposit_id: uuid.UUID, db: DbSession, user: CurrentUser):
    return _ok(await service.deposit_detail(db, user, deposit_id))


@router.post("/deposits/{deposit_id}/decision")
async def decide_deposit(deposit_id: uuid.UUID, data: DepositDecision, db: DbSession, user: CurrentUser):
    return _ok(await service.decide_deposit(db, user, deposit_id, data))


@router.put("/deposits/{deposit_id}/slip")
async def attach_slip(deposit_id: uuid.UUID, db: DbSession, user: CurrentUser, file: UploadFile = File(...)):
    content = await file.read(service.MAX_FILE + 1)
    return _ok(await service.attach_slip(db, user, deposit_id, content, file.filename or "deposit-slip"))


@router.get("/deposits/{deposit_id}/slip")
async def slip(deposit_id: uuid.UUID, db: DbSession, user: CurrentUser):
    path, name, media = await service.file_of(db, user, "slip", deposit_id)
    return FileResponse(path, filename=name, media_type=media, headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.get("/cases")
async def cases(db: DbSession, user: CurrentUser, page: PageQuery, branch_id: uuid.UUID | None = None, cashier_id: uuid.UUID | None = None,
                start: date | None = None, end: date | None = None, status: str | None = Query(None, max_length=30),
                reason: str | None = Query(None, max_length=30)):
    data = await service.cases(db, user, _filters(branch_id, cashier_id, start, end, None, status, reason), page.offset, page.limit)
    return paginated_response(items=encoded(data["items"]), total=data["total"], page=page.page, page_size=page.page_size, message="Retention cases",
                              summary={"counts": data["counts"]})


@router.post("/cases", status_code=201)
async def open_case(data: CaseCreate, db: DbSession, user: CurrentUser):
    return _ok(await service.open_case(db, user, data), message="Retained cash explained", status_code=201)


@router.get("/cases/{case_id}")
async def case_detail(case_id: uuid.UUID, db: DbSession, user: CurrentUser):
    return _ok(await service.case_detail(db, user, case_id))


@router.post("/cases/{case_id}/submit")
async def submit_case(case_id: uuid.UUID, db: DbSession, user: CurrentUser):
    return _ok(await service.submit_case(db, user, case_id))


@router.post("/cases/{case_id}/decision")
async def decide_case(case_id: uuid.UUID, data: CaseDecision, db: DbSession, user: CurrentUser):
    return _ok(await service.decide_case(db, user, case_id, data))


@router.post("/cases/{case_id}/notes")
async def respond_case(case_id: uuid.UUID, data: CaseResponse, db: DbSession, user: CurrentUser):
    return _ok(await service.respond_case(db, user, case_id, data))


@router.put("/cases/{case_id}/evidence")
async def attach_evidence(case_id: uuid.UUID, db: DbSession, user: CurrentUser, file: UploadFile = File(...)):
    content = await file.read(service.MAX_FILE + 1)
    return _ok(await service.attach_evidence(db, user, case_id, content, file.filename or "evidence"))


@router.get("/cases/{case_id}/evidence")
async def evidence(case_id: uuid.UUID, db: DbSession, user: CurrentUser):
    path, name, media = await service.file_of(db, user, "evidence", case_id)
    return FileResponse(path, filename=name, media_type=media, headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.get("/reviewers")
async def reviewers(db: DbSession, user: CurrentUser, branch_id: uuid.UUID | None = None, cashier_id: uuid.UUID | None = None):
    return _ok(await service.reviewers(db, user, branch_id, cashier_id))


@router.get("/inbox")
async def inbox(db: DbSession, user: CurrentUser):
    from app.core.config import settings
    data = await service.inbox(db, user)
    if settings.FEATURE_TILL_MANAGEMENT:
        extra = await cash_tills.inbox_extras(db, user)
        data.update(extra)
        data["waiting"] += sum(len(v) for v in extra.values())
    return _ok(data)


@router.get("/reconciliations", dependencies=[TillOn])
async def reconciliations(db: DbSession, user: CurrentUser, page: PageQuery, branch_id: uuid.UUID | None = None, start: date | None = None,
                          end: date | None = None, status: Literal["submitted", "signed_off", "returned"] | None = None):
    data = await service.reconciliations(db, user, _filters(branch_id, None, start, end, None, status), page.offset, page.limit)
    await db.commit()
    return paginated_response(items=encoded(data["items"]), total=data["total"], page=page.page, page_size=page.page_size, message="Cash reconciliations")


@router.get("/reconciliations/preview", dependencies=[TillOn])
async def reconciliation_preview(db: DbSession, user: CurrentUser, as_of: date, branch_id: uuid.UUID | None = None, cash_account_id: uuid.UUID | None = None):
    return _ok(await service.reconciliation_preview(db, user, branch_id, as_of, cash_account_id))


@router.post("/reconciliations", status_code=201, dependencies=[TillOn])
async def create_reconciliation(data: ReconciliationCreate, db: DbSession, user: CurrentUser):
    return _ok(await service.create_reconciliation(db, user, data), message="Cash count recorded", status_code=201)


@router.post("/reconciliations/{rec_id}/review", dependencies=[TillOn])
async def review_reconciliation(rec_id: uuid.UUID, data: ReconciliationReview, db: DbSession, user: CurrentUser):
    return _ok(await service.review_reconciliation(db, user, rec_id, data))


@router.get("/reports/{kind}")
async def report(kind: Literal["aging", "deposits", "approvals", "branches", "cashiers", "reconciliations", "till_sessions", "till_variances", "handovers"], db: DbSession, user: CurrentUser,
                 branch_id: uuid.UUID | None = None, cashier_id: uuid.UUID | None = None, start: date | None = None, end: date | None = None,
                 status: str | None = Query(None, max_length=30), reason: str | None = Query(None, max_length=30), band: str | None = Query(None, max_length=30)):
    filters = _filters(branch_id, cashier_id, start, end, None, status, reason, band)
    if kind in TILL_REPORTS:
        till_management_on()
        if kind != "reconciliations":
            return _ok(await cash_tills.report(db, user, kind, filters))
    return _ok(await service.report(db, user, kind, filters))


@router.get("/policy")
async def get_policy(db: DbSession, user: CurrentUser):
    return _ok(await service.get_policy(db, user))


@router.put("/policy")
async def update_policy(data: PolicyUpdate, db: DbSession, user: CurrentUser):
    return _ok(await service.update_policy(db, user, data), message="Retention policy saved")


# ── Till Management ──────────────────────────────────────────────────────────

@router.get("/tills/overview", dependencies=[TillOn])
async def till_overview(db: DbSession, user: CurrentUser):
    return _ok(await cash_tills.till_overview(db, user))


@router.get("/tills/options", dependencies=[TillOn])
async def till_options(db: DbSession, user: CurrentUser):
    return _ok(await cash_tills.till_options(db, user))


@router.get("/tills", dependencies=[TillOn])
async def tills(db: DbSession, user: CurrentUser, page: PageQuery, status: Literal["open", "closed"] | None = None, branch_id: uuid.UUID | None = None,
                cashier_id: uuid.UUID | None = None, review: Literal["none", "pending_review", "approved", "rejected", "clarification"] | None = None,
                variance: bool = False, start: date | None = None, end: date | None = None):
    data = await cash_tills.sessions(db, user, {"status": status, "branch_id": branch_id, "cashier_id": cashier_id, "review": review, "variance": variance,
                                                "start": start, "end": end}, page.offset, page.limit)
    return paginated_response(items=encoded(data["items"]), total=data["total"], page=page.page, page_size=page.page_size, message="Till sessions")


@router.post("/tills", status_code=201, dependencies=[TillOn])
async def open_till(data: TillOpen, db: DbSession, user: CurrentUser):
    return _ok(await cash_tills.open_session(db, user, data), message="Till opened", status_code=201)


@router.get("/tills/{session_id}", dependencies=[TillOn])
async def till(session_id: uuid.UUID, db: DbSession, user: CurrentUser):
    return _ok(await cash_tills.session_detail(db, user, session_id))


@router.post("/tills/{session_id}/movements", status_code=201, dependencies=[TillOn])
async def till_movement(session_id: uuid.UUID, data: MovementCreate, db: DbSession, user: CurrentUser):
    return _ok(await cash_tills.record_movement(db, user, session_id, data), message="Cash movement recorded", status_code=201)


@router.post("/tills/{session_id}/close", dependencies=[TillOn])
async def close_till(session_id: uuid.UUID, data: TillClose, db: DbSession, user: CurrentUser):
    return _ok(await cash_tills.close_session(db, user, session_id, data), message="Till closed")


@router.post("/tills/{session_id}/review", dependencies=[TillOn])
async def review_till(session_id: uuid.UUID, data: TillReview, db: DbSession, user: CurrentUser):
    return _ok(await cash_tills.review_session(db, user, session_id, data))


@router.post("/tills/{session_id}/respond", dependencies=[TillOn])
async def respond_till(session_id: uuid.UUID, data: TillRespond, db: DbSession, user: CurrentUser):
    return _ok(await cash_tills.respond_session(db, user, session_id, data))


@router.get("/movements", dependencies=[TillOn])
async def movements(db: DbSession, user: CurrentUser, page: PageQuery, kind: Literal["float_in", "drop", "handover"] | None = None,
                    ack_status: Literal["pending", "acknowledged", "disputed"] | None = None, branch_id: uuid.UUID | None = None,
                    start: date | None = None, end: date | None = None, waiting_for_me: bool = False):
    data = await cash_tills.movements(db, user, {"kind": kind, "ack_status": ack_status, "branch_id": branch_id, "start": start, "end": end,
                                                 "waiting_for_me": waiting_for_me}, page.offset, page.limit)
    return paginated_response(items=encoded(data["items"]), total=data["total"], page=page.page, page_size=page.page_size, message="Cash movements")


@router.post("/movements/{movement_id}/acknowledge", dependencies=[TillOn])
async def acknowledge(movement_id: uuid.UUID, data: Acknowledge, db: DbSession, user: CurrentUser):
    return _ok(await cash_tills.acknowledge(db, user, movement_id, data))


@router.get("/movements/{movement_id}/payments", dependencies=[TillOn])
async def handover_payments(movement_id: uuid.UUID, db: DbSession, user: CurrentUser):
    return _ok(await cash_tills.handover_payments(db, user, movement_id))
