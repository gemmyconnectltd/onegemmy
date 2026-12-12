"""Website CMS routes. /admin/website/*: platform administrators only, every change audited. /public/website/*: no login, published
content only (drafts only through a signed, short-lived preview link)."""
import uuid

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile

from app.core.deps import DbSession, SuperUser, get_current_active_superuser
from app.core.exceptions import ValidationError
from app.core.pagination import PageQuery
from app.core.response import paginated_response, success_response
from app.modules.website import schemas, service

router = APIRouter(prefix="/admin/website", tags=["Super Admin - Website"], dependencies=[Depends(get_current_active_superuser)])
public_router = APIRouter(prefix="/public/website", tags=["Public website content"])

PUBLIC_CACHE = "public, max-age=30, stale-while-revalidate=300"


def _cached(response):
    response.headers["Cache-Control"] = PUBLIC_CACHE
    return response


# ── Overview and history ─────────────────────────────────────────────────────

@router.get("/overview")
async def overview(db: DbSession):
    return success_response(data=await service.overview(db), message="Website overview")


@router.get("/history")
async def history(db: DbSession, page: PageQuery):
    items, total = await service.history(db, offset=page.offset, limit=page.limit)
    return paginated_response(items=items, total=total, page=page.page, page_size=page.page_size, message="Publishing history")


@router.get("/section-types")
async def section_types():
    """The section types the editor can add, with their JSON schema (the editor builds its forms from it)."""
    return success_response(data={k: m.model_json_schema() for k, m in schemas.SECTION_TYPES.items()}, message="Section types")


# ── Pages ────────────────────────────────────────────────────────────────────

@router.get("/pages")
async def list_pages(db: DbSession, status: str | None = Query(None), group: str | None = Query(None), search: str | None = Query(None, max_length=100)):
    return success_response(data=[p.model_dump(mode="json") for p in await service.list_pages(db, status=status, group=group, search=search)],
                            message="Pages")


@router.post("/pages", status_code=201)
async def create_page(data: schemas.PageCreate, db: DbSession, user: SuperUser):
    return success_response(data=(await service.create_page(db, user, data)).model_dump(mode="json"), message="Page created", status_code=201)


@router.get("/pages/{page_id}")
async def get_page(page_id: uuid.UUID, db: DbSession):
    return success_response(data=(await service.get_page(db, page_id)).model_dump(mode="json"), message="Page")


@router.patch("/pages/{page_id}")
async def update_page(page_id: uuid.UUID, data: schemas.PageUpdate, db: DbSession, user: SuperUser):
    return success_response(data=(await service.update_page(db, user, page_id, data)).model_dump(mode="json"), message="Draft saved")


@router.delete("/pages/{page_id}")
async def delete_page(page_id: uuid.UUID, db: DbSession, user: SuperUser):
    await service.delete_page(db, user, page_id)
    return success_response(message="Draft page deleted")


@router.post("/pages/{page_id}/publish")
async def publish_page(page_id: uuid.UUID, db: DbSession, user: SuperUser, data: schemas.PublishRequest | None = None):
    return success_response(data=(await service.publish_page(db, user, page_id, data.note if data else None)).model_dump(mode="json"),
                            message="Published")


@router.post("/pages/{page_id}/unpublish")
async def unpublish_page(page_id: uuid.UUID, db: DbSession, user: SuperUser):
    return success_response(data=(await service.unpublish_page(db, user, page_id)).model_dump(mode="json"), message="Unpublished")


@router.post("/pages/{page_id}/archive")
async def archive_page(page_id: uuid.UUID, db: DbSession, user: SuperUser):
    return success_response(data=(await service.archive_page(db, user, page_id)).model_dump(mode="json"), message="Archived")


@router.post("/pages/{page_id}/restore")
async def restore_archived(page_id: uuid.UUID, db: DbSession, user: SuperUser):
    return success_response(data=(await service.restore_archived_page(db, user, page_id)).model_dump(mode="json"), message="Restored from the archive")


@router.get("/pages/{page_id}/revisions")
async def page_revisions(page_id: uuid.UUID, db: DbSession):
    return success_response(data=await service.page_revisions(db, page_id), message="Versions")


@router.get("/pages/{page_id}/revisions/{version}")
async def page_revision(page_id: uuid.UUID, version: int, db: DbSession):
    return success_response(data=await service.get_revision(db, page_id, version), message="Version")


@router.post("/pages/{page_id}/revisions/restore")
async def restore_version(page_id: uuid.UUID, data: schemas.RestoreRequest, db: DbSession, user: SuperUser):
    return success_response(data=(await service.restore_page_version(db, user, page_id, data)).model_dump(mode="json"), message="Version restored")


@router.post("/pages/{page_id}/preview")
async def preview_link(page_id: uuid.UUID, db: DbSession):
    await service.get_page(db, page_id)
    return success_response(data={"token": service.preview_token(page_id), "expires_in_minutes": service.PREVIEW_MINUTES}, message="Preview link")


# ── Sections ─────────────────────────────────────────────────────────────────

@router.post("/pages/{page_id}/sections", status_code=201)
async def add_section(page_id: uuid.UUID, data: schemas.SectionCreate, db: DbSession, user: SuperUser):
    return success_response(data=(await service.add_section(db, user, page_id, data)).model_dump(mode="json"), message="Section added", status_code=201)


@router.post("/pages/{page_id}/load-built-in")
async def load_built_in(page_id: uuid.UUID, db: DbSession, user: SuperUser):
    return success_response(data=(await service.load_built_in(db, user, page_id)).model_dump(mode="json"), message="Built-in content loaded (draft)")


@router.patch("/pages/{page_id}/sections/{section_id}")
async def update_section(page_id: uuid.UUID, section_id: uuid.UUID, data: schemas.SectionUpdate, db: DbSession, user: SuperUser):
    return success_response(data=(await service.update_section(db, user, page_id, section_id, data)).model_dump(mode="json"), message="Section saved")


@router.post("/pages/{page_id}/sections/{section_id}/duplicate", status_code=201)
async def duplicate_section(page_id: uuid.UUID, section_id: uuid.UUID, db: DbSession, user: SuperUser):
    return success_response(data=(await service.duplicate_section(db, user, page_id, section_id)).model_dump(mode="json"), message="Section duplicated",
                            status_code=201)


@router.delete("/pages/{page_id}/sections/{section_id}")
async def delete_section(page_id: uuid.UUID, section_id: uuid.UUID, db: DbSession, user: SuperUser):
    return success_response(data=(await service.delete_section(db, user, page_id, section_id)).model_dump(mode="json"), message="Section removed")


@router.put("/pages/{page_id}/sections/order")
async def reorder_sections(page_id: uuid.UUID, data: schemas.Reorder, db: DbSession, user: SuperUser):
    return success_response(data=(await service.reorder_sections(db, user, page_id, data.section_ids)).model_dump(mode="json"), message="Order saved")


# ── Menus and global content ─────────────────────────────────────────────────

@router.get("/menus")
async def menus(db: DbSession):
    return success_response(data={"menus": await service.list_menus(db), **await service.site_status(db, "menus")}, message="Menus")


@router.put("/menus/{key}")
async def update_menu(key: str, data: schemas.MenuUpdate, db: DbSession, user: SuperUser):
    return success_response(data=await service.update_menu(db, user, key, data), message="Menu saved (draft)")


@router.get("/settings")
async def get_settings(db: DbSession):
    return success_response(data={"content": await service.get_settings(db), **await service.site_status(db, "settings")}, message="Global content")


@router.put("/settings")
async def update_settings(data: dict, db: DbSession, user: SuperUser):
    return success_response(data=await service.update_settings(db, user, data), message="Global content saved (draft)")


@router.post("/{kind}/publish")
async def publish_site(kind: str, db: DbSession, user: SuperUser, data: schemas.PublishRequest | None = None):
    return success_response(data=await service.publish_site(db, user, kind, data.note if data else None), message="Published")


@router.get("/{kind}/revisions")
async def site_revisions(kind: str, db: DbSession):
    if kind not in ("menus", "settings"):
        raise ValidationError("Choose menus or settings")
    return success_response(data=await service.site_revisions(db, kind), message="Versions")


@router.post("/{kind}/revisions/restore")
async def restore_site(kind: str, data: schemas.RestoreRequest, db: DbSession, user: SuperUser):
    return success_response(data=await service.publish_site(db, user, kind, data.note or f"Restored version {data.version}", data.version),
                            message="Version restored and published")


# ── Media ────────────────────────────────────────────────────────────────────

@router.get("/media")
async def list_media(db: DbSession, page: PageQuery, search: str | None = Query(None, max_length=100), mime: str | None = Query(None)):
    items, total = await service.list_media(db, search=search, mime=mime, offset=page.offset, limit=page.limit)
    return paginated_response(items=items, total=total, page=page.page, page_size=page.page_size, message="Media")


@router.post("/media", status_code=201)
async def upload_media(db: DbSession, user: SuperUser, file: UploadFile = File(...), alt: str = Form("")):
    content = await file.read(service.MAX_MEDIA_BYTES + 1)
    return success_response(data=await service.upload_media(db, user, file.filename or "image", content, alt), message="Uploaded", status_code=201)


@router.put("/media/{media_id}/file")
async def replace_media(media_id: uuid.UUID, db: DbSession, user: SuperUser, file: UploadFile = File(...)):
    content = await file.read(service.MAX_MEDIA_BYTES + 1)
    return success_response(data=await service.replace_media(db, user, media_id, file.filename or "image", content), message="Image replaced")


@router.patch("/media/{media_id}")
async def update_media(media_id: uuid.UUID, data: schemas.MediaUpdate, db: DbSession, user: SuperUser):
    return success_response(data=await service.update_media(db, user, media_id, data.alt), message="Saved")


@router.get("/media/{media_id}/usage")
async def media_usage(media_id: uuid.UUID, db: DbSession):
    from app.modules.website.models import WebsiteMedia
    media = await db.get(WebsiteMedia, media_id)
    if media is None:
        raise ValidationError("Image not found")
    return success_response(data=await service.media_usage(db, media), message="Where it is used")


@router.delete("/media/{media_id}")
async def delete_media(media_id: uuid.UUID, db: DbSession, user: SuperUser):
    await service.delete_media(db, user, media_id)
    return success_response(message="Image deleted")


# ── Public ───────────────────────────────────────────────────────────────────

@public_router.get("/page")
async def public_page(db: DbSession, path: str = Query(..., max_length=200)):
    return _cached(success_response(data=await service.public_page_by_path(db, path), message="Page"))


@public_router.get("/menus")
async def public_menus(db: DbSession):
    return _cached(success_response(data=await service.public_site(db, "menus"), message="Menus"))


@public_router.get("/settings")
async def public_settings(db: DbSession):
    return _cached(success_response(data=await service.public_site(db, "settings"), message="Global content"))


@public_router.get("/pages")
async def public_pages(db: DbSession, group: str = Query(..., pattern="^(page|product|industry|post|legal)$")):
    return _cached(success_response(data=await service.public_pages(db, group), message="Pages"))


@public_router.get("/sitemap")
async def public_sitemap(db: DbSession):
    return _cached(success_response(data=await service.public_sitemap(db), message="Sitemap"))


@public_router.get("/media")
async def public_media(db: DbSession, ids: str = Query(..., max_length=4000)):
    """Where uploaded images are (by id), for the published content the website is showing."""
    try:
        wanted = [uuid.UUID(i) for i in ids.split(",") if i.strip()][:200]
    except ValueError as exc:
        raise ValidationError("Bad image id") from exc
    return _cached(success_response(data=await service.media_by_id(db, wanted), message="Media"))


@public_router.get("/preview")
async def preview(db: DbSession, token: str = Query(..., max_length=2000)):
    out = success_response(data=await service.preview_page(db, token), message="Preview")
    out.headers["Cache-Control"], out.headers["X-Robots-Tag"] = "no-store", "noindex"
    return out
