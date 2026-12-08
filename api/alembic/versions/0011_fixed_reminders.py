"""Fixed-time tasks (meetings, appointments: pinned exactly where you put them) and reminders.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-09
"""
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE tasks ADD COLUMN fixed boolean NOT NULL DEFAULT false;         -- starts exactly at not_before
        ALTER TABLE tasks ADD COLUMN remind_min integer CHECK (remind_min BETWEEN 0 AND 1440);  -- minutes before
        ALTER TABLE tasks ADD COLUMN alarm boolean NOT NULL DEFAULT false;          -- ring like an alarm on the phone
        ALTER TABLE tasks ADD CONSTRAINT tasks_fixed_needs_time CHECK (NOT fixed OR not_before IS NOT NULL);
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE tasks DROP CONSTRAINT tasks_fixed_needs_time;
        ALTER TABLE tasks DROP COLUMN alarm, DROP COLUMN remind_min, DROP COLUMN fixed;
    """)
