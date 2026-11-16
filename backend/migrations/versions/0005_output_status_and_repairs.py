"""output status and repairs (ADR 0029)

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-16 15:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("extracted_fields", schema=None) as batch_op:
        batch_op.add_column(sa.Column("output_repairs", sa.JSON(), nullable=True))
    with op.batch_alter_table("model_calls", schema=None, recreate="always") as batch_op:
        batch_op.add_column(sa.Column("attempt", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("output_status", sa.String(length=24), nullable=True))
        batch_op.create_check_constraint(
            op.f("ck_model_calls_output_status_values"),
            "output_status IS NULL OR output_status IN ('valid', 'valid_after_repair', 'invalid')",
        )


def downgrade() -> None:
    with op.batch_alter_table("model_calls", schema=None, recreate="always") as batch_op:
        batch_op.drop_constraint(op.f("ck_model_calls_output_status_values"), type_="check")
        batch_op.drop_column("output_status")
        batch_op.drop_column("attempt")
    with op.batch_alter_table("extracted_fields", schema=None) as batch_op:
        batch_op.drop_column("output_repairs")
