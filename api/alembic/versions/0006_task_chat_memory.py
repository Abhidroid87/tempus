"""Per-task conversation with the AI, what it learned per task, and a log of what it did.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-09
"""
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE task_comments DROP CONSTRAINT task_comments_source_check;
        ALTER TABLE task_comments ADD CONSTRAINT task_comments_source_check CHECK (source IN ('pc','mobile','ai'));
        -- facts the AI collected about this task in conversation (definition of done, resources, blockers...)
        ALTER TABLE tasks ADD COLUMN context jsonb NOT NULL DEFAULT '{}'::jsonb;
        -- choices the AI offered in a reply (e.g. "15 min break, then finish by 19:00"); applied on tap
        ALTER TABLE task_comments ADD COLUMN options jsonb;

        CREATE TABLE ai_activity (
          id         bigserial PRIMARY KEY,
          kind       text NOT NULL CHECK (kind IN ('created','changed','learned','planned','advised')),
          summary    text NOT NULL,
          task_id    bigint REFERENCES tasks(id) ON DELETE SET NULL,
          seen       boolean NOT NULL DEFAULT false,
          created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX ai_activity_created_idx ON ai_activity (created_at DESC);
    """)


def downgrade() -> None:
    op.execute("""
        DROP TABLE ai_activity;
        ALTER TABLE task_comments DROP COLUMN options;
        ALTER TABLE tasks DROP COLUMN context;
        DELETE FROM task_comments WHERE source = 'ai';
        ALTER TABLE task_comments DROP CONSTRAINT task_comments_source_check;
        ALTER TABLE task_comments ADD CONSTRAINT task_comments_source_check CHECK (source IN ('pc','mobile'));
    """)
