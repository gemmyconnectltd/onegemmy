"""The business events that notify people, with their defaults. A business overrides any of them in Settings → Notifications
(``NotificationRule``). Roles are role names; "Owner" means the business owner(s). An event with
an `industry` is listed only for businesses of that industry."""

CATEGORIES = ("approvals", "pos", "inventory", "pricing", "finance", "purchasing", "sales", "system")
OWNER = "Owner"
MANAGERS = [OWNER, "Owner/CEO", "General Manager", "Operations Manager"]

EVENTS: dict[str, dict] = {
    "approval.requested": {"category": "approvals", "label": "Approval requested", "severity": "warning", "email": True, "roles": [],
                           "note": "Sent to everyone who may approve that kind of request."},
    "approval.decided": {"category": "approvals", "label": "Request approved or rejected", "severity": "info", "email": True, "roles": [],
                         "note": "Sent to the person who asked."},
    "expense.submitted": {"category": "finance", "label": "Expense waiting for approval", "severity": "warning", "email": True, "roles": MANAGERS},
    "expense.decided": {"category": "finance", "label": "Expense approved or rejected", "severity": "info", "email": False, "roles": [],
                        "note": "Sent to the person who recorded it."},
    "expense.paid": {"category": "finance", "label": "Expense paid", "severity": "info", "email": False, "roles": MANAGERS},
    "expense.reversed": {"category": "finance", "label": "Expense reversed", "severity": "warning", "email": False, "roles": MANAGERS},
    "inventory.low_stock": {"category": "inventory", "label": "Low stock", "severity": "warning", "email": False,
                            "roles": ["Operations Manager", "Inventory Manager", "Branch Manager"], "note": "At most once a day per product and branch."},
    "inventory.out_of_stock": {"category": "inventory", "label": "Out of stock", "severity": "critical", "email": True,
                               "roles": ["Operations Manager", "Inventory Manager", "Branch Manager"], "note": "At most once a day per product and branch."},
    "inventory.expired": {"category": "inventory", "label": "Medicine expired and still in stock", "severity": "critical", "email": True, "industry": "Pharmacy",
                          "roles": [OWNER, "Operations Manager", "Inventory Manager", "Branch Manager"], "note": "At most once a day."},
    "inventory.expiring": {"category": "inventory", "label": "Medicine expiring within 30 days", "severity": "warning", "email": False, "industry": "Pharmacy",
                           "roles": [OWNER, "Operations Manager", "Inventory Manager", "Branch Manager"], "note": "At most once a week."},
    "inventory.disposal_requested": {"category": "inventory", "label": "Disposal of medicine waiting for approval", "severity": "warning", "email": False,
                                     "industry": "Pharmacy", "roles": [OWNER, "Operations Manager", "Inventory Manager", "Branch Manager"]},
    "transfer.requested": {"category": "inventory", "label": "Stock transfer requested", "severity": "info", "email": False,
                           "roles": ["Operations Manager", "Branch Manager"], "note": "Branch Managers of both branches."},
    "transfer.updated": {"category": "inventory", "label": "Stock dispatched, received or cancelled", "severity": "info", "email": False,
                         "roles": ["Operations Manager", "Branch Manager"], "note": "Branch Managers of both branches."},
    "pricing.branch_changed": {"category": "pricing", "label": "Branch price changed", "severity": "info", "email": False, "roles": [OWNER, "Operations Manager"]},
    "tax.approval": {"category": "finance", "label": "Tax rule, payment, adjustment or return waiting for approval", "severity": "warning", "email": True,
                     "roles": [OWNER, "Finance Manager", "Financial Controller"]},
    "tax.deadline": {"category": "finance", "label": "Tax filing or payment due soon or overdue", "severity": "warning", "email": True,
                     "roles": [OWNER, "Finance Manager", "Accountant", "Tax Officer"], "note": "Days before the deadline are set in Tax Management → Settings."},
    "cash.review": {"category": "finance", "label": "Retained cash waiting for review", "severity": "warning", "email": False, "roles": []},
}
