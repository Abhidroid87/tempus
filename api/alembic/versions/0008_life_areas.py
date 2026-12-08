"""Life areas (work, learning, health, home, money, people, other): colour and covers in the UI.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-09
"""
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

AREAS = "('work','learning','health','home','money','people','other')"


def upgrade() -> None:
    op.execute(f"""
        ALTER TABLE tasks ADD COLUMN area text NOT NULL DEFAULT 'other' CHECK (area IN {AREAS});
        ALTER TABLE goals ADD COLUMN area text NOT NULL DEFAULT 'other' CHECK (area IN {AREAS});
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE tasks DROP COLUMN area; ALTER TABLE goals DROP COLUMN area;")
