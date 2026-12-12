"""Website CMS: editing drafts, publishing snapshots, revisions, menus, settings, media and draft preview.

Rule: the public API reads published `WebsiteRevision` snapshots only. Editing changes the working copy (pages, sections, menus,
settings); publishing copies it into a new revision in one transaction, so a page and its sections go live together. Every change
is audited (platform level: no tenant).
"""
import hashlib
import io
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from jose import JWTError, jwt
from pydantic import ValidationError as PydanticError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.audit.service import record_audit
from app.modules.website import schemas
from app.modules.website.models import (
    WebsiteMedia,
    WebsiteMenu,
    WebsitePage,
    WebsiteRevision,
    WebsiteSection,
    WebsiteSettings,
)

# The website's own routes. Their pages are "system" pages: the address can't change, and they can't be archived or unpublished
# (the website would fall back to its built-in content). New pages are created under /p/… or in a route family.
SYSTEM_PATHS = frozenset({"/", "/pricing", "/products", "/industries", "/solutions", "/company", "/impact", "/careers", "/security",
                          "/contact", "/resources", "/privacy", "/terms"})
GROUP_PREFIX = {"product": "/products/", "industry": "/industries/", "post": "/resources/", "page": "/p/", "legal": "/p/"}
MEDIA_TYPES = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp", "GIF": "image/gif"}
MAX_MEDIA_BYTES = 5 * 1024 * 1024
PREVIEW_MINUTES = 60


def _bad(exc: PydanticError) -> ValidationError:
    return ValidationError(schemas.errors(exc))


async def _audit(db: AsyncSession, user, action: str, entity_type: str, entity_id: Any, summary: str, changes: dict | None = None) -> None:
    await record_audit(db, tenant_id=None, actor_user_id=getattr(user, "id", None), actor_name=getattr(user, "full_name", None) or getattr(user, "email", None),
                       action=f"website.{action}", entity_type=f"website_{entity_type}", entity_id=str(entity_id) if entity_id else None,
                       summary=summary, changes=changes)


def _hash(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


# ── Pages ────────────────────────────────────────────────────────────────────

async def _page(db: AsyncSession, page_id: uuid.UUID, *, lock: bool = False) -> WebsitePage:
    stmt = select(WebsitePage).where(WebsitePage.id == page_id).execution_options(populate_existing=True)
    if lock:
        stmt = stmt.with_for_update()
    page = (await db.execute(stmt)).scalar_one_or_none()
    if page is None:
        raise NotFoundError("Page not found")
    return page


def page_snapshot(page: WebsitePage) -> dict:
    """What publishing makes public: the page's fields and its sections in order (hidden ones kept, marked hidden)."""
    return {"path": page.path, "group": page.group, "kind": page.kind, "title": page.title, "description": page.description,
            "seo": page.seo or {}, "meta": page.meta or {},
            "sections": [{"id": str(s.id), "type": s.type, "title": s.title, "content": s.content, "visible": s.visible}
                         for s in sorted(page.sections, key=lambda s: s.position)]}


async def _live(db: AsyncSession, page: WebsitePage) -> WebsiteRevision | None:
    return await db.get(WebsiteRevision, page.published_revision_id) if page.published_revision_id else None


async def page_read(db: AsyncSession, page: WebsitePage) -> schemas.PageRead:
    out = schemas.PageRead.model_validate(page)
    live = await _live(db, page)
    out.published_version = live.version if live else None
    out.pending_changes = live is None or _hash(live.snapshot) != _hash(page_snapshot(page))
    return out


async def list_pages(db: AsyncSession, *, status: str | None, group: str | None, search: str | None) -> list[schemas.PageRead]:
    stmt = select(WebsitePage).order_by(WebsitePage.group, WebsitePage.path)
    if status:
        stmt = stmt.where(WebsitePage.status == status)
    elif status is None:
        stmt = stmt.where(WebsitePage.status != "archived")
    if group:
        stmt = stmt.where(WebsitePage.group == group)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(WebsitePage.title.ilike(like) | WebsitePage.path.ilike(like))
    return [await page_read(db, p) for p in (await db.execute(stmt)).scalars().all()]


async def get_page(db: AsyncSession, page_id: uuid.UUID) -> schemas.PageRead:
    return await page_read(db, await _page(db, page_id))


def _check_path(path: str, group: str, kind: str) -> None:
    if kind == "system":
        return
    if path in SYSTEM_PATHS:
        raise ValidationError(f"{path} is one of the website's own pages: edit it instead of creating a new one")
    prefix = GROUP_PREFIX[group]
    if not path.startswith(prefix) or path == prefix.rstrip("/"):
        raise ValidationError(f"A {group} page lives under {prefix}… (for example {prefix}my-page)")


async def create_page(db: AsyncSession, user, data: schemas.PageCreate, *, kind: str = "custom") -> schemas.PageRead:
    _check_path(data.path, data.group, kind)
    if (await db.execute(select(WebsitePage.id).where(WebsitePage.path == data.path))).first():
        raise ConflictError(f"A page already uses {data.path}")
    page = WebsitePage(path=data.path, kind=kind, group=data.group, title=data.title, description=data.description, status="draft",
                       seo=data.seo.model_dump(mode="json"), meta=data.meta.model_dump(mode="json"), created_by=user.id, updated_by=user.id)
    db.add(page)
    await db.flush()
    await _audit(db, user, "page_created", "page", page.id, f"Page {page.path} created", {"title": page.title})
    await db.commit()
    return await get_page(db, page.id)


async def update_page(db: AsyncSession, user, page_id: uuid.UUID, data: schemas.PageUpdate) -> schemas.PageRead:
    page = await _page(db, page_id, lock=True)
    changes = data.model_dump(exclude_unset=True, mode="json")
    if "path" in changes and changes["path"] != page.path:
        if page.kind == "system":
            raise ValidationError("The address of one of the website's own pages can't change")
        _check_path(changes["path"], page.group, page.kind)
        if (await db.execute(select(WebsitePage.id).where(WebsitePage.path == changes["path"], WebsitePage.id != page.id))).first():
            raise ConflictError(f"A page already uses {changes['path']}")
    before = {k: getattr(page, k) for k in changes}
    for key, value in changes.items():
        setattr(page, key, value)
    page.updated_by = user.id
    await _audit(db, user, "page_updated", "page", page.id, f"Page {page.path} edited (draft)", {"before": before, "after": changes})
    await db.commit()
    return await get_page(db, page.id)


async def _set_status(db: AsyncSession, user, page_id: uuid.UUID, status: str, action: str) -> schemas.PageRead:
    page = await _page(db, page_id, lock=True)
    if page.kind == "system" and status in ("unpublished", "archived"):
        raise ValidationError("The website's own pages stay published; hide or edit their sections instead")
    before = page.status
    if status == "archived":
        page.archived_at = datetime.now(UTC)
    elif before == "archived":
        page.archived_at = None
    page.status = status
    page.updated_by = user.id
    await _audit(db, user, action, "page", page.id, f"Page {page.path} {action.split('_')[-1]}", {"from": before, "to": status})
    await db.commit()
    await revalidate([page.path])
    return await get_page(db, page.id)


async def unpublish_page(db: AsyncSession, user, page_id: uuid.UUID) -> schemas.PageRead:
    page = await _page(db, page_id)
    if page.status != "published":
        raise ConflictError("Only a published page can be unpublished")
    return await _set_status(db, user, page_id, "unpublished", "page_unpublished")


async def archive_page(db: AsyncSession, user, page_id: uuid.UUID) -> schemas.PageRead:
    return await _set_status(db, user, page_id, "archived", "page_archived")


async def restore_archived_page(db: AsyncSession, user, page_id: uuid.UUID) -> schemas.PageRead:
    page = await _page(db, page_id)
    if page.status != "archived":
        raise ConflictError("This page isn't archived")
    return await _set_status(db, user, page_id, "unpublished" if page.published_revision_id else "draft", "page_restored")


async def delete_page(db: AsyncSession, user, page_id: uuid.UUID) -> None:
    """Only a custom page that was never published; anything with history is archived instead."""
    page = await _page(db, page_id, lock=True)
    if page.kind == "system" or page.published_revision_id:
        raise ConflictError("A page that has been published keeps its history: archive it instead")
    await _audit(db, user, "page_deleted", "page", page.id, f"Draft page {page.path} deleted", {"title": page.title})
    await db.delete(page)
    await db.commit()


# ── Sections ─────────────────────────────────────────────────────────────────

async def _section(db: AsyncSession, page_id: uuid.UUID, section_id: uuid.UUID) -> WebsiteSection:
    section = (await db.execute(select(WebsiteSection).where(WebsiteSection.id == section_id, WebsiteSection.page_id == page_id))).scalar_one_or_none()
    if section is None:
        raise NotFoundError("Section not found")
    return section


def _content(type_: str, content: dict) -> dict:
    try:
        return schemas.validate_section(type_, content)
    except PydanticError as exc:
        raise _bad(exc) from exc
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc


async def _renumber(page: WebsitePage) -> None:
    for i, s in enumerate(sorted(page.sections, key=lambda s: s.position)):
        s.position = i


async def add_section(db: AsyncSession, user, page_id: uuid.UUID, data: schemas.SectionCreate) -> schemas.PageRead:
    page = await _page(db, page_id, lock=True)
    content = _content(data.type, data.content)
    ordered = sorted(page.sections, key=lambda s: s.position)
    at = len(ordered) if data.position is None else max(0, min(data.position, len(ordered)))
    section = WebsiteSection(page_id=page.id, type=data.type, title=data.title or data.type.replace("_", " ").title(), content=content,
                             visible=data.visible, position=at, updated_by=user.id)
    for s in ordered[at:]:
        s.position += 1
    db.add(section)
    page.updated_by = user.id
    await db.flush()
    await _audit(db, user, "section_added", "page", page.id, f"Section '{section.title}' added to {page.path} (draft)", {"type": data.type})
    await db.commit()
    return await get_page(db, page.id)


async def load_built_in(db: AsyncSession, user, page_id: uuid.UUID) -> schemas.PageRead:
    """Give an empty built-in page today's content from the website as draft sections (nothing else is touched)."""
    from app.modules.website.seed_system import SYSTEM_SECTIONS
    page = await _page(db, page_id, lock=True)
    sections = SYSTEM_SECTIONS.get(page.path)
    if page.kind != "system" or not sections:
        raise ValidationError("This page has no built-in content to load")
    if page.sections:
        raise ConflictError("This page already has sections. Delete them first to load the built-in content.")
    for position, (name, type_, content) in enumerate(sections):
        db.add(WebsiteSection(page_id=page.id, type=type_, title=name, content=schemas.validate_section(type_, content), position=position, updated_by=user.id))
    page.updated_by = user.id
    await db.flush()
    await _audit(db, user, "built_in_loaded", "page", page.id, f"Built-in content loaded into {page.path} (draft)", {"sections": len(sections)})
    await db.commit()
    return await get_page(db, page.id)


async def update_section(db: AsyncSession, user, page_id: uuid.UUID, section_id: uuid.UUID, data: schemas.SectionUpdate) -> schemas.PageRead:
    page = await _page(db, page_id, lock=True)
    section = await _section(db, page.id, section_id)
    changes = data.model_dump(exclude_unset=True)
    before = {"title": section.title, "content": section.content, "visible": section.visible}
    if "content" in changes and changes["content"] is not None:
        section.content = _content(section.type, changes["content"])
    if changes.get("title") is not None:
        section.title = changes["title"]
    if changes.get("visible") is not None:
        section.visible = changes["visible"]
    section.updated_by = page.updated_by = user.id
    await _audit(db, user, "section_updated", "page", page.id, f"Section '{section.title}' on {page.path} edited (draft)",
                 {"section": str(section.id), "before": before, "after": {"title": section.title, "content": section.content, "visible": section.visible}})
    await db.commit()
    return await get_page(db, page.id)


async def duplicate_section(db: AsyncSession, user, page_id: uuid.UUID, section_id: uuid.UUID) -> schemas.PageRead:
    page = await _page(db, page_id, lock=True)
    source = await _section(db, page.id, section_id)
    return await add_section(db, user, page.id, schemas.SectionCreate(type=source.type, title=f"{source.title} (copy)", content=source.content,
                                                                      visible=False, position=source.position + 1))


async def delete_section(db: AsyncSession, user, page_id: uuid.UUID, section_id: uuid.UUID) -> schemas.PageRead:
    page = await _page(db, page_id, lock=True)
    section = await _section(db, page.id, section_id)
    await _audit(db, user, "section_removed", "page", page.id, f"Section '{section.title}' removed from {page.path} (draft)",
                 {"section": str(section.id), "type": section.type, "content": section.content})
    page.sections.remove(section)
    await db.flush()
    await _renumber(page)
    page.updated_by = user.id
    await db.commit()
    return await get_page(db, page.id)


async def reorder_sections(db: AsyncSession, user, page_id: uuid.UUID, ids: list[uuid.UUID]) -> schemas.PageRead:
    page = await _page(db, page_id, lock=True)
    current = {s.id: s for s in page.sections}
    if set(ids) != set(current) or len(ids) != len(current):
        raise ValidationError("Send every section of the page once, in the new order")
    for i, sid in enumerate(ids):
        current[sid].position = i
    page.updated_by = user.id
    await _audit(db, user, "sections_reordered", "page", page.id, f"Sections of {page.path} reordered (draft)", {"order": [str(i) for i in ids]})
    await db.commit()
    return await get_page(db, page.id)


# ── Publishing and revisions ─────────────────────────────────────────────────

async def _next_version(db: AsyncSession, entity_type: str, key: str) -> int:
    top = (await db.execute(select(func.max(WebsiteRevision.version)).where(WebsiteRevision.entity_type == entity_type,
                                                                            WebsiteRevision.entity_key == key))).scalar_one()
    return (top or 0) + 1


async def _new_revision(db: AsyncSession, user, entity_type: str, key: str, snapshot: dict, note: str | None,
                        restored_from: int | None = None) -> WebsiteRevision:
    revision = WebsiteRevision(entity_type=entity_type, entity_key=key, version=await _next_version(db, entity_type, key), snapshot=snapshot,
                               note=note, restored_from=restored_from, published_by=getattr(user, "id", None))
    db.add(revision)
    await db.flush()
    return revision


async def publish_page(db: AsyncSession, user, page_id: uuid.UUID, note: str | None = None, *, restored_from: int | None = None) -> schemas.PageRead:
    page = await _page(db, page_id, lock=True)
    if page.status == "archived":
        raise ConflictError("Restore the page from the archive before publishing it")
    for s in page.sections:  # content written before a schema change is checked again before it goes public
        s.content = _content(s.type, s.content)
    snapshot = page_snapshot(page)
    live = await _live(db, page)
    if live and page.status == "published" and _hash(live.snapshot) == _hash(snapshot) and restored_from is None:
        raise ConflictError("Nothing to publish: the page is the same as what is live")
    revision = await _new_revision(db, user, "page", str(page.id), snapshot, note, restored_from)
    page.published_revision_id, page.published_at, page.status, page.updated_by = revision.id, datetime.now(UTC), "published", user.id
    await _audit(db, user, "page_published", "page", page.id, f"Page {page.path} published (version {revision.version})",
                 {"version": revision.version, "note": note, "restored_from": restored_from})
    await db.commit()
    await revalidate([page.path, *([snapshot_path(live.snapshot)] if live and snapshot_path(live.snapshot) != page.path else [])])
    return await get_page(db, page.id)


def snapshot_path(snapshot: dict) -> str:
    return snapshot.get("path", "/")


async def page_revisions(db: AsyncSession, page_id: uuid.UUID) -> list[dict]:
    page = await _page(db, page_id)
    rows = (await db.execute(select(WebsiteRevision).where(WebsiteRevision.entity_type == "page", WebsiteRevision.entity_key == str(page.id))
                             .order_by(WebsiteRevision.version.desc()))).scalars().all()
    return [_revision_row(r, live=r.id == page.published_revision_id) for r in rows]


def _revision_row(r: WebsiteRevision, *, live: bool = False, with_snapshot: bool = False) -> dict:
    return {"id": str(r.id), "entity_type": r.entity_type, "entity_key": r.entity_key, "version": r.version, "note": r.note,
            "restored_from": r.restored_from, "published_by": str(r.published_by) if r.published_by else None,
            "published_at": r.published_at, "live": live, **({"snapshot": r.snapshot} if with_snapshot else {})}


async def get_revision(db: AsyncSession, page_id: uuid.UUID, version: int) -> dict:
    page = await _page(db, page_id)
    r = (await db.execute(select(WebsiteRevision).where(WebsiteRevision.entity_type == "page", WebsiteRevision.entity_key == str(page.id),
                                                        WebsiteRevision.version == version))).scalar_one_or_none()
    if r is None:
        raise NotFoundError("That version doesn't exist")
    return _revision_row(r, live=r.id == page.published_revision_id, with_snapshot=True)


async def restore_page_version(db: AsyncSession, user, page_id: uuid.UUID, data: schemas.RestoreRequest) -> schemas.PageRead:
    """Bring back an earlier published version: it replaces the draft (fields and sections), and is published again as a NEW
    version when `publish` is set. Nothing already published is changed."""
    page = await _page(db, page_id, lock=True)
    old = await get_revision(db, page.id, data.version)
    snap = old["snapshot"]
    if page.kind == "system" and snap["path"] != page.path:
        raise ValidationError("That version had another address")
    page.title, page.description, page.seo, page.meta = snap["title"], snap.get("description"), snap.get("seo") or {}, snap.get("meta") or {}
    if page.kind != "system":
        page.path = snap["path"]
    page.sections.clear()
    await db.flush()
    for i, s in enumerate(snap.get("sections", [])):
        db.add(WebsiteSection(page_id=page.id, type=s["type"], title=s.get("title") or s["type"], content=s.get("content") or {},
                              visible=s.get("visible", True), position=i, updated_by=user.id))
    page.updated_by = user.id
    await _audit(db, user, "page_version_restored", "page", page.id, f"Page {page.path}: version {data.version} brought back as the draft",
                 {"version": data.version, "publish": data.publish})
    page_id = page.id
    await db.commit()
    if data.publish:
        return await publish_page(db, user, page_id, data.note or f"Restored version {data.version}", restored_from=data.version)
    return await get_page(db, page_id)


# ── Menus and global settings (published together as one snapshot each) ────

async def list_menus(db: AsyncSession) -> list[dict]:
    rows = {m.key: m for m in (await db.execute(select(WebsiteMenu))).scalars().all()}
    return [{"key": key, "title": title, "items": rows[key].items if key in rows else [], "updated_at": rows[key].updated_at if key in rows else None}
            for key, title in schemas.MENU_KEYS.items()]


async def update_menu(db: AsyncSession, user, key: str, data: schemas.MenuUpdate) -> list[dict]:
    if key not in schemas.MENU_KEYS:
        raise NotFoundError("Menu not found")
    menu = (await db.execute(select(WebsiteMenu).where(WebsiteMenu.key == key).with_for_update())).scalar_one_or_none()
    if menu is None:
        menu = WebsiteMenu(key=key, title=schemas.MENU_KEYS[key], items=[])
        db.add(menu)
    before = menu.items
    menu.items, menu.updated_by = [i.model_dump(mode="json") for i in data.items], user.id
    await _audit(db, user, "menu_updated", "menu", key, f"Menu '{schemas.MENU_KEYS[key]}' edited (draft)", {"before": before, "after": menu.items})
    await db.commit()
    return await list_menus(db)


async def get_settings(db: AsyncSession) -> dict:
    row = await db.get(WebsiteSettings, 1)
    return schemas.GlobalSettings.model_validate(row.content if row else {}).model_dump(mode="json")


async def update_settings(db: AsyncSession, user, content: dict) -> dict:
    try:
        clean = schemas.GlobalSettings.model_validate(content).model_dump(mode="json")
    except PydanticError as exc:
        raise _bad(exc) from exc
    row = await db.get(WebsiteSettings, 1, with_for_update=True)
    if row is None:
        row = WebsiteSettings(id=1, content={})
        db.add(row)
    before = row.content
    row.content, row.updated_by = clean, user.id
    await _audit(db, user, "settings_updated", "settings", "all", "Global website content edited (draft)", {"before": before, "after": clean})
    await db.commit()
    return clean


async def _site_snapshot(db: AsyncSession, kind: str) -> dict:
    if kind == "menus":
        return {m["key"]: m["items"] for m in await list_menus(db)}
    return await get_settings(db)


async def _latest(db: AsyncSession, entity_type: str, key: str = "all") -> WebsiteRevision | None:
    return (await db.execute(select(WebsiteRevision).where(WebsiteRevision.entity_type == entity_type, WebsiteRevision.entity_key == key)
                             .order_by(WebsiteRevision.version.desc()).limit(1))).scalar_one_or_none()


async def publish_site(db: AsyncSession, user, kind: str, note: str | None = None, restore_version: int | None = None) -> dict:
    """Publish the menus or the global settings as they are now (or an earlier published version of them)."""
    if kind not in ("menus", "settings"):
        raise NotFoundError("Nothing to publish there")
    if restore_version is not None:
        old = (await db.execute(select(WebsiteRevision).where(WebsiteRevision.entity_type == kind, WebsiteRevision.entity_key == "all",
                                                              WebsiteRevision.version == restore_version))).scalar_one_or_none()
        if old is None:
            raise NotFoundError("That version doesn't exist")
        snapshot = old.snapshot
        if kind == "menus":
            for key, items in snapshot.items():
                await update_menu(db, user, key, schemas.MenuUpdate(items=items))
        else:
            await update_settings(db, user, snapshot)
    snapshot = await _site_snapshot(db, kind)
    live = await _latest(db, kind)
    if live and _hash(live.snapshot) == _hash(snapshot) and restore_version is None:
        raise ConflictError("Nothing to publish: it is the same as what is live")
    revision = await _new_revision(db, user, kind, "all", snapshot, note, restore_version)
    await _audit(db, user, f"{kind}_published", kind, "all", f"{'Menus' if kind == 'menus' else 'Global content'} published (version {revision.version})",
                 {"version": revision.version, "note": note, "restored_from": restore_version})
    await db.commit()
    await revalidate(["*"])  # menus and global content appear on every page
    return {"version": revision.version, "published_at": revision.published_at}


async def site_status(db: AsyncSession, kind: str) -> dict:
    live = await _latest(db, kind)
    return {"published_version": live.version if live else None, "published_at": live.published_at if live else None,
            "pending_changes": live is None or _hash(live.snapshot) != _hash(await _site_snapshot(db, kind))}


async def site_revisions(db: AsyncSession, kind: str) -> list[dict]:
    rows = (await db.execute(select(WebsiteRevision).where(WebsiteRevision.entity_type == kind, WebsiteRevision.entity_key == "all")
                             .order_by(WebsiteRevision.version.desc()))).scalars().all()
    top = rows[0].id if rows else None
    return [_revision_row(r, live=r.id == top) for r in rows]


# ── Media library ────────────────────────────────────────────────────────────

def _inspect_image(content: bytes) -> tuple[str, int, int]:
    from PIL import Image, UnidentifiedImageError
    if len(content) > MAX_MEDIA_BYTES:
        raise ValidationError("Images can be up to 5 MB")
    try:
        with Image.open(io.BytesIO(content)) as img:
            fmt = img.format
            img.verify()
        with Image.open(io.BytesIO(content)) as img:
            width, height = img.size
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValidationError("That file isn't a readable image") from exc
    if fmt not in MEDIA_TYPES:
        raise ValidationError("Upload a PNG, JPEG, WebP or GIF image (SVG isn't accepted: it can carry scripts)")
    if width > 10000 or height > 10000:
        raise ValidationError("The image is too large (10,000 pixels a side at most)")
    return fmt, width, height


def media_read(m: WebsiteMedia) -> dict:
    return {"id": str(m.id), "url": m.path, "filename": m.filename, "mime": m.mime, "size": m.size, "width": m.width, "height": m.height,
            "alt": m.alt, "uploaded_by": str(m.uploaded_by) if m.uploaded_by else None, "created_at": m.created_at, "updated_at": m.updated_at}


async def upload_media(db: AsyncSession, user, filename: str, content: bytes, alt: str = "") -> dict:
    from app.integrations.storage import storage
    fmt, width, height = _inspect_image(content)
    ext = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "GIF": ".gif"}[fmt]
    path = await storage.save("website", f"image{ext}", content)
    media = WebsiteMedia(path=path, filename=(filename or f"image{ext}")[:255], mime=MEDIA_TYPES[fmt], size=len(content), width=width,
                         height=height, alt=(alt or "")[:300], uploaded_by=user.id)
    db.add(media)
    await db.flush()
    await _audit(db, user, "media_uploaded", "media", media.id, f"Image {media.filename} uploaded", {"size": media.size, "mime": media.mime})
    await db.commit()
    await db.refresh(media)
    return media_read(media)


async def replace_media(db: AsyncSession, user, media_id: uuid.UUID, filename: str, content: bytes) -> dict:
    """A new file for the same image: every place that uses it shows the new file (the old file is removed)."""
    from app.integrations.storage import storage
    media = await db.get(WebsiteMedia, media_id, with_for_update=True)
    if media is None:
        raise NotFoundError("Image not found")
    fmt, width, height = _inspect_image(content)
    ext = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "GIF": ".gif"}[fmt]
    old = media.path
    media.path = await storage.save("website", f"image{ext}", content)
    media.filename, media.mime, media.size, media.width, media.height = (filename or media.filename)[:255], MEDIA_TYPES[fmt], len(content), width, height
    await _audit(db, user, "media_replaced", "media", media.id, f"Image {media.filename} replaced", {"old": old, "new": media.path})
    await db.commit()
    await db.refresh(media)
    await storage.delete(old)
    await revalidate(["*"])
    return media_read(media)


async def list_media(db: AsyncSession, *, search: str | None, mime: str | None, offset: int, limit: int) -> tuple[list[dict], int]:
    stmt = select(WebsiteMedia)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(WebsiteMedia.filename.ilike(like) | WebsiteMedia.alt.ilike(like))
    if mime:
        stmt = stmt.where(WebsiteMedia.mime == mime)
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (await db.execute(stmt.order_by(WebsiteMedia.created_at.desc()).offset(offset).limit(limit))).scalars().all()
    return [media_read(m) for m in rows], total


async def update_media(db: AsyncSession, user, media_id: uuid.UUID, alt: str) -> dict:
    media = await db.get(WebsiteMedia, media_id)
    if media is None:
        raise NotFoundError("Image not found")
    before = media.alt
    media.alt = alt
    await _audit(db, user, "media_updated", "media", media.id, f"Alt text of {media.filename} changed", {"before": before, "after": alt})
    await db.commit()
    await db.refresh(media)
    return media_read(media)


async def media_usage(db: AsyncSession, media: WebsiteMedia) -> list[str]:
    """Where an image is used: draft or published pages, menus and global content (searched by id and by file path)."""
    needles = (str(media.id), media.path)
    used: list[str] = []
    for page in (await db.execute(select(WebsitePage))).scalars().all():
        if any(n in json.dumps(page_snapshot(page), default=str) for n in needles):
            used.append(f"page {page.path} (draft)")
    for r in (await db.execute(select(WebsiteRevision))).scalars().all():
        live = r.entity_type != "page" or (await db.execute(select(WebsitePage.id).where(WebsitePage.published_revision_id == r.id))).first()
        if live and any(n in json.dumps(r.snapshot, default=str) for n in needles):
            used.append(f"published {r.entity_type} {r.snapshot.get('path', '') if r.entity_type == 'page' else ''}".strip())
    for kind in ("menus", "settings"):
        text = json.dumps(await _site_snapshot(db, kind), default=str)
        if any(n in text for n in needles):
            used.append(f"{kind} (draft)")
    return sorted(set(used))


async def delete_media(db: AsyncSession, user, media_id: uuid.UUID) -> None:
    from app.integrations.storage import storage
    media = await db.get(WebsiteMedia, media_id, with_for_update=True)
    if media is None:
        raise NotFoundError("Image not found")
    used = await media_usage(db, media)
    if used:
        raise ConflictError(f"This image is still used: {', '.join(used)}. Replace it there first, or replace the file instead.")
    await _audit(db, user, "media_deleted", "media", media.id, f"Image {media.filename} deleted", {"path": media.path})
    path = media.path
    await db.delete(media)
    await db.commit()
    await storage.delete(path)


# ── Draft preview ────────────────────────────────────────────────────────────

def preview_token(page_id: uuid.UUID) -> str:
    expires = datetime.now(UTC) + timedelta(minutes=PREVIEW_MINUTES)
    return jwt.encode({"sub": str(page_id), "type": "website_preview", "exp": expires}, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


async def preview_page(db: AsyncSession, token: str) -> dict:
    try:
        claims = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError as exc:
        raise NotFoundError("This preview link has expired") from exc
    if claims.get("type") != "website_preview":
        raise NotFoundError("This preview link has expired")
    page = await _page(db, uuid.UUID(claims["sub"]))
    return {"preview": True, "page": public_page(page_snapshot(page)), "menus": await _site_snapshot(db, "menus"),
            "settings": await _site_snapshot(db, "settings")}


# ── Public (published only) ──────────────────────────────────────────────────

def public_page(snapshot: dict) -> dict:
    return {**{k: v for k, v in snapshot.items() if k != "sections"},
            "sections": [{k: v for k, v in s.items() if k != "visible"} for s in snapshot.get("sections", []) if s.get("visible", True)]}


async def public_page_by_path(db: AsyncSession, path: str) -> dict:
    path = schemas.normalize_path(path)
    page = (await db.execute(select(WebsitePage).where(WebsitePage.path == path, WebsitePage.status == "published"))).scalar_one_or_none()
    live = await _live(db, page) if page else None
    if live is None:
        raise NotFoundError("No published content for this page")
    return {**public_page(live.snapshot), "version": live.version, "published_at": live.published_at}


async def public_site(db: AsyncSession, kind: str) -> dict:
    live = await _latest(db, kind)
    return {"version": live.version if live else None, "content": live.snapshot if live else None}


async def public_sitemap(db: AsyncSession) -> list[dict]:
    rows = (await db.execute(select(WebsitePage).where(WebsitePage.status == "published"))).scalars().all()
    out = []
    for page in rows:
        live = await _live(db, page)
        if live and (live.snapshot.get("seo") or {}).get("index", True):
            out.append({"path": page.path, "updated_at": live.published_at, "group": page.group})
    return sorted(out, key=lambda r: r["path"])


async def public_pages(db: AsyncSession, group: str) -> list[dict]:
    """Published pages of one kind (posts for Resources, products, industries), newest first, with their card details."""
    rows = (await db.execute(select(WebsitePage).where(WebsitePage.status == "published", WebsitePage.group == group))).scalars().all()
    out = []
    for page in rows:
        live = await _live(db, page)
        if live:
            snap = live.snapshot
            out.append({"path": snap["path"], "title": snap["title"], "description": snap.get("description"), "meta": snap.get("meta") or {},
                        "published_at": live.published_at})
    return sorted(out, key=lambda r: r["published_at"], reverse=True)


async def media_by_id(db: AsyncSession, ids: list[uuid.UUID]) -> dict[str, dict]:
    if not ids:
        return {}
    rows = (await db.execute(select(WebsiteMedia).where(WebsiteMedia.id.in_(ids)))).scalars().all()
    return {str(m.id): {"url": m.path, "alt": m.alt, "width": m.width, "height": m.height} for m in rows}


# ── Overview and history ─────────────────────────────────────────────────────

async def overview(db: AsyncSession) -> dict:
    pages = (await db.execute(select(WebsitePage))).scalars().all()
    reads = [await page_read(db, p) for p in pages]
    counts = {s: sum(1 for p in pages if p.status == s) for s in ("draft", "published", "unpublished", "archived")}
    hidden = (await db.execute(select(func.count()).select_from(WebsiteSection).where(WebsiteSection.visible.is_(False)))).scalar_one()
    media = (await db.execute(select(func.count(), func.coalesce(func.sum(WebsiteMedia.size), 0)))).one()
    recent = (await db.execute(select(WebsiteRevision).order_by(WebsiteRevision.published_at.desc()).limit(10))).scalars().all()
    last_edit = max((p.updated_at for p in pages if p.updated_at), default=None)
    site_pending = [(await site_status(db, k))["pending_changes"] for k in ("menus", "settings")]
    return {"pages": len(pages), **counts, "hidden_sections": hidden,
            "pending_changes": sum(1 for r in reads if r.pending_changes and r.status != "archived") + sum(site_pending),
            "last_update": last_edit, "media": {"count": media[0], "bytes": int(media[1])},
            "recent": [{**_revision_row(r), "path": r.snapshot.get("path") if r.entity_type == "page" else None} for r in recent]}


async def history(db: AsyncSession, *, offset: int, limit: int) -> tuple[list[dict], int]:
    total = (await db.execute(select(func.count()).select_from(WebsiteRevision))).scalar_one()
    rows = (await db.execute(select(WebsiteRevision).order_by(WebsiteRevision.published_at.desc()).offset(offset).limit(limit))).scalars().all()
    return [{**_revision_row(r), "path": r.snapshot.get("path") if r.entity_type == "page" else None, "title": r.snapshot.get("title")}
            for r in rows], total


# ── Telling the website ──────────────────────────────────────────────────────

async def revalidate(paths: list[str]) -> None:
    """Ask the website to refresh these pages now ("*" = every page). Best effort: without it the website still refreshes on its
    own schedule. Needs WEBSITE_REVALIDATE_URL and WEBSITE_REVALIDATE_SECRET."""
    url, secret = getattr(settings, "WEBSITE_REVALIDATE_URL", ""), getattr(settings, "WEBSITE_REVALIDATE_SECRET", "")
    if not url or not secret:
        return
    import httpx
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            await client.post(url, json={"paths": paths}, headers={"x-revalidate-secret": secret})
    except httpx.HTTPError:
        pass
