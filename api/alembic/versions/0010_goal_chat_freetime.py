"""Goals become first-class pages with their own AI conversation; free-time suggestions become nudges.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-09
"""
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE goal_comments (
          id         bigserial PRIMARY KEY,
          goal_id    bigint NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
          body       text NOT NULL,
          source     text NOT NULL DEFAULT 'pc' CHECK (source IN ('pc','mobile','ai')),
          change_set jsonb,
          created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX goal_comments_goal_idx ON goal_comments (goal_id, created_at);
        ALTER TABLE nudges DROP CONSTRAINT nudges_kind_check;
        ALTER TABLE nudges ADD CONSTRAINT nudges_kind_check CHECK (kind IN ('avoidance','drift','experiment','freetime'));
        ALTER TABLE nudges ADD COLUMN suggestions jsonb;
        ALTER TABLE nudges ADD COLUMN gap_start timestamptz;
        ALTER TABLE nudges ADD COLUMN gap_end timestamptz;
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE nudges DROP COLUMN gap_end, DROP COLUMN gap_start, DROP COLUMN suggestions;
        DELETE FROM nudges WHERE kind = 'freetime';
        ALTER TABLE nudges DROP CONSTRAINT nudges_kind_check;
        ALTER TABLE nudges ADD CONSTRAINT nudges_kind_check CHECK (kind IN ('avoidance','drift','experiment'));
        DROP TABLE goal_comments;
    """)
