"""add prereq workbench tables (P1: prereq_edge + ku_alias)

Revision ID: prq1a2b3c4d5
Revises: rin1a2b3c4d5
Create Date: 2026-10-24

边工作台（prereq_edge）承载先修边的 reason/source/review_status 审核流，
发布时回写 knowledge_units 双列 JSONB，不替换既有消费者；
ku_alias 承载 legacy KU id（ctsf / cnmath / 规范集内部改名）到规范 KU 的
映射与退役审计。两表均为新增，不动任何既有表。
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "prq1a2b3c4d5"
down_revision: Union[str, Sequence[str], None] = "phy1a2b3c4d5e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "prereq_edge",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("ku_id", sa.String(length=100), nullable=False),
        sa.Column("prerequisite_ku_id", sa.String(length=100), nullable=False),
        sa.Column(
            "strength", sa.String(length=10), server_default=sa.text("'hard'"),
            nullable=False,
        ),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "source", sa.String(length=30), server_default=sa.text("'existing'"),
            nullable=False,
        ),
        sa.Column(
            "review_status", sa.String(length=20),
            server_default=sa.text("'draft'"), nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.CheckConstraint(
            "strength IN ('hard','soft')", name="ck_prereq_edge_strength"
        ),
        sa.CheckConstraint(
            "review_status IN ('draft','auto_checked','approved')",
            name="ck_prereq_edge_review_status",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("ku_id", "prerequisite_ku_id", name="uq_prereq_edge_pair"),
    )
    op.create_index(
        "ix_prereq_edge_prerequisite", "prereq_edge", ["prerequisite_ku_id"]
    )
    op.create_index("ix_prereq_edge_review_status", "prereq_edge", ["review_status"])

    op.create_table(
        "ku_alias",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("legacy_id", sa.String(length=120), nullable=False),
        sa.Column("legacy_source", sa.String(length=30), nullable=False),
        sa.Column("canonical_id", sa.String(length=100), nullable=True),
        sa.Column("match_method", sa.String(length=30), nullable=False),
        sa.Column("confidence", sa.String(length=10), nullable=False),
        sa.Column("group_id", sa.String(length=64), nullable=True),
        sa.Column(
            "status", sa.String(length=20), server_default=sa.text("'auto'"),
            nullable=False,
        ),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("legacy_id", "canonical_id", name="uq_ku_alias_pair"),
    )
    op.create_index("ix_ku_alias_legacy", "ku_alias", ["legacy_id"])
    op.create_index("ix_ku_alias_canonical", "ku_alias", ["canonical_id"])


def downgrade() -> None:
    op.drop_index("ix_ku_alias_canonical", table_name="ku_alias")
    op.drop_index("ix_ku_alias_legacy", table_name="ku_alias")
    op.drop_table("ku_alias")
    op.drop_index("ix_prereq_edge_review_status", table_name="prereq_edge")
    op.drop_index("ix_prereq_edge_prerequisite", table_name="prereq_edge")
    op.drop_table("prereq_edge")
