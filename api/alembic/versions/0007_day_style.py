"""How your days should be shaped (learned from your end-of-day reviews) + richer reviews.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-09
"""
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE plan_style (
          id             smallint PRIMARY KEY CHECK (id = 1),
          break_min      int NOT NULL DEFAULT 10 CHECK (break_min BETWEEN 0 AND 30),
          max_block_min  int NOT NULL DEFAULT 90 CHECK (max_block_min BETWEEN 25 AND 120),
          focus_cap_min  int NOT NULL DEFAULT 300 CHECK (focus_cap_min BETWEEN 60 AND 600),
          history        jsonb NOT NULL DEFAULT '[]'::jsonb,   -- what changed, when, and why
          updated_at     timestamptz NOT NULL DEFAULT now()
        );
        ALTER TABLE checkins ADD COLUMN helpful text CHECK (helpful IN ('yes','somewhat','no'));
        ALTER TABLE checkins ADD COLUMN tags text[] NOT NULL DEFAULT '{}';
        ALTER TABLE checkins ADD COLUMN adjustments jsonb;
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE checkins DROP COLUMN adjustments, DROP COLUMN tags, DROP COLUMN helpful;
        DROP TABLE plan_style;
    """)
