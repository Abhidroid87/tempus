"""Reward ledger for the phone's focus-for-leisure loop (spends; earns are derived from sessions).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-09
"""
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE reward_events (
          id         text PRIMARY KEY,            -- client id ('spend-<uuid>') so retries never double-count
          kind       text NOT NULL CHECK (kind IN ('earn', 'spend')),
          minutes    int NOT NULL CHECK (minutes > 0),
          reason     text NOT NULL DEFAULT '',
          task_id    bigint REFERENCES tasks(id) ON DELETE SET NULL,
          block_id   bigint REFERENCES schedule_blocks(id) ON DELETE SET NULL,
          source     text NOT NULL CHECK (source IN ('pc', 'phone')),
          created_at timestamptz NOT NULL DEFAULT now()
        );
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS reward_events")
