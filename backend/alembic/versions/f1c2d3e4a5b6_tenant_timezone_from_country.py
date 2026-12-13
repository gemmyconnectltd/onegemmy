"""A business still on the default "UTC" time zone takes its country's (its country by name or code, else the one country using
its base currency), so its sale times read on its own clock. A business that chose a zone is untouched.

Revision ID: f1c2d3e4a5b6
Revises: e7b3f1a9c2d4
"""
import sqlalchemy as sa

from alembic import op
from app.core.country_timezones import COUNTRY_TIMEZONES

revision = "f1c2d3e4a5b6"
down_revision = "e7b3f1a9c2d4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    jurisdictions = bind.execute(sa.text("SELECT code, name, currency FROM tax_jurisdictions WHERE is_active")).all()
    by_country = {k.lower(): code for code, name, _ in jurisdictions for k in (code, name)}
    by_currency: dict[str, list[str]] = {}
    for code, _, currency in jurisdictions:
        by_currency.setdefault((currency or "").upper(), []).append(code)
    for tid, country, currency in bind.execute(sa.text("SELECT id, country, currency FROM tenants WHERE coalesce(timezone, 'UTC') = 'UTC'")).all():
        code = by_country.get((country or "").strip().lower())
        if code is None and len(by_currency.get((currency or "").upper(), [])) == 1:
            code = by_currency[(currency or "").upper()][0]
        zone = COUNTRY_TIMEZONES.get((code or "").upper())
        if zone:
            bind.execute(sa.text("UPDATE tenants SET timezone = :zone WHERE id = :id"), {"zone": zone, "id": tid})


def downgrade() -> None:
    pass  # a time zone taken from the country is the right one; nothing records which were defaulted
