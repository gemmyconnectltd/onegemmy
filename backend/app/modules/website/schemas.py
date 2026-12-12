"""Website CMS content schemas. Every section type has one checked shape; nothing is free HTML or code.

Text is plain text. Rich text is a list of blocks (paragraph, heading, list, quote) whose inline text may use **bold**, *italic*
and [label](link): the website renders it as React elements, never as HTML, so nothing typed here can run as a script.
Links are checked: a website path ("/pricing", "#features"), an app page ("app:/register", built from the app's own domain),
https:// / http://, mailto: or tel:. Images are either a file the website already ships ("/marketing/…", "/screenshots/…") or an
upload from the Media Library (by id).
"""
import re
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

Short = Annotated[str, Field(max_length=200)]
Medium = Annotated[str, Field(max_length=600)]
Long = Annotated[str, Field(max_length=4000)]

_LINK = re.compile(r"^(/(?!/)[^\s]*|#[A-Za-z0-9_-]+|app:/[^\s]*|https?://[^\s]+|mailto:[^\s@]+@[^\s@]+|tel:\+?[0-9 ()-]{4,})$")
_ICON = re.compile(r"^[A-Z][A-Za-z0-9]{1,40}$")  # a lucide icon name, e.g. ShoppingCart
_INLINE_LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")


def check_href(value: str) -> str:
    value = (value or "").strip()
    if not _LINK.match(value) or value.lower().startswith(("javascript:", "data:", "vbscript:")):
        raise ValueError("Use a website path (/pricing), an app page (app:/register), https://…, mailto: or tel:")
    return value


Icon = Annotated[str, Field(max_length=41)]


def _icon(value: str | None) -> str | None:
    if value and not _ICON.match(value):
        raise ValueError("Use an icon name such as ShoppingCart")
    return value


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Link(Strict):
    label: Short
    href: str
    icon: Annotated[str, Field(max_length=41)] | None = None

    _href = field_validator("href")(lambda cls, v: check_href(v))
    _icon = field_validator("icon")(lambda cls, v: _icon(v))


class Media(Strict):
    """An image: an upload from the Media Library (media_id) or a file the website ships (src starting with /)."""
    media_id: uuid.UUID | None = None
    src: str | None = Field(default=None, max_length=300)
    alt: Short = ""

    @model_validator(mode="after")
    def _one(self):
        if not self.media_id and not self.src:
            raise ValueError("Choose an image from the Media Library")
        if self.src and not (self.src.startswith("/") and not self.src.startswith("//") and ".." not in self.src):
            raise ValueError("An image path starts with / (a website file) or comes from the Media Library")
        return self




class Block(Strict):
    type: Literal["paragraph", "heading", "list", "quote"]
    text: Long = ""
    items: list[Medium] = []

    @model_validator(mode="after")
    def _links(self):
        for text in [self.text, *self.items]:
            for _label, href in _INLINE_LINK.findall(text):
                check_href(href)
        return self


RichText = Annotated[list[Block], Field(max_length=200)]


# ── Section types ────────────────────────────────────────────────────────────

class Section(Strict):
    """Every section can carry an anchor, so links like /company#about land on it."""
    anchor: Annotated[str, Field(max_length=60, pattern=r"^[a-z0-9-]*$")] = ""


class Hero(Section):
    eyebrow: Short = ""
    heading: Short
    subtitle: Short = ""
    description: Medium = ""
    primary_cta: Link | None = None
    secondary_cta: Link | None = None
    image: Media | None = None
    note: Short = ""
    background: Literal["white", "light", "brand", "dark"] = "white"
    # page: the standard page header; home: the home page hero with the device preview and the illustrative figures
    variant: Literal["page", "home"] = "page"
    screen: Media | None = None  # the app screen shown on the device in the photo (home variant)


class FeatureItem(Strict):
    title: Short
    description: Medium = ""
    icon: Icon | None = None
    image: Media | None = None
    href: str | None = None
    visible: bool = True

    _icon = field_validator("icon")(lambda cls, v: _icon(v))
    _href = field_validator("href")(lambda cls, v: check_href(v) if v else v)


class FeatureGrid(Section):
    eyebrow: Short = ""
    heading: Short = ""
    description: Medium = ""
    items: Annotated[list[FeatureItem], Field(max_length=40)] = []
    links: Annotated[list[Link], Field(max_length=12)] = []
    variant: Literal["cards", "home"] = "cards"  # home: the compact feature row of the home page


class Bullet(Strict):
    title: Short
    description: Medium = ""
    icon: Icon | None = None

    _icon = field_validator("icon")(lambda cls, v: _icon(v))


class MediaSplit(Section):
    eyebrow: Short = ""
    heading: Short
    description: Medium = ""
    cta: Link | None = None
    note: Short = ""
    image: Media | None = None
    image_side: Literal["left", "right"] = "right"
    bullets: Annotated[list[Bullet], Field(max_length=12)] = []
    # plain: an image beside the text; device: a screenshot in a laptop frame; phones: two phone screenshots
    variant: Literal["plain", "device", "phones"] = "plain"
    images: Annotated[list[Media], Field(max_length=3)] = []  # the phone screenshots (phones variant)


class Stat(Strict):
    value: Annotated[str, Field(max_length=40)]
    label: Short
    description: Medium = ""
    # manual: a figure typed in here (shown as such); live:<key>: read from the platform's real counts (businesses, countries…)
    source: Annotated[str, Field(pattern=r"^(manual|live:[a-z_]+)$")] = "manual"


class Stats(Section):
    heading: Short = ""
    description: Medium = ""
    items: Annotated[list[Stat], Field(max_length=12)] = []


class Testimonial(Strict):
    name: Short
    company: Short = ""
    role: Short = ""
    quote: Long
    image: Media | None = None
    visible: bool = True


class Testimonials(Section):
    heading: Short = ""
    items: Annotated[list[Testimonial], Field(max_length=40)] = []


class FaqItem(Strict):
    question: Medium
    answer: RichText
    category: Short = ""
    visible: bool = True


class Faq(Section):
    heading: Short = ""
    description: Medium = ""
    items: Annotated[list[FaqItem], Field(max_length=100)] = []


class Cta(Section):
    heading: Short
    description: Medium = ""
    primary_cta: Link | None = None
    secondary_cta: Link | None = None
    background: Literal["brand", "light", "dark"] = "brand"
    image: Media | None = None


class Logo(Strict):
    name: Short
    image: Media | None = None
    href: str | None = None
    caption: Medium = ""

    _href = field_validator("href")(lambda cls, v: check_href(v) if v else v)


class LogoStrip(Section):
    heading: Short = ""
    items: Annotated[list[Logo], Field(max_length=40)] = []


class RichTextSection(Section):
    heading: Short = ""
    body: RichText


class Step(Strict):
    title: Short
    description: Medium = ""


class Steps(Section):
    """The body of a product or industry page: headline, intro, steps, related pages and a note."""
    headline: Short
    intro: Medium = ""
    steps: Annotated[list[Step], Field(max_length=20)] = []
    related: Annotated[list[Annotated[str, Field(max_length=200)]], Field(max_length=12)] = []  # paths of related pages
    note: Medium = ""

    _related = field_validator("related")(lambda cls, v: [check_href(p) for p in v])


class ContactDetail(Strict):
    label: Short
    value: Short
    href: str | None = None

    _href = field_validator("href")(lambda cls, v: check_href(v) if v else v)


class ContactForm(Section):
    """Words around the contact form only: the form's fields, checks and spam protection stay in the website and the API."""
    heading: Short = ""
    description: Medium = ""
    details: Annotated[list[ContactDetail], Field(max_length=12)] = []
    labels: dict[Annotated[str, Field(max_length=40)], Short] = {}
    submit_label: Short = ""
    success_message: Medium = ""
    error_message: Medium = ""


class PricingIntro(Section):
    """Words around the plans. The plans and prices themselves always come from billing (GET /public/pricing)."""
    eyebrow: Short = ""
    heading: Short = ""
    description: Medium = ""
    notes: Annotated[list[Medium], Field(max_length=12)] = []


COMPONENTS = ("product_directory", "industry_directory", "industry_showcase", "global_reach", "global_reach_strip", "trust_band", "trust_badges", "plan_comparison", "pricing_plans",
              "feature_showcase", "product_demo", "contact_form_component")


class Component(Section):
    """A part of the website that is still built in code (it shows live data or an interactive design): placed, ordered, shown or
    hidden here, with an optional heading."""
    name: Literal[COMPONENTS]  # type: ignore[valid-type]
    heading: Short = ""
    description: Medium = ""


SECTION_TYPES: dict[str, type[Strict]] = {
    "hero": Hero, "feature_grid": FeatureGrid, "media_split": MediaSplit, "stats": Stats, "testimonials": Testimonials, "faq": Faq,
    "cta": Cta, "logo_strip": LogoStrip, "rich_text": RichTextSection, "steps": Steps, "contact": ContactForm,
    "pricing_intro": PricingIntro, "component": Component,
}


def validate_section(type_: str, content: Any) -> dict:
    model = SECTION_TYPES.get(type_)
    if model is None:
        raise ValueError(f"Unknown section type '{type_}'")
    return model.model_validate(content or {}).model_dump(mode="json")


# ── Menus and settings ───────────────────────────────────────────────────────

MENU_KEYS = {"header_product": "Header: Product", "header_solutions": "Header: Solutions", "header_resources": "Header: Resources",
             "header_links": "Header: other links", "footer_product": "Footer: Product", "footer_company": "Footer: Company",
             "footer_resources": "Footer: Resources", "footer_legal": "Footer: Legal"}


class MenuItem(Strict):
    label: Short
    href: str
    description: Medium = ""
    icon: Icon | None = None
    image: Media | None = None
    visible: bool = True
    children: Annotated[list[MenuItem], Field(max_length=30)] = []

    _href = field_validator("href")(lambda cls, v: check_href(v))
    _icon = field_validator("icon")(lambda cls, v: _icon(v))

    @model_validator(mode="after")
    def _depth(self):
        if any(child.children for child in self.children):
            raise ValueError("Menus go two levels deep at most")
        return self


class Social(Strict):
    network: Literal["linkedin", "x", "facebook", "instagram", "youtube", "tiktok", "github", "whatsapp"]
    url: str

    @field_validator("url")
    @classmethod
    def _url(cls, v: str) -> str:
        if not re.match(r"^https://[^\s]+$", v):
            raise ValueError("Use the full https:// address of the profile")
        return v


class Announcement(Strict):
    enabled: bool = False
    text: Medium = ""
    link: Link | None = None
    tone: Literal["info", "success", "warning"] = "info"


class DefaultSeo(Strict):
    title: Short = ""
    description: Medium = ""
    og_image: Media | None = None


class GlobalSettings(Strict):
    company_name: Short = "Pesaa"
    tagline: Short = ""
    description: Medium = ""
    logo: Media | None = None
    favicon: Media | None = None
    email: Annotated[str, Field(max_length=200)] = ""
    phone: Annotated[str, Field(max_length=40)] = ""
    address: Medium = ""
    socials: Annotated[list[Social], Field(max_length=10)] = []
    default_cta: Link | None = None
    copyright: Short = ""
    announcement: Announcement = Announcement()
    default_seo: DefaultSeo = DefaultSeo()

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        if v and not re.match(r"^[^\s@]+@[^\s@]+\.[^\s@]+$", v):
            raise ValueError("Enter a valid email address")
        return v


# ── API shapes ───────────────────────────────────────────────────────────────

PATH = re.compile(r"^/([a-z0-9]+(-[a-z0-9]+)*(/[a-z0-9]+(-[a-z0-9]+)*)*)?$")
Group = Literal["page", "product", "industry", "post", "legal"]


def normalize_path(value: str) -> str:
    value = value.strip().lower().rstrip("/") or "/"
    if not PATH.match(value):
        raise ValueError("A page address uses lowercase letters, numbers and dashes, e.g. /about-us")
    return value


class Seo(Strict):
    title: Short = ""
    description: Medium = ""
    canonical: str | None = None
    og_title: Short = ""
    og_description: Medium = ""
    og_image: Media | None = None
    index: bool = True  # robots: let search engines index this page

    @field_validator("canonical")
    @classmethod
    def _canonical(cls, v: str | None) -> str | None:
        if v and not re.match(r"^https://[^\s]+$", v):
            raise ValueError("The canonical address must be a full https:// URL")
        return v or None


class PageMeta(Strict):
    """Extra details for a post (Resources) or a listing card: category, reading time, excerpt, card image, icon."""
    category: Short = ""
    read_time: Annotated[str, Field(max_length=30)] = ""
    excerpt: Medium = ""
    image: Media | None = None
    icon: Icon | None = None

    _icon = field_validator("icon")(lambda cls, v: _icon(v))


class PageCreate(Strict):
    path: Annotated[str, Field(max_length=200)]
    group: Group = "page"
    title: Short
    description: Medium | None = None
    seo: Seo = Seo()
    meta: PageMeta = PageMeta()

    _path = field_validator("path")(lambda cls, v: normalize_path(v))


class PageUpdate(Strict):
    path: Annotated[str, Field(max_length=200)] | None = None
    title: Short | None = None
    description: Medium | None = None
    seo: Seo | None = None
    meta: PageMeta | None = None

    _path = field_validator("path")(lambda cls, v: normalize_path(v) if v is not None else v)


class SectionCreate(Strict):
    type: Annotated[str, Field(max_length=30)]
    title: Short = ""
    content: dict = {}
    visible: bool = True
    position: int | None = None


class SectionUpdate(Strict):
    title: Short | None = None
    content: dict | None = None
    visible: bool | None = None


class Reorder(Strict):
    section_ids: list[uuid.UUID]


class PublishRequest(Strict):
    note: Annotated[str, Field(max_length=500)] | None = None


class RestoreRequest(Strict):
    version: int
    publish: bool = True  # publish the restored content at once (else it becomes the draft to review first)
    note: Annotated[str, Field(max_length=500)] | None = None


class MenuUpdate(Strict):
    items: Annotated[list[MenuItem], Field(max_length=60)]


class MediaUpdate(Strict):
    alt: Short


class SectionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    type: str
    title: str
    content: dict
    position: int
    visible: bool
    updated_at: datetime | None = None


class PageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    path: str
    kind: str
    group: str
    title: str
    description: str | None
    status: str
    seo: dict
    meta: dict
    published_at: datetime | None
    archived_at: datetime | None
    created_at: datetime | None
    updated_at: datetime | None
    pending_changes: bool = False  # the draft differs from what is published
    published_version: int | None = None
    sections: list[SectionRead] = []


def errors(exc: ValidationError) -> str:
    first = exc.errors()[0] if exc.errors() else {}
    where = ".".join(str(p) for p in first.get("loc", ()) if p != "__root__")
    message = str(first.get("msg", "Invalid content")).removeprefix("Value error, ")
    return f"{where}: {message}" if where else message
