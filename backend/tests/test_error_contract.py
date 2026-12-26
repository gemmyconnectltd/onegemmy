"""The error envelope: readable validation per field, constraint failures as conflicts, stable codes, request ids, no leaks."""
import decimal
import uuid

import httpx
import pytest
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError

from app.core.error_messages import field_label, integrity_message
from app.core.exceptions import (
    ApprovalRequiredError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.main import create_app


class _Line(BaseModel):
    quantity: decimal.Decimal = Field(gt=0)


class _Product(BaseModel):
    name: str = Field(min_length=1, max_length=20)
    selling_price: decimal.Decimal = Field(gt=0)
    supplier_id: uuid.UUID
    lines: list[_Line] = Field(min_length=1)


class _PgError(Exception):
    def __init__(self, sqlstate, detail, constraint=None):
        super().__init__(detail)
        self.sqlstate, self.detail, self.constraint_name = sqlstate, detail, constraint


def _integrity(sqlstate, detail):
    return IntegrityError("INSERT INTO inventory_products ...", {}, _PgError(sqlstate, detail))


def _app():
    app = create_app()

    @app.post("/t/product")
    async def product(body: _Product):
        return {"ok": True}

    @app.get("/t/raise/{kind}")
    async def raise_(kind: str):
        errors = {
            "conflict": ConflictError("A product with this SKU already exists"),
            "forbidden": ForbiddenError(),
            "missing": NotFoundError(),
            "fields": ValidationError("End date cannot be earlier than the start date.", field_errors={"end_date": ["End date cannot be earlier than the start date."]}),
            "approval": ApprovalRequiredError(),
            "dup": _integrity("23505", "Key (tenant_id, sku)=(2b1f, SECRET-OTHER-SKU) already exists."),
            "fk": _integrity("23503", 'Key (supplier_id)=(abc) is not present in table "suppliers".'),
            "inuse": _integrity("23503", 'Key (id)=(abc) is still referenced from table "orders".'),
            "boom": RuntimeError("SELECT secret FROM users"),
        }
        raise errors[kind]

    return app


async def _call(method, path, **kw):
    transport = httpx.ASGITransport(app=_app(), raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        headers = {"X-Request-ID": "req-12345678abcd", **kw.pop("headers", {})}
        return await c.request(method, path, headers=headers, **kw)


@pytest.mark.asyncio
async def test_validation_names_every_field_and_keeps_legacy_keys():
    r = await _call("POST", "/t/product", json={"name": "", "selling_price": "0", "lines": [{"quantity": -1}]})
    assert r.status_code == 422
    body = r.json()
    assert body["success"] is False and body["code"] == "VALIDATION_ERROR"
    assert body["request_id"] == "req-12345678abcd"
    assert body["field_errors"] == {
        "name": ["Name is required."],
        "selling_price": ["Selling price must be greater than zero."],
        "supplier_id": ["Select a supplier."],
        "lines.0.quantity": ["Line 1: Quantity must be greater than zero."],
    }
    # Older clients read `detail` (now the same readable summary) or `message`.
    assert body["detail"] == body["message"]
    assert body["message"].startswith("Please correct 4 fields.")
    assert "Field required" not in body["message"] and "Input should" not in body["message"]
    assert [e["field"] for e in body["errors"]] == ["name", "selling_price", "supplier_id", "lines.0.quantity"]


@pytest.mark.asyncio
async def test_single_error_is_the_message_and_broken_json_is_explained():
    r = await _call("POST", "/t/product", json={"name": "x" * 21, "selling_price": "1", "supplier_id": str(uuid.uuid4()), "lines": [{"quantity": 1}]})
    assert r.json()["message"] == "Name must be 20 characters or fewer."
    r = await _call("POST", "/t/product", content=b"{not json", headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and "could not be read" in r.json()["message"]


@pytest.mark.asyncio
@pytest.mark.parametrize(("kind", "status", "code", "words"), [
    ("conflict", 409, "CONFLICT", "A product with this SKU already exists"),
    ("forbidden", 403, "PERMISSION_DENIED", "You don't have permission to do this."),
    ("missing", 404, "NOT_FOUND", "We couldn't find that record."),
    ("approval", 409, "APPROVAL_REQUIRED", "This change needs approval"),
    ("dup", 409, "DUPLICATE", "Another record in your business already uses this SKU."),
    ("fk", 422, "INVALID_REFERENCE", "The selected supplier could not be found."),
    ("inuse", 409, "IN_USE", "used by other records"),
])
async def test_codes_and_messages(kind, status, code, words):
    r = await _call("GET", f"/t/raise/{kind}")
    body = r.json()
    assert r.status_code == status and body["code"] == code and words in body["message"]
    assert body["request_id"] == "req-12345678abcd"


@pytest.mark.asyncio
async def test_duplicate_never_echoes_the_other_records_values():
    body = (await _call("GET", "/t/raise/dup")).json()
    assert "SECRET-OTHER-SKU" not in str(body) and "tenant" not in str(body)
    assert body["field_errors"] == {"sku": ["This SKU is already in use."]}


@pytest.mark.asyncio
async def test_field_errors_from_business_rules_reach_the_client():
    body = (await _call("GET", "/t/raise/fields")).json()
    assert body["code"] == "VALIDATION_ERROR"
    assert body["field_errors"] == {"end_date": ["End date cannot be earlier than the start date."]}


@pytest.mark.asyncio
async def test_unexpected_failure_hides_internals_and_gives_a_reference():
    r = await _call("GET", "/t/raise/boom")
    body = r.json()
    assert r.status_code == 500 and body["code"] == "SERVER_ERROR"
    assert "SELECT" not in r.text and "secret" not in r.text
    assert "req-1234" in body["message"]


@pytest.mark.asyncio
async def test_unknown_route_uses_the_envelope():
    r = await _call("GET", "/nope")
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND" and r.json()["success"] is False


def test_labels_and_other_constraints():
    assert field_label("selling_price") == "Selling price"
    assert field_label("supplier_id") == "Supplier"
    assert field_label("sku") == "SKU"
    assert field_label("good_qty") == "Good quantity"
    assert integrity_message(_integrity("23502", 'null value in column "name" violates not-null constraint'))[2] == "Name is required."
    assert integrity_message(_integrity("23514", "check"))[0] == 422
    assert integrity_message(_integrity("23505", "duplicate key value"))[1] == "DUPLICATE"
