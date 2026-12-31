import uuid

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.models import TimestampMixin, UUIDPKMixin


class User(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    # The person's own contact number. Distinct from Tenant.phone, which is
    # the business's main line (signup collects that one, see
    # app.modules.auth.schemas.RegisterRequest).
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    role: Mapped[str] = mapped_column(String(50), default="member")
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=True
    )
    role_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("roles.id", ondelete="SET NULL"), nullable=True
    )
    branch_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.id", ondelete="SET NULL"), nullable=True
    )
    branch_ids: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    # ERP modules switched off for this person on top of their role (None/[] = follow the role). Never applies to the owner.
    disabled_modules: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)

    # Platform administrators only: which Data Management actions this person may take (data:view, data:preview, ...). Empty means none.
    platform_permissions: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)

    department_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("departments.id", ondelete="SET NULL"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_superuser: Mapped[bool] = mapped_column(Boolean, default=False)
    # Set when a platform administrator gave this person a default password: they must choose their own at the next sign-in.
    must_change_password: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    # Stamped on every successful login so the users screen can show "last
    # seen" without scanning the audit trail.
    last_login: Mapped[object | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        # Every list/sort path on the users screen filters by tenant first.
        Index("ix_users_tenant_created", "tenant_id", "created_at"),
        Index("ix_users_tenant_active", "tenant_id", "is_active"),
        # Super-admin analytics: user growth per period.
        Index("ix_users_created_at", "created_at"),
    )

    tenant = relationship("Tenant", back_populates="users", lazy="select")
    role_rel = relationship("Role", back_populates="users", lazy="select", foreign_keys=[role_id])
    branch_rel = relationship("Branch", back_populates="users", lazy="select", foreign_keys=[branch_id])
    department_rel = relationship("Department", back_populates="users", lazy="select", foreign_keys=[department_id])

    @property
    def role_permissions_names(self) -> list[str]:
        """Explicit stored grants, used for actions outside baseline view/edit access."""
        # Captured once when the signed-in user is loaded (deps.get_current_user): a later commit or refresh in the same request
        # can expire the role relationship, and reading it again from a sync property would fail with MissingGreenlet (a 500).
        cached = self.__dict__.get("_role_permission_names")
        if cached is not None:
            return list(cached)
        if self.role_rel and self.role_rel.permissions:
            return [p.name for p in self.role_rel.permissions]
        return []

    def remember_permissions(self) -> None:
        """Keep this user's role permission names for the rest of the request (call while the role is loaded)."""
        self.__dict__["_role_permission_names"] = tuple(p.name for p in self.role_rel.permissions) if self.role_rel else ()
        self.__dict__["_role_name"] = self.role_rel.name if self.role_rel else None

    @property
    def role_name(self) -> str | None:
        """The name of this person's role (e.g. Operations Manager), as loaded with the signed-in user."""
        return self.__dict__.get("_role_name")

    @property
    def permissions_names(self) -> list[str]:
        from app.core.permission_policy import effective_permissions
        return effective_permissions(self.role_permissions_names,
            business_user=self.tenant_id is not None and bool(self.is_active), has_role=self.role_id is not None)
