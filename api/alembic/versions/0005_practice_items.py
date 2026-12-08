"""Practice items: lessons/pieces learned inside a goal's recurring slots (not scheduled on their own).

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-09
"""
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE tasks ADD COLUMN practice boolean NOT NULL DEFAULT false;
        ALTER TABLE tasks ADD CONSTRAINT tasks_practice_needs_goal CHECK (NOT practice OR goal_id IS NOT NULL);
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE tasks DROP CONSTRAINT tasks_practice_needs_goal; ALTER TABLE tasks DROP COLUMN practice;")
