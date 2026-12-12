"""Website CMS: the public website's pages, their sections, menus, global settings, media and published revisions.

The rows of pages, sections, menus and settings are the WORKING COPY (drafts). The public website never reads them: it reads
`WebsiteRevision` snapshots, which are written only by publishing. So a draft can never leak, a published page stays as it was
until the next publish, a page and all its sections go live together, and restoring is publishing an older snapshot again.
Platform-level content: no tenant columns.
"""
import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.models import TimestampMixin, UUIDPKMixin


class WebsitePage(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "website_pages"
    # Where the page lives on the website ("/", "/pricing", "/products/pos", "/resources/stock-count", "/p/our-story").
    path: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    # system: an existing route of the website (its path can't change and it can't be archived); custom: created here.
    kind: Mapped[str] = mapped_column(String(10), nullable=False, default="custom")
    # page | product | industry | post | legal: which family of routes and which template the website uses.
    group: Mapped[str] = mapped_column(String(12), nullable=False, default="page")
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # draft (never published) | published | unpublished | archived
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="draft")
    seo: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    meta: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)  # e.g. a post's category, read time, excerpt, image
    published_revision_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    sections = relationship("WebsiteSection", back_populates="page", lazy="selectin", cascade="all, delete-orphan",
                            order_by="WebsiteSection.position")


class WebsiteSection(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "website_sections"
    page_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("website_pages.id", ondelete="CASCADE"), nullable=False)
    type: Mapped[str] = mapped_column(String(30), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="")  # the editor's name for it ("Hero", "Pricing FAQ")
    content: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)  # validated against the type's schema
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    visible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    page = relationship("WebsitePage", back_populates="sections")
    __table_args__ = (Index("ix_website_sections_page", "page_id", "position"),)


class WebsiteMenu(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "website_menus"
    key: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)  # header_product, header_solutions, header_resources, footer…
    title: Mapped[str] = mapped_column(String(100), nullable=False)
    items: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class WebsiteSettings(TimestampMixin, Base):
    """One row (id 1): company details, contacts, social links, default call to action, announcement banner, default SEO."""
    __tablename__ = "website_settings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    content: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class WebsiteRevision(UUIDPKMixin, Base):
    """A published snapshot: of one page with its sections (entity page/<page id>), of all menus (menus/all) or of the global settings
    (settings/all). Append-only: publishing adds a version, restoring publishes an older snapshot as a new version."""
    __tablename__ = "website_revisions"
    entity_type: Mapped[str] = mapped_column(String(10), nullable=False)  # page | menus | settings
    entity_key: Mapped[str] = mapped_column(String(64), nullable=False)  # the page id, or "all"
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    restored_from: Mapped[int | None] = mapped_column(Integer, nullable=True)  # the version this one republished, if any
    published_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (UniqueConstraint("entity_type", "entity_key", "version", name="uq_website_revision_version"),
                      Index("ix_website_revisions_entity", "entity_type", "entity_key"))


class WebsiteMedia(UUIDPKMixin, Base):
    """An uploaded image. The file is in upload storage (`path`, served at /uploads/…); never in the database."""
    __tablename__ = "website_media"
    path: Mapped[str] = mapped_column(String(300), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    mime: Mapped[str] = mapped_column(String(50), nullable=False)
    size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    alt: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
