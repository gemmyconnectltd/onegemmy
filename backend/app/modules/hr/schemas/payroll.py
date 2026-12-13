import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.modules.hr.schemas.employee import EmployeeRead


class PayrollCreate(BaseModel):
    employee_id: uuid.UUID
    period: str  # YYYY-MM
    base_salary: float = 0
    bonus: float = 0
    deductions: float = 0  # HR's own deductions (loans, advances…); PAYE and RSSB are added from the approved tax rules


class PayrollUpdate(BaseModel):
    base_salary: float | None = None
    bonus: float | None = None
    deductions: float | None = None
    status: str | None = None


class PayrollRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    employee_id: uuid.UUID
    employee: EmployeeRead | None
    period: str
    base_salary: float
    bonus: float
    deductions: float  # every deduction: HR's own plus PAYE and the employee's RSSB
    net_pay: float
    status: str
    other_deductions: float = 0
    paye: float = 0
    rssb_employee: float = 0
    rssb_employer: float = 0
    paye_code: str | None = None
    statutory_status: str = "not_configured"
    paid_at: datetime | None
    created_at: datetime | None = None
    updated_at: datetime | None = None
