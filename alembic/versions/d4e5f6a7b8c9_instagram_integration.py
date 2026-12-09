"""instagram integration tables

Revision ID: d4e5f6a7b8c9
Revises: e089f6638274
Create Date: 2026-12-08 19:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic.
revision: str = "d4e5f6a7b8c9"
down_revision: str | None = "e089f6638274"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "instagram_accounts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("ig_user_id", sa.String(length=64), nullable=False),
        sa.Column("username", sa.String(length=120), nullable=True),
        sa.Column("page_id", sa.String(length=64), nullable=True),
        sa.Column("access_token", sa.Text(), nullable=False),
        sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "conectado_em",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_instagram_accounts_id"),
        "instagram_accounts",
        ["id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_instagram_accounts_ig_user_id"),
        "instagram_accounts",
        ["ig_user_id"],
        unique=True,
    )

    op.create_table(
        "instagram_publications",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("post_id", sa.Integer(), nullable=False),
        sa.Column("media_type", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("container_id", sa.String(length=64), nullable=True),
        sa.Column("media_id", sa.String(length=64), nullable=True),
        sa.Column("erro", sa.Text(), nullable=True),
        sa.Column(
            "criado_em",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["post_id"], ["posts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_instagram_publications_id"),
        "instagram_publications",
        ["id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_instagram_publications_post_id"),
        "instagram_publications",
        ["post_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_instagram_publications_status"),
        "instagram_publications",
        ["status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_instagram_publications_status"),
        table_name="instagram_publications",
    )
    op.drop_index(
        op.f("ix_instagram_publications_post_id"),
        table_name="instagram_publications",
    )
    op.drop_index(
        op.f("ix_instagram_publications_id"),
        table_name="instagram_publications",
    )
    op.drop_table("instagram_publications")

    op.drop_index(
        op.f("ix_instagram_accounts_ig_user_id"),
        table_name="instagram_accounts",
    )
    op.drop_index(
        op.f("ix_instagram_accounts_id"),
        table_name="instagram_accounts",
    )
    op.drop_table("instagram_accounts")
