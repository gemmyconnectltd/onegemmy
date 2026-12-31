"""The everyday access every existing role was given as ticks (migration c7e1a3f5b9d2), for tests that model such a role."""
from app.core.permission_policy import BASELINE_PERMISSIONS, NEW_ROLE_PERMISSIONS
from app.modules.tenants.service.role import ensure_permissions_seeded


async def everyday(db, *extra):
    """Permission rows for the everyday ticks, plus any `extra` Permission rows."""
    rows = [p for p in await ensure_permissions_seeded(db) if p.name in BASELINE_PERMISSIONS]
    return list({p.name: p for p in [*rows, *extra]}.values())


async def viewing_and_selling(db):
    """What a new role starts with when it sells: view every module and every selling feature at the till, nothing else."""
    return [p for p in await ensure_permissions_seeded(db) if p.name in NEW_ROLE_PERMISSIONS]
