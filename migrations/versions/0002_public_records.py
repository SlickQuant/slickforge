"""public_records, public_salts and their guard trigger

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-01
"""

from __future__ import annotations

from alembic import op

from slickforge.core.ledger import schema

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for statement in schema.public_statements():
        op.execute(statement)


def downgrade() -> None:
    for statement in schema.public_drop_statements():
        op.execute(statement)
