"""Website CMS: drafts, publishing, versions, privacy of drafts, permissions, menus and settings, media. Real database, rolled back."""
import io
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.exceptions import NotFoundError
from app.main import app
from app.modules.audit.models import AuditLog
from app.modules.tenants.models import Tenant, User
from app.modules.website.models import (
    WebsiteMedia,
    WebsiteMenu,
    WebsitePage,
    WebsiteRevision,
    WebsiteSettings,
)
from tests.test_request_lifecycle import fresh

pytestmark = pytest.mark.db
ADMIN, PUBLIC = "/api/v1/admin/website", "/api/v1/public/website"


async def empty_website(db):
    """Start from an empty website inside the test's transaction (the database may already hold the imported site)."""
    for model in (WebsitePage, WebsiteRevision, WebsiteMenu, WebsiteSettings, WebsiteMedia):
        await db.execute(delete(model))
    await db.flush()


async def setup(db):
    await empty_website(db)
    admin = User(email=f"{uuid.uuid4().hex}@pesaa.test", hashed_password="x", full_name="QA Platform Admin", is_active=True, is_superuser=True,
                 role="superadmin", tenant_id=None)
    tenant = Tenant(name="QA-Biz", slug=uuid.uuid4().hex, currency="RWF", is_active=True, subscription_status="active")
    db.add_all([admin, tenant])
    await db.flush()
    owner = User(email=f"{uuid.uuid4().hex}@pesaa.test", hashed_password="x", full_name="QA Owner", is_active=True, is_superuser=True,
                 role="owner", tenant_id=tenant.id)
    db.add(owner)
    await db.flush()
    who = {"user": await fresh(db, admin)}

    async def database():
        yield db
    app.dependency_overrides[get_db] = database
    app.dependency_overrides[get_current_user] = lambda: who["user"]
    client = AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t")
    return client, who, await fresh(db, owner)


def png(colour=(22, 163, 74)) -> bytes:
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (40, 20), colour).save(out, format="PNG")
    return out.getvalue()


async def test_a_page_goes_live_only_when_published_and_old_versions_come_back(db):
    client, _who, _owner = await setup(db)
    try:
        async with client as c:
            assert (await c.post(f"{ADMIN}/pages", json={"path": "/pricing", "title": "Clash"})).status_code == 422  # a website route
            assert (await c.post(f"{ADMIN}/pages", json={"path": "/our-story", "title": "Wrong place"})).status_code == 422  # custom pages live under /p/
            page = (await c.post(f"{ADMIN}/pages", json={"path": "/p/our-story", "title": "Our story", "seo": {"title": "Our story | Pesaa"}})).json()["data"]
            pid = page["id"]
            bad = await c.post(f"{ADMIN}/pages/{pid}/sections", json={"type": "hero", "content": {"heading": "Hi", "primary_cta": {"label": "x", "href": "javascript:alert(1)"}}})
            assert bad.status_code == 422 and "website path" in bad.text
            await c.post(f"{ADMIN}/pages/{pid}/sections", json={"type": "hero", "content": {"heading": "Built in Kigali", "primary_cta": {"label": "Start", "href": "app:/register"}}})
            await c.post(f"{ADMIN}/pages/{pid}/sections", json={"type": "rich_text", "visible": False, "content": {"body": [{"type": "paragraph", "text": "Hidden draft"}]}})
            assert (await c.get(f"{PUBLIC}/page", params={"path": "/p/our-story"})).status_code == 404  # a draft is never public

            v1 = (await c.post(f"{ADMIN}/pages/{pid}/publish", json={"note": "First"})).json()["data"]
            assert (v1["status"], v1["published_version"], v1["pending_changes"]) == ("published", 1, False)
            live = (await c.get(f"{PUBLIC}/page", params={"path": "/p/our-story"})).json()["data"]
            assert [s["type"] for s in live["sections"]] == ["hero"] and live["version"] == 1  # the hidden section isn't public

            hero = v1["sections"][0]["id"]
            edited = (await c.patch(f"{ADMIN}/pages/{pid}/sections/{hero}", json={"content": {"heading": "Built across Africa"}})).json()["data"]
            assert edited["pending_changes"] is True
            assert (await c.get(f"{PUBLIC}/page", params={"path": "/p/our-story"})).json()["data"]["sections"][0]["content"]["heading"] == "Built in Kigali"
            assert (await c.post(f"{ADMIN}/pages/{pid}/publish")).json()["data"]["published_version"] == 2
            assert (await c.get(f"{PUBLIC}/page", params={"path": "/p/our-story"})).json()["data"]["sections"][0]["content"]["heading"] == "Built across Africa"

            back = (await c.post(f"{ADMIN}/pages/{pid}/revisions/restore", json={"version": 1})).json()["data"]
            assert back["published_version"] == 3
            assert (await c.get(f"{PUBLIC}/page", params={"path": "/p/our-story"})).json()["data"]["sections"][0]["content"]["heading"] == "Built in Kigali"
            versions = (await c.get(f"{ADMIN}/pages/{pid}/revisions")).json()["data"]
            assert [(v["version"], v["live"], v["restored_from"]) for v in versions] == [(3, True, 1), (2, False, None), (1, False, None)]

            assert (await c.post(f"{ADMIN}/pages/{pid}/unpublish")).json()["data"]["status"] == "unpublished"
            assert (await c.get(f"{PUBLIC}/page", params={"path": "/p/our-story"})).status_code == 404
            assert (await c.delete(f"{ADMIN}/pages/{pid}")).status_code == 409  # it has history: archive instead
            assert (await c.post(f"{ADMIN}/pages/{pid}/archive")).json()["data"]["status"] == "archived"
            assert (await c.post(f"{ADMIN}/pages/{pid}/restore")).json()["data"]["status"] == "unpublished"
    finally:
        app.dependency_overrides.clear()
    actions = set((await db.execute(select(AuditLog.action).where(AuditLog.entity_id == pid))).scalars().all())
    assert {"website.page_created", "website.section_added", "website.page_published", "website.page_version_restored", "website.page_archived"} <= actions


async def test_drafts_are_visible_only_through_a_signed_preview_link(db):
    client, _who, _owner = await setup(db)
    try:
        async with client as c:
            pid = (await c.post(f"{ADMIN}/pages", json={"path": "/p/launch", "title": "Launch"})).json()["data"]["id"]
            await c.post(f"{ADMIN}/pages/{pid}/sections", json={"type": "cta", "content": {"heading": "Coming soon"}})
            token = (await c.post(f"{ADMIN}/pages/{pid}/preview")).json()["data"]["token"]
            preview = await c.get(f"{PUBLIC}/preview", params={"token": token})
            assert preview.status_code == 200 and preview.json()["data"]["page"]["sections"][0]["content"]["heading"] == "Coming soon"
            assert preview.headers["cache-control"] == "no-store"
            assert (await c.get(f"{PUBLIC}/preview", params={"token": token + "x"})).status_code == 404
    finally:
        app.dependency_overrides.clear()


async def test_only_platform_administrators_reach_the_cms(db):
    client, who, owner = await setup(db)
    who["user"] = owner  # a business owner, not a platform administrator
    try:
        async with client as c:
            assert (await c.get(f"{ADMIN}/pages")).status_code == 403
            assert (await c.post(f"{ADMIN}/pages", json={"path": "/p/x", "title": "x"})).status_code == 403
            assert (await c.get(f"{PUBLIC}/sitemap")).status_code == 200  # the public side needs no login
    finally:
        app.dependency_overrides.clear()


async def test_the_website_own_pages_keep_their_address_and_stay_published(db):
    from app.modules.website import schemas, service
    client, who, _owner = await setup(db)
    home = await service.create_page(db, who["user"], schemas.PageCreate(path="/", title="Home"), kind="system")
    try:
        async with client as c:
            assert (await c.patch(f"{ADMIN}/pages/{home.id}", json={"path": "/p/home"})).status_code == 422
            await c.post(f"{ADMIN}/pages/{home.id}/sections", json={"type": "component", "content": {"name": "industry_showcase"}})
            assert (await c.post(f"{ADMIN}/pages/{home.id}/publish")).status_code == 200
            assert (await c.post(f"{ADMIN}/pages/{home.id}/unpublish")).status_code == 422
            assert (await c.post(f"{ADMIN}/pages/{home.id}/archive")).status_code == 422
            assert "/" in [r["path"] for r in (await c.get(f"{PUBLIC}/sitemap")).json()["data"]]
            # An empty built-in page can load today's content as draft sections, once; anchors keep links like /company#about working.
            company = await service.create_page(db, who["user"], schemas.PageCreate(path="/company", title="Company"), kind="system")
            loaded = (await c.post(f"{ADMIN}/pages/{company.id}/load-built-in")).json()["data"]
            assert loaded["status"] == "draft" and "about" in [s["content"].get("anchor") for s in loaded["sections"]]
            assert (await c.post(f"{ADMIN}/pages/{company.id}/load-built-in")).status_code == 409
            assert (await c.post(f"{ADMIN}/pages/{home.id}/load-built-in")).status_code == 422
    finally:
        app.dependency_overrides.clear()


async def test_menus_and_global_content_publish_as_a_whole_and_can_be_restored(db):
    client, _who, _owner = await setup(db)
    try:
        async with client as c:
            assert (await c.put(f"{ADMIN}/menus/footer_company", json={"items": [{"label": "Hack", "href": "javascript:x"}]})).status_code == 422
            await c.put(f"{ADMIN}/menus/footer_company", json={"items": [{"label": "About us", "href": "/company#about"}]})
            assert (await c.get(f"{PUBLIC}/menus")).json()["data"]["content"] is None  # saved, not published
            assert (await c.post(f"{ADMIN}/menus/publish")).json()["data"]["version"] == 1
            assert (await c.get(f"{PUBLIC}/menus")).json()["data"]["content"]["footer_company"][0]["label"] == "About us"
            assert (await c.put(f"{ADMIN}/settings", json={"email": "not-an-email"})).status_code == 422
            await c.put(f"{ADMIN}/settings", json={"company_name": "Pesaa", "email": "hello@pesaa.io",
                                                   "socials": [{"network": "linkedin", "url": "https://linkedin.com/company/pesaa"}]})
            await c.post(f"{ADMIN}/settings/publish")
            await c.put(f"{ADMIN}/settings", json={"company_name": "Pesaa", "email": "sales@pesaa.io"})
            await c.post(f"{ADMIN}/settings/publish")
            assert (await c.get(f"{PUBLIC}/settings")).json()["data"]["content"]["email"] == "sales@pesaa.io"
            await c.post(f"{ADMIN}/settings/revisions/restore", json={"version": 1})
            restored = (await c.get(f"{PUBLIC}/settings")).json()["data"]
            assert (restored["version"], restored["content"]["email"]) == (3, "hello@pesaa.io")
            # The overview counts what is waiting to publish (pages, menus and global content) and lists recent publishes.
            await c.put(f"{ADMIN}/menus/footer_company", json={"items": [{"label": "Careers", "href": "/careers"}]})
            overview = await c.get(f"{ADMIN}/overview")
            assert overview.status_code == 200, overview.text
            data = overview.json()["data"]
            assert data["pending_changes"] == 1 and {r["entity_type"] for r in data["recent"]} == {"menus", "settings"}
            assert (await c.get(f"{ADMIN}/history")).json()["data"]["total"] == 4
    finally:
        app.dependency_overrides.clear()


async def test_media_is_checked_reused_by_id_and_kept_while_in_use(db):
    client, _who, _owner = await setup(db)
    uploaded: list[str] = []
    try:
        async with client as c:
            svg = await c.post(f"{ADMIN}/media", files={"file": ("x.svg", b"<svg onload='alert(1)'/>", "image/svg+xml")})
            assert svg.status_code == 422
            fake = await c.post(f"{ADMIN}/media", files={"file": ("x.png", b"not an image", "image/png")})
            assert fake.status_code == 422
            image = (await c.post(f"{ADMIN}/media", files={"file": ("team.png", png(), "image/png")}, data={"alt": "Our team"})).json()["data"]
            uploaded.append(image["url"])
            assert (image["width"], image["height"], image["mime"]) == (40, 20, "image/png") and image["url"].startswith("/uploads/website/")
            pid = (await c.post(f"{ADMIN}/pages", json={"path": "/p/team", "title": "Team"})).json()["data"]["id"]
            await c.post(f"{ADMIN}/pages/{pid}/sections", json={"type": "media_split", "content": {"heading": "Team", "image": {"media_id": image["id"], "alt": "Team"}}})
            await c.post(f"{ADMIN}/pages/{pid}/publish")
            assert (await c.delete(f"{ADMIN}/media/{image['id']}")).status_code == 409  # still used
            replaced = (await c.put(f"{ADMIN}/media/{image['id']}/file", files={"file": ("team2.png", png((0, 0, 0)), "image/png")})).json()["data"]
            uploaded.append(replaced["url"])
            assert replaced["id"] == image["id"] and replaced["url"] != image["url"]  # same id everywhere, new file
            found = (await c.get(f"{PUBLIC}/media", params={"ids": image["id"]})).json()["data"]
            assert found[image["id"]]["url"] == replaced["url"]
    finally:
        app.dependency_overrides.clear()
        from app.integrations.storage import storage
        for url in uploaded:
            await storage.delete(url)


async def test_importing_the_built_in_site_is_complete_and_runs_once(db):
    from app.modules.website import service
    from app.modules.website.seed import import_builtin_content

    await empty_website(db)
    first = await import_builtin_content(db)
    assert "/" in first["pages"] and "/privacy" in first["pages"] and "/products/pos" in first["pages"]
    assert first["published"] == ["menus", "settings"]
    home = await service.public_page_by_path(db, "/")
    assert home and len(home["sections"]) == 7
    with pytest.raises(NotFoundError):  # imported as a draft: the built-in page keeps showing
        await service.public_page_by_path(db, "/company")
    again = await import_builtin_content(db)
    assert again == {"pages": [], "published": []}
