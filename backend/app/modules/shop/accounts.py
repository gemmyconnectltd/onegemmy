"""Pesaa Shop customer accounts: one login per business shop (never a staff login), linked to that business's Customer record.

- Sign in with phone or email + password, or with a 6-digit code sent to the phone by WhatsApp (Pesaa's WhatsApp line). A code is kept
  only as a hash, lasts 10 minutes, allows 5 tries, and at most 3 are sent per phone in 10 minutes.
- The token is a JWT of type "shop_customer" for one business: staff endpoints refuse it (they accept only type "access"), and a
  shop refuses another shop's token.
"""
import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from jose import jwt
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import ConflictError, NotFoundError, UnauthorizedError, ValidationError
from app.core.logging import get_logger
from app.core.security import (
    decode_token,
    hash_password,
    validate_password_strength,
    verify_password,
)
from app.modules.shop.models import ShopCustomerAccount, ShopCustomerAddress, ShopLoginCode
from app.modules.shop.service import _clean_phone, customer_for

log = get_logger("shop.accounts")
TOKEN_TYPE = "shop_customer"
TOKEN_DAYS = 30
CODE_MINUTES, CODE_TRIES, CODES_PER_WINDOW = 10, 5, 3
WRONG = "Wrong phone, email or password"


def token_for(account: ShopCustomerAccount) -> str:
    payload: dict[str, Any] = {"sub": str(account.id), "tid": str(account.tenant_id), "type": TOKEN_TYPE,
                               "iat": datetime.now(UTC), "exp": datetime.now(UTC) + timedelta(days=TOKEN_DAYS)}
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


async def account_from_token(db: AsyncSession, tenant, token: str | None) -> ShopCustomerAccount:
    payload = decode_token(token or "")
    if not payload or payload.get("type") != TOKEN_TYPE or payload.get("tid") != str(tenant.id):
        raise UnauthorizedError("Sign in to continue")
    try:
        account = await db.get(ShopCustomerAccount, uuid.UUID(str(payload.get("sub"))))
    except ValueError:
        account = None
    if account is None or account.tenant_id != tenant.id or not account.is_active:
        raise UnauthorizedError("Sign in to continue")
    return account


def me(account: ShopCustomerAccount) -> dict:
    return {"id": str(account.id), "full_name": account.full_name, "phone": account.phone, "email": account.email,
            "has_password": bool(account.password_hash)}


def _session(account: ShopCustomerAccount) -> dict:
    return {"token": token_for(account), "account": me(account)}


async def _by_phone(db: AsyncSession, tenant_id: uuid.UUID, phone: str) -> ShopCustomerAccount | None:
    return (await db.execute(select(ShopCustomerAccount).where(ShopCustomerAccount.tenant_id == tenant_id,
                                                               ShopCustomerAccount.phone == phone))).scalar_one_or_none()


async def _by_email(db: AsyncSession, tenant_id: uuid.UUID, email: str) -> ShopCustomerAccount | None:
    return (await db.execute(select(ShopCustomerAccount).where(ShopCustomerAccount.tenant_id == tenant_id,
                                                               func.lower(ShopCustomerAccount.email) == email.lower()))).scalar_one_or_none()


async def _create(db: AsyncSession, tenant, full_name: str, phone: str, email: str | None, password: str | None) -> ShopCustomerAccount:
    if await _by_phone(db, tenant.id, phone) is not None:
        raise ConflictError("An account with this phone number already exists. Sign in instead.")
    if email and await _by_email(db, tenant.id, email) is not None:
        raise ConflictError("An account with this email already exists. Sign in instead.")
    customer = await customer_for(db, tenant.id, full_name, phone, email, None)
    account = ShopCustomerAccount(tenant_id=tenant.id, customer_id=customer.id, full_name=full_name, phone=phone, email=email,
                                  password_hash=hash_password(password) if password else None, last_login_at=datetime.now(UTC))
    db.add(account)
    await db.commit()
    return account


async def register(db: AsyncSession, tenant, data) -> dict:
    validate_password_strength(data.password)
    account = await _create(db, tenant, data.full_name, _clean_phone(data.phone), (data.email or None), data.password)
    return _session(account)


async def login(db: AsyncSession, tenant, identifier: str, password: str) -> dict:
    ident = (identifier or "").strip()
    account = await _by_email(db, tenant.id, ident) if "@" in ident else None
    if account is None and "@" not in ident:
        try:
            account = await _by_phone(db, tenant.id, _clean_phone(ident))
        except ValidationError:
            account = None
    if account is None or not account.is_active or not account.password_hash or not verify_password(password, account.password_hash):
        raise UnauthorizedError(WRONG)
    account.last_login_at = datetime.now(UTC)
    await db.commit()
    return _session(account)


def _hash(tenant_id: uuid.UUID, phone: str, code: str) -> str:
    return hmac.new(settings.SECRET_KEY.encode(), f"shop-code:{tenant_id}:{phone}:{code}".encode(), hashlib.sha256).hexdigest()


async def _send_whatsapp(db: AsyncSession, phone: str, text: str, key: str) -> bool:
    try:
        from app.modules.support import openwa
        await openwa.send_text(db, openwa.chat_id_for(phone, phone), text, key)
        return True
    except Exception as exc:  # noqa: BLE001 - any gateway failure means "not sent"; the caller says so
        log.warning("shop.code.not_sent", extra={"_extra_fields": {"reason": str(exc)[:200]}})
        return False


async def request_code(db: AsyncSession, tenant, phone_raw: str) -> dict:
    phone = _clean_phone(phone_raw)
    since = datetime.now(UTC) - timedelta(minutes=CODE_MINUTES)
    recent = (await db.execute(select(func.count()).select_from(ShopLoginCode).where(
        ShopLoginCode.tenant_id == tenant.id, ShopLoginCode.phone == phone, ShopLoginCode.created_at >= since))).scalar_one()
    if recent >= CODES_PER_WINDOW:
        raise ValidationError("Too many codes asked for. Wait a few minutes, or sign in with your password.")
    code = f"{secrets.randbelow(10**6):06d}"
    row = ShopLoginCode(tenant_id=tenant.id, phone=phone, code_hash=_hash(tenant.id, phone, code),
                        expires_at=datetime.now(UTC) + timedelta(minutes=CODE_MINUTES))
    db.add(row)
    await db.flush()
    sent = await _send_whatsapp(db, phone, f"Your {tenant.name} sign-in code is {code}. It expires in {CODE_MINUTES} minutes. "
                                           "Don't share it with anyone.", f"shop-code-{row.id}")
    local = settings.ENVIRONMENT == "local"
    if not sent and not local:
        await db.rollback()
        raise ValidationError("We couldn't send a code right now. Sign in with your password, or try again later.")
    await db.commit()
    out: dict = {"sent_to": phone, "channel": "whatsapp" if sent else None,
                 "exists": await _by_phone(db, tenant.id, phone) is not None}
    if local and not sent:
        out["dev_code"] = code  # development only: no WhatsApp line here, so the code is shown to the tester
    return out


async def verify_code(db: AsyncSession, tenant, phone_raw: str, code: str, full_name: str | None) -> dict:
    phone = _clean_phone(phone_raw)
    row = (await db.execute(select(ShopLoginCode).where(
        ShopLoginCode.tenant_id == tenant.id, ShopLoginCode.phone == phone, ShopLoginCode.used_at.is_(None),
        ShopLoginCode.expires_at > datetime.now(UTC)).order_by(ShopLoginCode.created_at.desc()).limit(1).with_for_update())).scalar_one_or_none()
    if row is None or row.attempts >= CODE_TRIES:
        raise UnauthorizedError("This code has expired. Ask for a new one.")
    if not hmac.compare_digest(row.code_hash, _hash(tenant.id, phone, (code or "").strip())):
        row.attempts += 1
        await db.commit()
        raise UnauthorizedError("Wrong code. Check the message and try again.")
    account = await _by_phone(db, tenant.id, phone)
    if account is not None and not account.is_active:
        raise UnauthorizedError("This account is closed. Contact the shop.")
    if account is None:
        if not (full_name or "").strip():
            # The code stays valid: the shop asks for a name and sends it again.
            raise ValidationError("No account uses this phone yet. Enter your name to create one.")
        row.used_at = datetime.now(UTC)
        account = await _create(db, tenant, full_name.strip(), phone, None, None)
        return _session(account)
    row.used_at = datetime.now(UTC)
    account.last_login_at = datetime.now(UTC)
    await db.commit()
    return _session(account)


async def update_profile(db: AsyncSession, account: ShopCustomerAccount, data) -> dict:
    if data.email is not None:
        email = data.email.strip() or None
        if email and email.lower() != (account.email or "").lower():
            other = await _by_email(db, account.tenant_id, email)
            if other is not None and other.id != account.id:
                raise ConflictError("Another account uses this email")
        account.email = email
    if data.full_name:
        account.full_name = data.full_name
    if data.new_password:
        if account.password_hash and not verify_password(data.current_password or "", account.password_hash):
            raise ValidationError("Your current password is wrong")
        validate_password_strength(data.new_password)
        account.password_hash = hash_password(data.new_password)
    await db.commit()
    return me(account)


# ── Saved addresses ─────────────────────────────────────────────────────────────────────────────────────────────────

def _address(a: ShopCustomerAddress) -> dict:
    return {"id": str(a.id), "label": a.label, "address": a.address, "city": a.city, "instructions": a.instructions, "is_default": a.is_default}


async def addresses(db: AsyncSession, account: ShopCustomerAccount) -> list[dict]:
    rows = (await db.execute(select(ShopCustomerAddress).where(ShopCustomerAddress.account_id == account.id)
                             .order_by(ShopCustomerAddress.is_default.desc(), ShopCustomerAddress.created_at))).scalars().all()
    return [_address(a) for a in rows]


async def _own(db: AsyncSession, account: ShopCustomerAccount, address_id: uuid.UUID) -> ShopCustomerAddress:
    row = await db.get(ShopCustomerAddress, address_id)
    if row is None or row.account_id != account.id:
        raise NotFoundError("Address not found")
    return row


async def _only_default(db: AsyncSession, account: ShopCustomerAccount, keep: uuid.UUID) -> None:
    await db.execute(update(ShopCustomerAddress).where(ShopCustomerAddress.account_id == account.id, ShopCustomerAddress.id != keep)
                     .values(is_default=False))


async def save_address(db: AsyncSession, account: ShopCustomerAccount, data, address_id: uuid.UUID | None = None) -> list[dict]:
    if address_id is None:
        count = (await db.execute(select(func.count()).select_from(ShopCustomerAddress).where(ShopCustomerAddress.account_id == account.id))).scalar_one()
        if count >= 10:
            raise ValidationError("You can keep up to 10 addresses. Remove one first.")
        row = ShopCustomerAddress(tenant_id=account.tenant_id, account_id=account.id, address=data.address, city=data.city)
        db.add(row)
        first = count == 0
    else:
        row = await _own(db, account, address_id)
        first = False
    row.label, row.address, row.city, row.instructions = data.label, data.address, data.city, data.instructions
    row.is_default = bool(data.is_default or first)
    await db.flush()
    if row.is_default:
        await _only_default(db, account, row.id)
    await db.commit()
    return await addresses(db, account)


async def delete_address(db: AsyncSession, account: ShopCustomerAccount, address_id: uuid.UUID) -> list[dict]:
    row = await _own(db, account, address_id)
    was_default = row.is_default
    await db.delete(row)
    await db.flush()
    if was_default:
        nxt = (await db.execute(select(ShopCustomerAddress).where(ShopCustomerAddress.account_id == account.id)
                                .order_by(ShopCustomerAddress.created_at).limit(1))).scalar_one_or_none()
        if nxt is not None:
            nxt.is_default = True
    await db.commit()
    return await addresses(db, account)
