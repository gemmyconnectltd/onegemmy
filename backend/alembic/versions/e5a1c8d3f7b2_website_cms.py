"""Website CMS: pages, sections, menus, global settings, media and published revisions

Revision ID: e5a1c8d3f7b2
Revises: d9f4b2c7e1a3

New tables only; nothing existing changes. The public website keeps its built-in content until pages are published here.
Rollback: `alembic downgrade d9f4b2c7e1a3` drops the six tables (uploaded files stay in upload storage).
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

from alembic import op

revision: str = "e5a1c8d3f7b2"
down_revision: str | None = "d9f4b2c7e1a3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = pg.UUID(as_uuid=True)
JSONB = pg.JSONB()


def _stamps():
    return [sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)]


def _user(name: str):
    return sa.Column(name, UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


def upgrade() -> None:
    op.create_table(
        "website_pages",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("path", sa.String(200), nullable=False, unique=True),
        sa.Column("kind", sa.String(10), nullable=False, server_default="custom"),
        sa.Column("group", sa.String(12), nullable=False, server_default="page"),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(12), nullable=False, server_default="draft"),
        sa.Column("seo", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("meta", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("published_revision_id", UUID, nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        _user("created_by"), _user("updated_by"), *_stamps(),
    )
    op.create_table(
        "website_sections",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("page_id", UUID, sa.ForeignKey("website_pages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("type", sa.String(30), nullable=False),
        sa.Column("title", sa.String(200), nullable=False, server_default=""),
        sa.Column("content", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("visible", sa.Boolean(), nullable=False, server_default=sa.true()),
        _user("updated_by"), *_stamps(),
    )
    op.create_index("ix_website_sections_page", "website_sections", ["page_id", "position"])
    op.create_table(
        "website_menus",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("key", sa.String(30), nullable=False, unique=True),
        sa.Column("title", sa.String(100), nullable=False),
        sa.Column("items", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        _user("updated_by"), *_stamps(),
    )
    op.create_table(
        "website_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("content", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        _user("updated_by"), *_stamps(),
    )
    op.create_table(
        "website_revisions",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("entity_type", sa.String(10), nullable=False),
        sa.Column("entity_key", sa.String(64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("snapshot", JSONB, nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("restored_from", sa.Integer(), nullable=True),
        _user("published_by"),
        sa.Column("published_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("entity_type", "entity_key", "version", name="uq_website_revision_version"),
    )
    op.create_index("ix_website_revisions_entity", "website_revisions", ["entity_type", "entity_key"])
    op.create_table(
        "website_media",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("path", sa.String(300), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("mime", sa.String(50), nullable=False),
        sa.Column("size", sa.BigInteger(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("alt", sa.String(300), nullable=False, server_default=""),
        _user("uploaded_by"), *_stamps(),
    )


def downgrade() -> None:
    for table in ("website_media", "website_revisions", "website_settings", "website_menus", "website_sections", "website_pages"):
        op.drop_table(table)
