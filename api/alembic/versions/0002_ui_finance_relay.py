"""Time windows, subtasks, comments, finance, chat, check-ins, Supabase relay bookkeeping.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-08
"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

UPGRADE = """
-- Hard availability per task: list of {days 0-6, start HH-MM, end HH-MM}; NULL = any time.
ALTER TABLE tasks ADD COLUMN time_windows jsonb;
-- Interactive subtasks: list of {id, title, done}
ALTER TABLE tasks ADD COLUMN checklist jsonb NOT NULL DEFAULT '[]';

-- Finance goals ("2L emergency fund by June") live next to habit goals.
ALTER TABLE goals ADD COLUMN kind text NOT NULL DEFAULT 'habit' CHECK (kind IN ('habit','finance'));
ALTER TABLE goals ADD COLUMN target_amount numeric(14,2) CHECK (target_amount IS NULL OR target_amount > 0);
ALTER TABLE goals ADD COLUMN saved_amount numeric(14,2) NOT NULL DEFAULT 0;
ALTER TABLE goals ADD CONSTRAINT goals_finance_target CHECK (kind <> 'finance' OR (target_amount IS NOT NULL AND target_date IS NOT NULL));

ALTER TABLE strategies DROP CONSTRAINT strategies_source_check;
ALTER TABLE strategies ADD CONSTRAINT strategies_source_check CHECK (source IN ('api','vault_inbox','cli','chat','mobile'));
ALTER TABLE plan_versions DROP CONSTRAINT plan_versions_trigger_check;
ALTER TABLE plan_versions ADD CONSTRAINT plan_versions_trigger_check
  CHECK (trigger IN ('insert','pause','complete','solve','strategy_lock','nightly','seed','manual','relay'));

CREATE TABLE task_comments (
  id         bigserial PRIMARY KEY,
  task_id    bigint NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  body       text NOT NULL,
  source     text NOT NULL DEFAULT 'pc' CHECK (source IN ('pc','mobile')),
  intent     text,   -- what the model read into it: note | defer | drop | raise_priority
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX task_comments_task_idx ON task_comments (task_id, created_at);

CREATE TABLE transactions (
  id          bigserial PRIMARY KEY,
  occurred_on date NOT NULL,
  amount      numeric(12,2) NOT NULL CHECK (amount > 0),
  direction   text NOT NULL CHECK (direction IN ('expense','income')),
  category    text NOT NULL DEFAULT 'other',
  necessity   text NOT NULL DEFAULT 'useful' CHECK (necessity IN ('essential','useful','waste')),
  note        text NOT NULL DEFAULT '',
  goal_id     bigint REFERENCES goals(id) ON DELETE SET NULL,  -- e.g. money put towards a finance goal
  source      text NOT NULL DEFAULT 'manual' CHECK (source IN ('manual','chat','mobile')),
  created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX transactions_day_idx ON transactions (occurred_on);

CREATE TABLE chat_messages (
  id         bigserial PRIMARY KEY,
  role       text NOT NULL CHECK (role IN ('user','assistant')),
  content    text NOT NULL,
  card       jsonb,   -- structured payload the UI renders (questions, options, verification, ...)
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE checkins (
  id         bigserial PRIMARY KEY,
  day        date NOT NULL,
  kind       text NOT NULL CHECK (kind IN ('shutdown','checkin')),
  rating     smallint CHECK (rating BETWEEN 1 AND 5),
  energy     smallint CHECK (energy BETWEEN 1 AND 5),
  note       text NOT NULL DEFAULT '',
  source     text NOT NULL DEFAULT 'pc' CHECK (source IN ('pc','mobile')),
  created_at timestamptz NOT NULL DEFAULT now()
);

-- Every Supabase outbox item is applied exactly once, even if the remote ack fails.
CREATE TABLE relay_ops (
  outbox_id    text PRIMARY KEY,
  op           text NOT NULL,
  status       text NOT NULL CHECK (status IN ('applied','rejected')),
  result       jsonb,
  processed_at timestamptz NOT NULL DEFAULT now()
);
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE IF EXISTS relay_ops, checkins, chat_messages, transactions, task_comments;
        ALTER TABLE plan_versions DROP CONSTRAINT plan_versions_trigger_check;
        ALTER TABLE plan_versions ADD CONSTRAINT plan_versions_trigger_check
          CHECK (trigger IN ('insert','pause','complete','solve','strategy_lock','nightly','seed','manual'));
        ALTER TABLE strategies DROP CONSTRAINT strategies_source_check;
        ALTER TABLE strategies ADD CONSTRAINT strategies_source_check CHECK (source IN ('api','vault_inbox','cli'));
        ALTER TABLE goals DROP CONSTRAINT goals_finance_target;
        ALTER TABLE goals DROP COLUMN saved_amount, DROP COLUMN target_amount, DROP COLUMN kind;
        ALTER TABLE tasks DROP COLUMN checklist, DROP COLUMN time_windows;
        """
    )
