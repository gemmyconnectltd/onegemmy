"""The website's built-in content, brought into the CMS once so it starts with exactly what the site shows today.

`seed/content.json` is exported from the website's own data (website/scripts/export-cms-content.mjs): products, industries, blog posts,
menus and the legal pages. The home page, footer menus and global content are written here from the website's code. Pages already
in the CMS are left alone, so running this again changes nothing. Published with no author ("System import").
"""
import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.website import schemas, service
from app.modules.website.models import WebsitePage, WebsiteRevision, WebsiteSection
from app.modules.website.seed_system import SYSTEM_SECTIONS

SEED = Path(__file__).parent / "seed" / "content.json"


class _System:
    id = None
    full_name = "System import"
    email = None


def _img(src: str | None, alt: str = "") -> dict | None:
    return {"src": src, "alt": alt} if src else None


HOME = [
    ("Hero", "hero", {
        "variant": "home", "eyebrow": "All-in-one business management", "heading": "Run, grow and\nsimplify your\nbusiness", "subtitle": "with Pesaa",
        "description": "Manage sales, inventory, finance, staff and multiple branches — all in one powerful and easy-to-use platform.",
        "primary_cta": {"label": "Get started", "href": "app:/register"}, "note": "Built for African businesses",
        "image": _img("/marketing/pesaa-tablet-owner.webp", "Illustrative shop owner with the designed Pesaa point-of-sale preview on her tablet"),
        "screen": _img("/screenshots/pos-current.webp", "Pesaa point of sale")}),
    ("Where Pesaa is used", "component", {"name": "global_reach_strip"}),
    ("Dashboard", "media_split", {
        "variant": "device", "eyebrow": "Real product. Real results.", "heading": "A complete dashboard\nfor better control",
        "description": "Get a real-time overview of your business. Track sales, manage inventory, monitor expenses and handle multiple branches — all from one place.",
        "cta": {"label": "Explore product", "href": "/products"},
        "image": _img("/screenshots/dashboard-current.webp", "Current Pesaa dashboard with sales, expenses and business performance")}),
    ("Core features", "feature_grid", {
        "variant": "home", "eyebrow": "Core features", "heading": "Powerful tools to run your business",
        "items": [{"title": "Sales & POS", "description": "Fast and flexible sales, from any device.", "icon": "ShoppingCart", "href": "/products/pos"},
                  {"title": "Inventory Management", "description": "Track stock, set alerts and avoid stockouts.", "icon": "Package", "href": "/products/inventory"}],
        "links": [{"label": "Accounting", "href": "/solutions#accounting", "icon": "ClipboardList"},
                  {"label": "Employees", "href": "/solutions#hr", "icon": "Users"},
                  {"label": "Reports & insights", "href": "/solutions#sales", "icon": "BarChart3"}]}),
    ("Mobile", "media_split", {
        "variant": "phones", "eyebrow": "Take Pesaa anywhere", "heading": "Manage your business\non the go",
        "description": "Access your business anytime, anywhere. Make sales, check stock, view reports and manage your team directly from your phone.",
        "cta": {"label": "Open Pesaa on mobile", "href": "app:/login", "icon": "Smartphone"}, "note": "Works in your browser. No app-store download needed.",
        "images": [_img("/screenshots/mobile-home-current.webp", "Current Pesaa mobile home screen"),
                   _img("/screenshots/mobile-pos-current.webp", "Current Pesaa mobile point of sale")],
        "bullets": [{"title": "Works offline", "description": "Keep selling even without internet.", "icon": "WifiOff"},
                    {"title": "Automatic sync", "description": "Queued sales sync when you reconnect.", "icon": "RefreshCw"}]}),
    ("Industries", "component", {"name": "industry_showcase"}),
    ("Reach, tax and security", "component", {"name": "trust_band"}),
]

FOOTER = {
    "footer_product": [("Point of Sale", "/products/pos"), ("Inventory", "/products/inventory"), ("Accounting", "/products/accounting"),
                       ("Sales & CRM", "/products/customers"), ("Pricing", "/pricing")],
    "footer_company": [("About us", "/company#about"), ("Our mission", "/company#mission"), ("Our values", "/company#values"),
                       ("Careers", "/careers"), ("Contact", "/contact")],
    "footer_resources": [("Blog", "/resources"), ("Impact", "/impact"), ("Sign In", "app:/login"), ("Get Started", "app:/register")],
    "footer_legal": [("Privacy Policy", "/privacy"), ("Terms of Service", "/terms"), ("Security", "/security")],
}

SETTINGS = {
    "company_name": "Pesaa", "tagline": "All-in-one business management platform by Pesaa.",
    "description": "An all-in-one ERP platform for point of sale, inventory, accounting, and HR — built to scale from a single location to a multi-branch operation.",
    "email": "info@pesaa.io", "address": "Kigali, Rwanda",
    "socials": [{"network": "github", "url": "https://github.com/gemmyconnectltd"}, {"network": "linkedin", "url": "https://linkedin.com/company/gemmyconnectltd"}],
    "default_cta": {"label": "Get started", "href": "app:/register"}, "copyright": "Pesaa. All rights reserved.",
    "default_seo": {"title": "Pesaa — ERP & Business Management Platform",
                    "description": "An all-in-one ERP platform for point of sale, inventory, accounting, and HR — built to scale from a single location to a multi-branch operation."},
}

# The website's other own pages: created as drafts (the site keeps showing its built-in version until one is published here).
DRAFT_SYSTEM = [("/company", "Company"), ("/solutions", "Solutions"), ("/impact", "Impact"), ("/careers", "Careers"), ("/security", "Security"),
                ("/contact", "Contact"), ("/pricing", "Pricing"), ("/products", "Products"), ("/industries", "Industries"), ("/resources", "Resources")]


def _nav_menu(items: list[dict]) -> list[dict]:
    return [{"label": i["title"], "href": i["href"], "description": i.get("description") or "", "icon": i.get("icon")} for i in items]


async def _fill_empty(db: AsyncSession, path: str, sections: list[tuple[str, str, dict]]) -> bool:
    """A built-in page imported before its content was: give it today's sections as a draft. Never touches a page that has
    sections or has ever been published (someone has worked on it)."""
    page = (await db.execute(select(WebsitePage).where(WebsitePage.path == path))).scalar_one_or_none()
    if page is None or not sections or page.sections or page.published_revision_id is not None:
        return False
    for position, (name, type_, content) in enumerate(sections):
        db.add(WebsiteSection(page_id=page.id, type=type_, title=name, content=schemas.validate_section(type_, content), position=position))
    await db.commit()
    return True


async def _make_page(db: AsyncSession, path: str, group: str, title: str, *, description: str | None = None, meta: dict | None = None,
                     sections: list[tuple[str, str, dict]] = (), kind: str = "system", publish: bool = True) -> bool:
    if (await db.execute(select(WebsitePage.id).where(WebsitePage.path == path))).first():
        return False
    page = WebsitePage(path=path, kind=kind, group=group, title=title, description=description, status="draft", seo={}, meta=meta or {})
    db.add(page)
    await db.flush()
    for position, (name, type_, content) in enumerate(sections):
        db.add(WebsiteSection(page_id=page.id, type=type_, title=name, content=schemas.validate_section(type_, content), position=position))
    await db.flush()
    page_id = page.id
    await db.commit()
    if publish:
        await service.publish_page(db, _System(), page_id, "Imported from the website's built-in content")
    return True


async def import_builtin_content(db: AsyncSession) -> dict:
    data = json.loads(SEED.read_text())
    made = []
    if await _make_page(db, "/", "page", "Home", description=SETTINGS["description"], sections=HOME):
        made.append("/")
    href = {i["id"]: i["href"] for i in data["products"] + data["industries"]}
    for group, items in (("product", data["products"]), ("industry", data["industries"])):
        for item in items:
            detail = data["details"].get(item["id"])
            if not detail or not item["href"].startswith(GROUP[group]):
                continue
            content = {"headline": detail["headline"], "intro": detail["intro"], "steps": [{"title": t, "description": d} for t, d in detail["steps"]],
                       "related": [href[r] for r in detail.get("related", []) if r in href], "note": detail.get("note", "")}
            if await _make_page(db, item["href"], group, item["title"], description=item["description"], kind="custom",
                                meta={"icon": item.get("icon"), "excerpt": item["description"]}, sections=[("Page body", "steps", content)]):
                made.append(item["href"])
    for post in data["posts"]:
        meta = {"category": post["category"], "read_time": post["readTime"], "excerpt": post["excerpt"], "image": _img(post["image"], post["title"]),
                "icon": post.get("icon")}
        body = {"body": [{"type": "paragraph", "text": p} for p in post["body"]]}
        if await _make_page(db, f"/resources/{post['slug']}", "post", post["title"], description=post["excerpt"], kind="custom", meta=meta,
                            sections=[("Article", "rich_text", body)]):
            made.append(f"/resources/{post['slug']}")
    for path, doc in data["legal"].items():
        if await _make_page(db, path, "legal", doc["title"], description=f"Last updated: {doc['lastUpdated']}",
                            sections=[("Policy text", "rich_text", {"body": doc["blocks"]})]):
            made.append(path)
    for path, title in DRAFT_SYSTEM:
        sections = SYSTEM_SECTIONS.get(path, [])
        if await _make_page(db, path, "page", title, sections=sections, publish=False):
            made.append(f"{path} (draft)")
        elif await _fill_empty(db, path, sections):
            made.append(f"{path} (draft, content added)")

    published = []
    if not (await db.execute(select(WebsiteRevision.id).where(WebsiteRevision.entity_type == "menus").limit(1))).first():
        menus = {"header_product": _nav_menu(data["products"]),
                 "header_solutions": [{"label": "By industry", "href": "/industries", "children": _nav_menu(data["industries"])},
                                      {"label": "By business need", "href": "/solutions", "children": _nav_menu(data["business_needs"])}],
                 "header_resources": _nav_menu(data["resources"]),
                 **{key: [{"label": label, "href": link} for label, link in links] for key, links in FOOTER.items()}}
        for key, items in menus.items():
            await service.update_menu(db, _System(), key, schemas.MenuUpdate(items=items))
        await service.publish_site(db, _System(), "menus", "Imported from the website's built-in content")
        published.append("menus")
    if not (await db.execute(select(WebsiteRevision.id).where(WebsiteRevision.entity_type == "settings").limit(1))).first():
        await service.update_settings(db, _System(), SETTINGS)
        await service.publish_site(db, _System(), "settings", "Imported from the website's built-in content")
        published.append("settings")
    return {"pages": made, "published": published}


GROUP = {"product": "/products/", "industry": "/industries/"}
