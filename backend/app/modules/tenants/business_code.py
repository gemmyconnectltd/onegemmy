"""The one place a PESAA Business Identification Code is made: PSA-YYYYMMDD-XXXX.

- PSA: the fixed PESAA prefix.
- YYYYMMDD: the registration day on PESAA's clock (CODE_TIMEZONE, Africa/Kigali), the same for every business wherever it is.
- XXXX: that day's sequence, 0001 upward, from business_code_sequences. The counter row is incremented atomically inside the
  registration's own transaction (INSERT … ON CONFLICT DO UPDATE … RETURNING): it stays locked until that transaction ends, so
  concurrent registrations queue for the number instead of sharing it, and a failed registration rolls its number back.
  Never a COUNT of businesses.

Every issued code is written to business_code_registry, kept forever: deleting, archiving or suspending a business never frees it.
The tenants table has a UNIQUE NOT NULL constraint on the code and a trigger that refuses any change once set.

Over 9,999 registrations on one day the registration is refused with a clear error and logged: a code is never malformed
(five digits) or duplicated. The counter is not advanced by a refused registration.

Codes are issued automatically by a listener on every new Tenant row, so every creation path (sign-up, Super Admin, scripts)
gets one and nobody can type one in. The code is a label for people: it never grants access to anything.
"""
from __future__ import annotations

import re
import uuid
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import event, text

from app.core.logging import get_logger

log = get_logger("tenants.business_code")

PREFIX = "PSA"
CODE_TIMEZONE = ZoneInfo("Africa/Kigali")
DAILY_LIMIT = 9999
CODE_RE = re.compile(r"^PSA-(\d{8})-(\d{4})$")


class BusinessCodeExhausted(RuntimeError):
    """More than 9,999 businesses registered on one day: refused rather than issue a malformed or duplicate code."""


def registration_day(moment: datetime | None = None) -> date:
    """The registration day on PESAA's clock."""
    moment = moment or datetime.now(UTC)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(CODE_TIMEZONE).date()


def format_code(day: date, number: int) -> str:
    if not 1 <= number <= DAILY_LIMIT:
        raise BusinessCodeExhausted(f"No Business Identification Code left for {day:%d %b %Y} (limit {DAILY_LIMIT} a day)")
    return f"{PREFIX}-{day:%Y%m%d}-{number:04d}"


def is_code(value: str | None) -> bool:
    return bool(value and CODE_RE.match(value.strip().upper()))


_NEXT = text(
    "INSERT INTO business_code_sequences (day, last_number) VALUES (:day, 1) "
    "ON CONFLICT (day) DO UPDATE SET last_number = business_code_sequences.last_number + 1 "
    "WHERE business_code_sequences.last_number < :limit "
    "RETURNING last_number")
_REGISTER = text(
    "INSERT INTO business_code_registry (code, tenant_id, business_name, registration_day, source, note) "
    "VALUES (:code, :tenant_id, :name, :day, :source, :note)")


def allocate(connection, *, tenant_id, name: str | None, day: date, source: str = "registration", note: str | None = None) -> str:
    """Take the next number for `day` and record the code in the registry, on the caller's connection and transaction."""
    number = connection.execute(_NEXT, {"day": day, "limit": DAILY_LIMIT}).scalar()
    if number is None:  # the counter is at the limit: the WHERE refused the increment
        log.error("business_code.exhausted", extra={"_extra_fields": {"day": day.isoformat()}})
        raise BusinessCodeExhausted(f"No Business Identification Code left for {day:%d %b %Y} (limit {DAILY_LIMIT} a day). Try again tomorrow.")
    code = format_code(day, int(number))
    connection.execute(_REGISTER, {"code": code, "tenant_id": tenant_id, "name": name, "day": day, "source": source, "note": note})
    log.info("business_code.issued", extra={"_extra_fields": {"code": code, "tenant_id": str(tenant_id), "source": source}})
    return code


def _issue_on_insert(mapper, connection, target) -> None:
    if getattr(target, "business_code", None):
        # A code set by hand is refused: codes come only from the counter (the registry would not know it).
        raise ValueError("A Business Identification Code is issued by PESAA, never set by hand")
    if target.id is None:
        target.id = uuid.uuid4()  # the column default runs after this hook: the registry records the real id
    target.business_code = allocate(connection, tenant_id=target.id, name=target.name, day=registration_day(target.created_at))


def install() -> None:
    from app.modules.tenants.models.tenant import Tenant
    if not event.contains(Tenant, "before_insert", _issue_on_insert):
        event.listen(Tenant, "before_insert", _issue_on_insert)


install()
