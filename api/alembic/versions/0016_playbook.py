"""The playbook: techniques Tempus can try on you (from its built-in library or found by research and
approved by you), each with its own record of what worked, and a level for step-by-step ladders.

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-11
"""
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE playbook (
          key        text PRIMARY KEY,
          name       text NOT NULL,
          area       text NOT NULL DEFAULT 'focus',
          source     text NOT NULL DEFAULT 'library' CHECK (source IN ('library','research')),
          status     text NOT NULL DEFAULT 'active' CHECK (status IN ('active','proposed','declined','off')),
          card       jsonb NOT NULL DEFAULT '{}'::jsonb,   -- what, why, evidence, how it's applied, source url
          wins       integer NOT NULL DEFAULT 0,
          losses     integer NOT NULL DEFAULT 0,
          level      smallint NOT NULL DEFAULT 1,           -- ladders (e.g. "get outside" steps 1-5)
          streak     smallint NOT NULL DEFAULT 0,           -- consecutive wins (+) or losses (-) at this level
          last_tried date,
          created_at timestamptz NOT NULL DEFAULT now()
        );
        ALTER TABLE experiments DROP CONSTRAINT experiments_kind_check;
        ALTER TABLE experiments ADD CONSTRAINT experiments_kind_check CHECK (kind ~ '^[a-z0-9_]+$');
    """)


def downgrade() -> None:
    op.execute("""
        DELETE FROM experiments WHERE kind <> 'short_starter';
        ALTER TABLE experiments DROP CONSTRAINT experiments_kind_check;
        ALTER TABLE experiments ADD CONSTRAINT experiments_kind_check CHECK (kind IN ('short_starter'));
        DROP TABLE playbook;
    """)
