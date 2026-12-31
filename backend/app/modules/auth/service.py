import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.email import (
    send_password_reset_email,
    send_pending_signup_email,
    send_welcome_email,
)
from app.core.exceptions import ConflictError, NotFoundError, UnauthorizedError, ValidationError
from app.core.logging import get_logger
from app.core.security import (
    create_access_token,
    create_password_reset_token,
    create_refresh_token,
    decode_token,
    hash_password,
    validate_password_strength,
    verify_password,
)
from app.modules.audit.service import record_audit
from app.modules.auth.schemas import (
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    RegisterResponse,
    ResetPasswordRequest,
    TokenResponse,
    TokenUserInfo,
)
from app.modules.tenants.models import Tenant, User
from app.modules.tenants.repository import TenantRepository, UserRepository
from app.modules.tenants.routes.currency import SUPPORTED_CURRENCIES
from app.modules.traffic.classify import VISITOR_ID_RE

log = get_logger("auth")

_VALID_CURRENCY_CODES = {c["code"] for c in SUPPORTED_CURRENCIES}

SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def _build_user_info(user: User, permission_names: list[str] | None = None) -> TokenUserInfo:
    return TokenUserInfo(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        role_id=user.role_id,
        is_superuser=user.is_superuser,
        tenant_id=user.tenant_id,
        tenant_name=user.tenant.name if user.tenant else None,
        tenant_slug=user.tenant.slug if user.tenant else None,
        branch_ids=getattr(user, "branch_ids", None),
        branch_id=user.branch_id,
        branch_name=user.branch_rel.name if user.branch_rel else None,
        disabled_modules=[] if user.is_superuser else list(getattr(user, "disabled_modules", None) or []),
        must_change_password=bool(getattr(user, "must_change_password", False)),
        permissions=permission_names or [],
    )


def _build_token_claims(user: User) -> dict:
    return {
        "tenant_id": str(user.tenant_id) if user.tenant_id else None,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "role_id": str(user.role_id) if user.role_id else None,
        "is_superuser": user.is_superuser,
        "branch_id": str(user.branch_id) if user.branch_id else None,
        # Identity only, never a list that grows with modules or data (permissions, branch ids): with every permission the
        # token passed 8 KB and nginx refused the Authorization header (400 before the API, production incident Dec 2026).
        # The server authorises from the database on every request (core/deps.py); the apps read permissions and branches
        # from the login/refresh reply and /users/me. tests/test_token_size.py keeps the header under 2 KB.
    }


def _get_permission_names(user: User) -> list[str]:
    return user.permissions_names


def _issue_tokens(user: User) -> TokenResponse:
    permission_names = _get_permission_names(user)
    claims = _build_token_claims(user)
    user_info = _build_user_info(user, permission_names)

    refresh_claims = {}
    if user.tenant_id:
        refresh_claims["tenant_id"] = str(user.tenant_id)

    return TokenResponse(
        access_token=create_access_token(str(user.id), claims),
        refresh_token=create_refresh_token(str(user.id), refresh_claims),
        user=user_info,
    )


async def register(db: AsyncSession, data: RegisterRequest) -> RegisterResponse:
    log.info("auth.register.attempt", extra={"_extra_fields": {"email": data.email, "tenant_slug": data.tenant_slug}})

    if not data.full_name.strip():
        raise ValidationError("Full name is required")
    if not (data.tenant_name or "").strip():
        data.tenant_name = f"{data.full_name.strip().split()[0]}'s business"
    from app.modules.tenants.slug import allocate_slug
    validate_password_strength(data.password)
    normalized_slug = await allocate_slug(db, data.tenant_slug or data.tenant_name)

    existing_user = await UserRepository(db).get_by_email_global(data.email)
    if existing_user is not None:
        log.warning("auth.register.email_conflict", extra={"_extra_fields": {"email": data.email}})
        raise ConflictError("Email already registered")

    # Self-service signups are active at once: the owner is signed in and chooses a plan in onboarding
    # (billing.overview reports onboarding_required until a subscription exists). New businesses inherit
    # platform defaults, including Services.
    features: dict = {}

    tenant = Tenant(
        name=data.tenant_name,
        slug=normalized_slug,
        is_active=True,
        subscription_status="active",
        billing_required=True,
        features=features,
        country=data.country,
        # The frontend derives this from the selected country, but a public
        # unauthenticated endpoint never trusts client input at face value —
        # anything outside the platform's actual supported set falls back to
        # the model's own default (RWF) rather than storing a bogus code.
        currency=data.currency if data.currency in _VALID_CURRENCY_CODES else "RWF",
        phone=data.phone,
        business_type=data.business_type,
        industry=data.industry,
        business_category=data.business_category,
        employee_count=data.employee_count,
        business_location=data.business_location,
        heard_about=data.heard_about,
        referral_code=data.referral_code,
        attribution_visitor_id=data.visitor_id if data.visitor_id and VISITOR_ID_RE.match(data.visitor_id) else None,
        preferred_contact=data.preferred_contact,
    )
    tenant = await TenantRepository(db).save(tenant)

    user = User(
        tenant_id=tenant.id,
        email=data.email,
        hashed_password=hash_password(data.password),
        full_name=data.full_name,
        role="owner",
        is_superuser=True,
    )
    user = await UserRepository(db).save(user)
    await db.commit()

    from app.modules.tenants.service.branch import seed_default_branch
    from app.modules.tenants.service.department import seed_default_departments
    from app.modules.tenants.service.role import seed_default_roles

    await seed_default_departments(db, tenant.id)
    await seed_default_roles(db, tenant.id)
    await seed_default_branch(db, tenant.id, data.main_branch_name or "Main Branch")
    from app.modules.tax.rules import ensure_setup as setup_tax
    await setup_tax(db, tenant.id)  # VAT codes at today's rate, so the first sale already records its rule version
    await db.commit()

    # A new pending signup changes the admin dashboard's counts right away.
    from app.modules.admin.analytics import invalidate_analytics_cache

    invalidate_analytics_cache()

    log.info("auth.register.success", extra={"_extra_fields": {"user_id": str(user.id), "tenant_id": str(tenant.id)}})

    await send_welcome_email(to=user.email, full_name=user.full_name, tenant_name=tenant.name, tenant_slug=tenant.slug,
                             dashboard_url=f"{settings.FRONTEND_URL}/onboarding")

    # role == "superadmin" specifically — not just tenant_id is None +
    # is_superuser, which an orphaned ex-tenant-owner could also match
    # (see Tenant cascade-delete fix in tenants/service.py).
    superadmins = (await db.execute(
        select(User).where(User.tenant_id.is_(None), User.role == "superadmin")
    )).scalars().all()
    for admin in superadmins:
        await send_pending_signup_email(
            to=admin.email,
            tenant_name=tenant.name,
            tenant_slug=tenant.slug,
            review_url=f"{settings.FRONTEND_URL}/admin/tenants/{tenant.id}",
            owner_name=data.full_name,
            owner_email=data.email,
            phone=data.phone,
            preferred_contact=data.preferred_contact,
            sender="admin",
            approval=False,
        )

    # Signed in straight away: reload the owner with the role and permissions the token is built from.
    owner = await UserRepository(db).get_by_email(tenant.id, data.email)
    await record_audit(db, tenant_id=tenant.id, actor_user_id=owner.id, actor_name=owner.full_name or owner.email,
                       action="register", entity_type="tenant", entity_id=str(tenant.id), summary="Business signed up")
    await db.commit()
    tokens = _issue_tokens(owner)
    return RegisterResponse(pending_approval=False, tenant_slug=tenant.slug, business_code=tenant.business_code,
                            access_token=tokens.access_token, refresh_token=tokens.refresh_token, user=tokens.user)


async def login(db: AsyncSession, data: LoginRequest) -> TokenResponse:
    log.info("auth.login.attempt", extra={"_extra_fields": {"email": data.email}})

    if data.tenant_slug:
        tenant = await TenantRepository(db).get_by_slug(data.tenant_slug)
        if tenant is None:
            log.warning("auth.login.invalid_tenant", extra={"_extra_fields": {"tenant_slug": data.tenant_slug}})
            raise UnauthorizedError("Invalid credentials")
        user = await UserRepository(db).get_by_email(tenant.id, data.email)
    else:
        user = await UserRepository(db).get_by_email_global(data.email)

    if user is None or not verify_password(data.password, user.hashed_password):
        log.warning("auth.login.invalid_credentials", extra={"_extra_fields": {"email": data.email}})
        raise UnauthorizedError("Invalid credentials")
    if not user.is_active:
        log.warning("auth.login.inactive_user", extra={"_extra_fields": {"user_id": str(user.id)}})
        raise UnauthorizedError("User is inactive")
    if user.tenant is not None and not user.tenant.is_active:
        if user.tenant.subscription_status == "pending":
            raise UnauthorizedError("This account is awaiting activation")
        log.warning("auth.login.suspended_tenant", extra={"_extra_fields": {"user_id": str(user.id), "tenant_id": str(user.tenant_id)}})
        raise UnauthorizedError("This account has been suspended")

    log.info("auth.login.success", extra={"_extra_fields": {"user_id": str(user.id)}})
    # Stamped here so the users screen can show "last seen" without walking
    # the audit trail.
    user.last_login = datetime.now(UTC)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        actor_name=user.full_name or user.email,
        action="login",
        entity_type="user",
        entity_id=str(user.id),
        summary="User signed in",
    )
    await db.commit()
    return _issue_tokens(user)


async def refresh(db: AsyncSession, refresh_token: str) -> TokenResponse:
    log.info("auth.refresh.attempt")

    payload = decode_token(refresh_token)
    if payload is None or payload.get("type") != "refresh":
        log.warning("auth.refresh.invalid_token")
        raise UnauthorizedError("Invalid or expired refresh token")

    user_id = uuid.UUID(payload["sub"])
    tenant_id = payload.get("tenant_id")

    if tenant_id:
        user = await UserRepository(db).get_by_id_for_tenant(uuid.UUID(tenant_id), user_id)
    else:
        user = await UserRepository(db).get(user_id)

    if user is None or not user.is_active:
        log.warning("auth.refresh.invalid_user", extra={"_extra_fields": {"user_id": str(user_id)}})
        raise UnauthorizedError("Invalid refresh token")

    log.info("auth.refresh.success", extra={"_extra_fields": {"user_id": str(user.id)}})
    return _issue_tokens(user)


async def forgot_password(db: AsyncSession, data: ForgotPasswordRequest) -> dict:
    log.info("auth.forgot_password.attempt", extra={"_extra_fields": {"email": data.email}})

    user = await UserRepository(db).get_by_email_global(data.email)
    if user is None:
        return {"message": "If the email exists, a password reset link has been sent"}

    reset_token = create_password_reset_token(
        str(user.id),
        {"tenant_id": str(user.tenant_id) if user.tenant_id else ""},
    )
    reset_link = f"{settings.FRONTEND_URL}/reset-password?token={reset_token}"

    delivered = await send_password_reset_email(
        to=user.email,
        full_name=user.full_name,
        reset_link=reset_link,
    )

    log.info("auth.forgot_password.token_generated", extra={"_extra_fields": {"user_id": str(user.id), "delivered": delivered}})

    # Public response is identical whether or not the account exists (no
    # account-enumeration oracle). Locally/staging the email infra may be
    # unconfigured, so surface the link + delivery status there to keep the
    # flow testable — never in production.
    result = {"message": "If the email exists, a password reset link has been sent"}
    if not settings.is_production:
        result["debug_reset_link"] = reset_link
        result["debug_email_delivered"] = delivered
    return result


async def reset_password(db: AsyncSession, data: ResetPasswordRequest) -> None:
    log.info("auth.reset_password.attempt")

    validate_password_strength(data.new_password)

    payload = decode_token(data.token)
    if payload is None or payload.get("type") != "password_reset":
        log.warning("auth.reset_password.invalid_token")
        raise UnauthorizedError("Invalid or expired reset token")

    user_id = uuid.UUID(payload["sub"])
    tenant_id_str = payload.get("tenant_id") or ""

    if tenant_id_str:
        tenant_id = uuid.UUID(tenant_id_str)
        user = await UserRepository(db).get_by_id_for_tenant(tenant_id, user_id)
    else:
        user = await UserRepository(db).get(user_id)
    if user is None:
        raise NotFoundError("User not found")
    user.hashed_password = hash_password(data.new_password)
    await UserRepository(db).save(user)
    await db.commit()

    log.info("auth.reset_password.success", extra={"_extra_fields": {"user_id": str(user.id)}})


async def change_password(db: AsyncSession, user: User, data) -> None:
    log.info("auth.change_password.attempt", extra={"_extra_fields": {"user_id": str(user.id)}})

    if not verify_password(data.current_password, user.hashed_password):
        log.warning("auth.change_password.wrong_password", extra={"_extra_fields": {"user_id": str(user.id)}})
        raise UnauthorizedError("Current password is incorrect")
    validate_password_strength(data.new_password)

    user.hashed_password = hash_password(data.new_password)
    await UserRepository(db).save(user)
    await db.commit()

    log.info("auth.change_password.success", extra={"_extra_fields": {"user_id": str(user.id)}})
