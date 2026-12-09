"""Proactive coaching nudges: "coach" (momentum and unplanned time) and "checkin" (what are you doing now?).

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-09
"""
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE nudges DROP CONSTRAINT nudges_kind_check;
        ALTER TABLE nudges ADD CONSTRAINT nudges_kind_check
          CHECK (kind IN ('avoidance','drift','experiment','freetime','coach','checkin'));
    """)


def downgrade() -> None:
    op.execute("""
        DELETE FROM nudges WHERE kind IN ('coach','checkin');
        ALTER TABLE nudges DROP CONSTRAINT nudges_kind_check;
        ALTER TABLE nudges ADD CONSTRAINT nudges_kind_check CHECK (kind IN ('avoidance','drift','experiment','freetime'));
    """)
