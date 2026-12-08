"""Common expense categories: offered with what the business already has, added once, never duplicated (any letter case)."""
import pytest

from app.core.exceptions import ValidationError
from app.modules.accounting.models.expense import ExpenseCategory
from app.modules.accounting.service import expense_workspace as service
from tests.test_notification_center import setup
from tests.test_request_lifecycle import fresh

pytestmark = pytest.mark.db


async def test_common_categories_are_added_once(db):
    s = await setup(db)
    db.add(ExpenseCategory(tenant_id=s.t.id, name="rent", description="Our own"))
    await db.flush()
    owner = await fresh(db, s.owner)
    listing = {c["name"]: c["exists"] for c in await service.common_categories(db, owner)}
    assert listing["Rent"] is True and listing["Fuel"] is False
    result = await service.add_common_categories(db, owner, ["Rent", "Fuel", "Fuel", "Electricity"])
    assert result == {"added": ["Fuel", "Electricity"], "skipped": ["Rent"]}
    again = await service.add_common_categories(db, await fresh(db, s.owner), ["Fuel"])
    assert again["added"] == []
    with pytest.raises(ValidationError, match="common list"):
        await service.add_common_categories(db, await fresh(db, s.owner), ["Made up"])
