"""Pesaa Shop endpoints.

- /public/shop/{slug}/…: the shop itself, no staff login; everything is scoped to the shop named in the path (service.py). Customer
  endpoints take the shop customer's own token (accounts.py), valid for that shop only.
- /shop/…: the business's own settings, for signed-in staff (merchant.py).
"""
import hmac
import uuid
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Query
from pydantic import BaseModel, EmailStr, Field, StringConstraints

from app.core.deps import CurrentUser, DbSession, require_permission
from app.core.exceptions import ForbiddenError, NotFoundError
from app.core.rate_limit import rate_limit
from app.core.response import paginated_response, success_response
from app.modules.shop import accounts, merchant, service

router = APIRouter(prefix="/public/shop", tags=["Pesaa Shop"])
merchant_router = APIRouter(prefix="/shop", tags=["Pesaa Shop settings"])

Text = Annotated[str, StringConstraints(strip_whitespace=True)]
READ = [Depends(rate_limit("shop-read", 240, 60))]


class CartLine(BaseModel):
    product_id: uuid.UUID
    variant_id: uuid.UUID | None = None
    packaging_id: uuid.UUID | None = None
    quantity: float = Field(gt=0, le=10000, allow_inf_nan=False)


class Quote(BaseModel):
    method: Literal["delivery", "pickup"] = "delivery"
    items: list[CartLine] = Field(min_length=1, max_length=50)


class Checkout(Quote):
    # One id per checkout, made by the shop: sending the same checkout again returns the same order.
    checkout_id: uuid.UUID
    full_name: Text = Field(min_length=2, max_length=120)
    phone: Text = Field(min_length=7, max_length=30)
    email: EmailStr | None = None
    delivery_address: Text | None = Field(default=None, max_length=300)
    city: Text | None = Field(default=None, max_length=100)
    instructions: Text | None = Field(default=None, max_length=500)


class Register(BaseModel):
    full_name: Text = Field(min_length=2, max_length=120)
    phone: Text = Field(min_length=7, max_length=30)
    email: EmailStr | None = None
    password: str = Field(min_length=8, max_length=128)


class Login(BaseModel):
    identifier: Text = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class CodeRequest(BaseModel):
    phone: Text = Field(min_length=7, max_length=30)


class CodeLogin(CodeRequest):
    code: Text = Field(min_length=6, max_length=6)
    full_name: Text | None = Field(default=None, max_length=120)


class Profile(BaseModel):
    full_name: Text | None = Field(default=None, min_length=2, max_length=120)
    email: Text | None = Field(default=None, max_length=255)
    current_password: str | None = Field(default=None, max_length=128)
    new_password: str | None = Field(default=None, min_length=8, max_length=128)


class Address(BaseModel):
    label: Text | None = Field(default=None, max_length=60)
    address: Text = Field(min_length=3, max_length=300)
    city: Text = Field(min_length=2, max_length=100)
    instructions: Text | None = Field(default=None, max_length=500)
    is_default: bool = False


async def _account(slug: str, db, authorization: str | None):
    tenant = await service.shop_tenant(db, slug)
    token = authorization.split(" ", 1)[1] if authorization and authorization.lower().startswith("bearer ") else None
    return tenant, await accounts.account_from_token(db, tenant, token)


async def _maybe_account(tenant, db, authorization: str | None):
    if not authorization:
        return None
    return await accounts.account_from_token(db, tenant, authorization.split(" ", 1)[-1])


# ── Shop and catalogue ──────────────────────────────────────────────────────────────────────────────────────────────

@router.get("/{slug}", dependencies=READ)
async def shop(slug: str, db: DbSession):
    tenant = await service.shop_tenant(db, slug)
    return success_response(data={**await service.business(db, tenant), "categories": await service.categories(db, tenant)})


@router.get("/{slug}/home", dependencies=READ)
async def home(slug: str, db: DbSession):
    tenant = await service.shop_tenant(db, slug)
    return success_response(data=await service.home(db, tenant))


@router.get("/{slug}/products", dependencies=READ)
async def products(slug: str, db: DbSession, q: str | None = Query(None, max_length=100), category_id: uuid.UUID | None = None,
                   ids: list[uuid.UUID] | None = Query(None, max_length=50), min_price: float | None = Query(None, ge=0),
                   max_price: float | None = Query(None, ge=0), in_stock: bool = False, featured: bool = False,
                   sort: Literal["newest", "price_asc", "price_desc", "name"] = "newest",
                   page: int = Query(1, ge=1), per_page: int = Query(24, ge=1, le=60)):
    tenant = await service.shop_tenant(db, slug)
    items, total = await service.products(db, tenant, q=q, category_id=category_id, ids=ids, min_price=min_price, max_price=max_price,
                                          in_stock=in_stock, featured=featured, sort=sort, offset=(page - 1) * per_page, limit=per_page)
    return paginated_response(items=items, total=total, page=page, page_size=per_page)


@router.get("/{slug}/products/{product_id}", dependencies=READ)
async def product(slug: str, product_id: uuid.UUID, db: DbSession):
    tenant = await service.shop_tenant(db, slug)
    return success_response(data=await service.product(db, tenant, product_id))


@router.get("/{slug}/recommended", dependencies=READ)
async def recommended(slug: str, db: DbSession, ids: list[uuid.UUID] = Query(..., max_length=50)):
    tenant = await service.shop_tenant(db, slug)
    return success_response(data=await service.related(db, tenant, ids, limit=8))


# ── Checkout and orders ─────────────────────────────────────────────────────────────────────────────────────────────

@router.post("/{slug}/quote", dependencies=[Depends(rate_limit("shop-quote", 60, 60))])
async def quote(slug: str, data: Quote, db: DbSession):
    tenant = await service.shop_tenant(db, slug)
    return success_response(data=await service.quote(db, tenant, data.items, data.method))


@router.post("/{slug}/orders", dependencies=[Depends(rate_limit("shop-order", 10, 60))])
async def place_order(slug: str, data: Checkout, db: DbSession, authorization: str | None = Header(None)):
    tenant = await service.shop_tenant(db, slug)
    account = await _maybe_account(tenant, db, authorization)
    return success_response(data=await service.place_order(db, tenant, data, account), message="Order placed")


@router.get("/{slug}/orders/{order_id}", dependencies=READ)
async def order(slug: str, order_id: uuid.UUID, t: str, db: DbSession):
    tenant = await service.shop_tenant(db, slug)
    if not hmac.compare_digest(t, service.order_token(tenant.id, order_id)):
        raise NotFoundError("Order not found")
    return success_response(data=await service.order_view(db, tenant, order_id))


# ── Customer accounts ───────────────────────────────────────────────────────────────────────────────────────────────

@router.post("/{slug}/account/register", dependencies=[Depends(rate_limit("shop-auth", 10, 60))])
async def register(slug: str, data: Register, db: DbSession):
    tenant = await service.shop_tenant(db, slug)
    return success_response(data=await accounts.register(db, tenant, data), message="Account created")


@router.post("/{slug}/account/login", dependencies=[Depends(rate_limit("shop-auth", 10, 60))])
async def login(slug: str, data: Login, db: DbSession):
    tenant = await service.shop_tenant(db, slug)
    return success_response(data=await accounts.login(db, tenant, data.identifier, data.password))


@router.post("/{slug}/account/code", dependencies=[Depends(rate_limit("shop-code", 5, 600))])
async def request_code(slug: str, data: CodeRequest, db: DbSession):
    tenant = await service.shop_tenant(db, slug)
    return success_response(data=await accounts.request_code(db, tenant, data.phone), message="Code sent")


@router.post("/{slug}/account/code/verify", dependencies=[Depends(rate_limit("shop-auth", 10, 60))])
async def verify_code(slug: str, data: CodeLogin, db: DbSession):
    tenant = await service.shop_tenant(db, slug)
    return success_response(data=await accounts.verify_code(db, tenant, data.phone, data.code, data.full_name))


@router.get("/{slug}/account", dependencies=READ)
async def get_me(slug: str, db: DbSession, authorization: str | None = Header(None)):
    _, account = await _account(slug, db, authorization)
    return success_response(data=accounts.me(account))


@router.patch("/{slug}/account", dependencies=[Depends(rate_limit("shop-auth", 10, 60))])
async def update_me(slug: str, data: Profile, db: DbSession, authorization: str | None = Header(None)):
    _, account = await _account(slug, db, authorization)
    return success_response(data=await accounts.update_profile(db, account, data), message="Saved")


@router.get("/{slug}/account/orders", dependencies=READ)
async def my_orders(slug: str, db: DbSession, authorization: str | None = Header(None)):
    tenant, account = await _account(slug, db, authorization)
    return success_response(data=await service.account_orders(db, tenant, account.id))


@router.get("/{slug}/account/addresses", dependencies=READ)
async def my_addresses(slug: str, db: DbSession, authorization: str | None = Header(None)):
    _, account = await _account(slug, db, authorization)
    return success_response(data=await accounts.addresses(db, account))


@router.post("/{slug}/account/addresses", dependencies=READ)
async def add_address(slug: str, data: Address, db: DbSession, authorization: str | None = Header(None)):
    _, account = await _account(slug, db, authorization)
    return success_response(data=await accounts.save_address(db, account, data), message="Address saved")


@router.put("/{slug}/account/addresses/{address_id}", dependencies=READ)
async def edit_address(slug: str, address_id: uuid.UUID, data: Address, db: DbSession, authorization: str | None = Header(None)):
    _, account = await _account(slug, db, authorization)
    return success_response(data=await accounts.save_address(db, account, data, address_id), message="Address saved")


@router.delete("/{slug}/account/addresses/{address_id}", dependencies=READ)
async def remove_address(slug: str, address_id: uuid.UUID, db: DbSession, authorization: str | None = Header(None)):
    _, account = await _account(slug, db, authorization)
    return success_response(data=await accounts.delete_address(db, account, address_id), message="Address removed")


# ── The business's own settings (staff) ─────────────────────────────────────────────────────────────────────────────

class SettingsIn(BaseModel):
    is_visible: bool | None = None
    description: Text | None = Field(default=None, max_length=2000)
    banner_title: Text | None = Field(default=None, max_length=120)
    banner_text: Text | None = Field(default=None, max_length=300)
    contact_phone: Text | None = Field(default=None, max_length=50)
    contact_email: Text | None = Field(default=None, max_length=255)
    contact_address: Text | None = Field(default=None, max_length=500)
    delivery_enabled: bool | None = None
    delivery_fee: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    delivery_note: Text | None = Field(default=None, max_length=300)
    pickup_enabled: bool | None = None
    pickup_branch_id: uuid.UUID | None = None
    pickup_note: Text | None = Field(default=None, max_length=300)
    policies: Text | None = Field(default=None, max_length=5000)


class ProductsIn(BaseModel):
    product_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)
    sell_online: bool | None = None
    featured_online: bool | None = None


async def _tenant(db, user):
    from app.modules.tenants.models import Tenant
    tenant = await db.get(Tenant, user.tenant_id)
    if tenant is None:
        raise ForbiddenError("No business")
    return tenant


@merchant_router.get("/settings")
async def get_settings(db: DbSession, user: CurrentUser):
    return success_response(data=await merchant.get_settings(db, await _tenant(db, user)))


@merchant_router.put("/settings", dependencies=[Depends(require_permission("tenants:update"))])
async def put_settings(data: SettingsIn, db: DbSession, user: CurrentUser):
    return success_response(data=await merchant.save_settings(db, await _tenant(db, user), user.id, data), message="Shop settings saved")


@merchant_router.get("/products", dependencies=[Depends(require_permission("items:read"))])
async def merchant_products(db: DbSession, user: CurrentUser, q: str | None = Query(None, max_length=100),
                            only: Literal["online", "hidden", "featured"] | None = None,
                            page: int = Query(1, ge=1), per_page: int = Query(25, ge=1, le=100)):
    items, total = await merchant.list_products(db, user.tenant_id, q=q, only=only, offset=(page - 1) * per_page, limit=per_page)
    return paginated_response(items=items, total=total, page=page, page_size=per_page)


@merchant_router.patch("/products", dependencies=[Depends(require_permission("tenants:update"))])  # part of the shop settings
async def merchant_set_products(data: ProductsIn, db: DbSession, user: CurrentUser):
    changed = await merchant.set_products(db, user.tenant_id, data.product_ids, data.sell_online, data.featured_online)
    return success_response(data={"changed": changed}, message="Shop products updated")
