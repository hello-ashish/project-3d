"""Phase 5 non-destructive geometry editing operation references

Revision ID: 20261129_0005
Revises: 20261129_0004
Create Date: 2026-11-29 16:10:00+00:00
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261129_0005"
down_revision = "20261129_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "edit_operations",
        sa.Column("original_geometry_ref", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "edit_operations",
        sa.Column("result_geometry_ref", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("edit_operations", "result_geometry_ref")
    op.drop_column("edit_operations", "original_geometry_ref")
