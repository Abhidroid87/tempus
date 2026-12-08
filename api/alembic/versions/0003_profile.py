"""Personal profile from the onboarding interview (one row): what you do, want, why, how you work.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-08
"""
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE profile (
          id         smallint PRIMARY KEY DEFAULT 1 CHECK (id = 1),  -- single-user OS: exactly one profile
          answers    jsonb NOT NULL DEFAULT '{}',   -- your words, per interview question
          summary    jsonb NOT NULL DEFAULT '{}',   -- structured read the planner uses
          updated_at timestamptz NOT NULL DEFAULT now()
        );
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS profile")
