"""Ingestion run log, and price_coverage.adjusted_through for corporate-action staleness.

Revision ID: 626bec60d258
Revises: 5d13d29b1f86
Create Date: 2026-12-17 10:34:03.574583
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "626bec60d258"
down_revision: str | None = "5d13d29b1f86"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ingestion_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("job", sa.String(length=32), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "running",
                "succeeded",
                "partial",
                "failed",
                name="run_status",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("succeeded", sa.Integer(), nullable=False),
        sa.Column("failed", sa.Integer(), nullable=False),
        sa.Column("errors", sa.JSON(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ingestion_runs")),
    )
    with op.batch_alter_table("price_coverage", schema=None) as batch_op:
        batch_op.add_column(sa.Column("adjusted_through", sa.Date(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("price_coverage", schema=None) as batch_op:
        batch_op.drop_column("adjusted_through")

    op.drop_table("ingestion_runs")
