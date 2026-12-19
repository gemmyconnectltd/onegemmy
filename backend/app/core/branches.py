"""Branch membership checks for documents and company-wide operations."""
import uuid
from typing import Any

# Who sees and manages every branch even when a branch is set on them: the Owner, Admins and the Operations Manager. Everyone else
# sees only their own branches (anyone with no branch assigned still sees all).
OWNER_ROLES = ("owner", "owner/ceo", "admin")
ALL_BRANCH_ROLE_NAMES = ("Owner/CEO", "Operations Manager")


def sees_every_branch(user: Any) -> bool:
    """The Owner, Admins and the Operations Manager see every branch; everyone else sees only their own branches, on every screen
    including edit forms. Pesaa platform accounts (no business) are never limited."""
    if getattr(user, "tenant_id", None) is None:
        return True
    role = (getattr(user, "role", "") or "").strip().lower()
    if role in OWNER_ROLES or getattr(user, "role_name", None) in ALL_BRANCH_ROLE_NAMES:
        return True
    return bool(getattr(user, "is_superuser", False))


def has_branch_restriction(user: Any) -> bool:
    return getattr(user, "branch_ids", None) is not None or getattr(user, "branch_id", None) is not None


def visible_branches(user: Any, active: uuid.UUID | None) -> list[uuid.UUID] | None:
    """The branches a list should show: the workspace branch when one is chosen, otherwise the person's own branches when they are
    limited to some, otherwise None (every branch). Owners are never limited."""
    if active is not None:
        return [active]
    if sees_every_branch(user):
        return None
    ids = getattr(user, "branch_ids", None)
    if ids is None:
        ids = [user.branch_id] if getattr(user, "branch_id", None) else None
    return None if ids is None else [uuid.UUID(str(i)) for i in ids if i]


def branch_allowed(user: Any, branch_id: uuid.UUID | None) -> bool:
    assigned = getattr(user, "branch_ids", None)
    if assigned is not None:
        return branch_id is not None and str(branch_id) in {str(id) for id in assigned}
    return getattr(user, "branch_id", None) is None or user.branch_id == branch_id
