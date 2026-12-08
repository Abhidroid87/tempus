"""Phase A: side-bot change sets, two detectors with their nudges, daily experiments, and the
long-term memory that outlives deleted history.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-09
"""
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        -- what the side bot proposes in a reply; nothing changes until you press Apply
        ALTER TABLE task_comments ADD COLUMN change_set jsonb;

        CREATE TABLE detector_prefs (
          kind        text PRIMARY KEY CHECK (kind IN ('avoidance','drift')),
          enabled     boolean NOT NULL DEFAULT true,
          sensitivity real NOT NULL DEFAULT 1.0   -- >1 = needs stronger evidence ("that's wrong" raises it)
        );
        INSERT INTO detector_prefs (kind) VALUES ('avoidance'), ('drift');

        CREATE TABLE nudges (
          id         bigserial PRIMARY KEY,
          kind       text NOT NULL CHECK (kind IN ('avoidance','drift','experiment')),
          task_id    bigint REFERENCES tasks(id) ON DELETE CASCADE,
          block_id   bigint,
          message    text NOT NULL,
          evidence   text NOT NULL DEFAULT '',
          status     text NOT NULL DEFAULT 'shown' CHECK (status IN ('shown','accepted','not_now','wrong','muted')),
          created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX nudges_created_idx ON nudges (created_at DESC);

        CREATE TABLE experiments (
          id         bigserial PRIMARY KEY,
          day        date NOT NULL UNIQUE,               -- at most one a day
          task_id    bigint REFERENCES tasks(id) ON DELETE SET NULL,
          kind       text NOT NULL CHECK (kind IN ('short_starter')),
          label      text NOT NULL,
          original   jsonb NOT NULL DEFAULT '{}'::jsonb,  -- restored the next day
          outcome    text CHECK (outcome IN ('worked','did_not','unclear')),
          reverted   boolean NOT NULL DEFAULT false,
          created_at timestamptz NOT NULL DEFAULT now()
        );

        -- what Tempus keeps after old tasks are deleted (6 months): the approach, not the details
        CREATE TABLE memories (
          id         bigserial PRIMARY KEY,
          area       text NOT NULL DEFAULT 'other',
          kind       text NOT NULL DEFAULT 'approach' CHECK (kind IN ('approach','lesson')),
          text       text NOT NULL,
          source     text NOT NULL DEFAULT '',
          created_at timestamptz NOT NULL DEFAULT now()
        );
    """)


def downgrade() -> None:
    op.execute("""
        DROP TABLE memories; DROP TABLE experiments; DROP TABLE nudges; DROP TABLE detector_prefs;
        ALTER TABLE task_comments DROP COLUMN change_set;
    """)
