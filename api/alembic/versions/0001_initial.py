"""Initial Tempus schema: planning, feedback, strategy negotiation, temporal memory, sync.

Revision ID: 0001
Revises:
Create Date: 2026-12-08

Status columns use CHECK constraints rather than Postgres ENUMs so new states
are a one-line migration. Embedding columns are vector(768) to match
nomic-embed-text; changing TEMPUS_EMBED_MODEL to a different size needs a migration.
"""
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

UPGRADE = """
CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA IF NOT EXISTS langgraph;  -- LangGraph Postgres checkpointer lives here

CREATE OR REPLACE FUNCTION touch_updated_at() RETURNS trigger AS $$
BEGIN NEW.updated_at = now(); RETURN NEW; END $$ LANGUAGE plpgsql;

-- ------------------------------------------------------------------ goals & anchors
CREATE TABLE goals (
  id          bigserial PRIMARY KEY,
  slug        text NOT NULL UNIQUE,
  title       text NOT NULL,
  why         text NOT NULL DEFAULT '',
  target_rate real NOT NULL DEFAULT 0.8 CHECK (target_rate > 0 AND target_rate <= 1),
  status      text NOT NULL DEFAULT 'active' CHECK (status IN ('active','paused','achieved','dropped')),
  target_date date,
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE anchors (
  id           bigserial PRIMARY KEY,
  kind         text NOT NULL CHECK (kind IN ('routine','goal')),
  title        text NOT NULL,
  goal_id      bigint REFERENCES goals(id) ON DELETE SET NULL,
  start_time   time NOT NULL,
  duration_min int NOT NULL CHECK (duration_min > 0),
  flex_min     int NOT NULL DEFAULT 0 CHECK (flex_min >= 0),
  days         smallint[] NOT NULL DEFAULT '{0,1,2,3,4,5,6}',
  why          text NOT NULL DEFAULT '',
  active       boolean NOT NULL DEFAULT true,
  created_at   timestamptz NOT NULL DEFAULT now(),
  updated_at   timestamptz NOT NULL DEFAULT now(),
  CHECK (kind = 'goal' OR flex_min = 0),
  UNIQUE (kind, title)
);

-- ------------------------------------------------------------------ strategy negotiation
CREATE TABLE strategies (
  id            bigserial PRIMARY KEY,
  title         text NOT NULL,
  status        text NOT NULL DEFAULT 'pending_strategy'
                CHECK (status IN ('pending_strategy','negotiating','awaiting_confirmation','locked','rejected')),
  raw_input     text NOT NULL,
  source        text NOT NULL DEFAULT 'api' CHECK (source IN ('api','vault_inbox','cli')),
  source_ref    text,
  mode          text CHECK (mode IN ('lenient','deep_focus')),
  questions     jsonb,
  answers       jsonb,
  options       jsonb,
  chosen_option text,
  thread_id     text NOT NULL UNIQUE,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now(),
  locked_at     timestamptz
);

-- ------------------------------------------------------------------ tasks
CREATE TABLE tasks (
  id               bigserial PRIMARY KEY,
  title            text NOT NULL,
  notes            text NOT NULL DEFAULT '',
  tier             smallint NOT NULL CHECK (tier BETWEEN 1 AND 3),
  importance       smallint NOT NULL DEFAULT 3 CHECK (importance BETWEEN 1 AND 5),
  status           text NOT NULL DEFAULT 'pending'
                   CHECK (status IN ('pending','scheduled','in_progress','paused','done','dropped')),
  estimate_min     int NOT NULL CHECK (estimate_min > 0),
  remaining_min    int NOT NULL CHECK (remaining_min >= 0),
  min_block_min    int NOT NULL DEFAULT 25 CHECK (min_block_min >= 5),
  max_block_min    int NOT NULL DEFAULT 90,
  cognitive_demand text NOT NULL DEFAULT 'free_time' CHECK (cognitive_demand IN ('fresh_mind','free_time')),
  deadline         timestamptz,
  not_before       timestamptz,
  goal_id          bigint REFERENCES goals(id) ON DELETE SET NULL,
  strategy_id      bigint REFERENCES strategies(id) ON DELETE SET NULL,
  why              text NOT NULL DEFAULT '',
  source           text NOT NULL DEFAULT 'user' CHECK (source IN ('user','ai','imported_plan')),
  embedding        vector(768),
  created_at       timestamptz NOT NULL DEFAULT now(),
  updated_at       timestamptz NOT NULL DEFAULT now(),
  completed_at     timestamptz,
  CHECK (max_block_min >= min_block_min),
  CHECK (tier <> 1 OR deadline IS NOT NULL)  -- Tier 1 means "hard deadline"
);
CREATE INDEX tasks_open_idx ON tasks (tier, deadline) WHERE status NOT IN ('done','dropped');

CREATE TABLE task_dependencies (
  task_id       bigint NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  depends_on_id bigint NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  PRIMARY KEY (task_id, depends_on_id),
  CHECK (task_id <> depends_on_id)
);

-- ------------------------------------------------------------------ plans & blocks
CREATE TABLE plan_versions (
  id            bigserial PRIMARY KEY,
  created_at    timestamptz NOT NULL DEFAULT now(),
  trigger       text NOT NULL CHECK (trigger IN ('insert','pause','complete','solve','strategy_lock','nightly','seed','manual')),
  reason        text NOT NULL DEFAULT '',
  solver_status text NOT NULL,
  objective     double precision,
  preemption    jsonb,
  diff          jsonb
);

CREATE TABLE schedule_blocks (
  id              bigserial PRIMARY KEY,
  plan_version_id bigint NOT NULL REFERENCES plan_versions(id) ON DELETE CASCADE,
  task_id         bigint REFERENCES tasks(id) ON DELETE CASCADE,
  anchor_id       bigint REFERENCES anchors(id) ON DELETE CASCADE,
  chunk_index     smallint NOT NULL DEFAULT 0,
  start_at        timestamptz NOT NULL,
  end_at          timestamptz NOT NULL,
  status          text NOT NULL DEFAULT 'planned'
                  CHECK (status IN ('planned','active','done','paused','preempted','superseded','missed')),
  why             text NOT NULL DEFAULT '',
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now(),
  CHECK (end_at > start_at),
  CHECK (num_nonnulls(task_id, anchor_id) = 1),
  -- The zero-overlap guarantee, enforced by the database itself.
  CONSTRAINT schedule_blocks_no_overlap
    EXCLUDE USING gist (tstzrange(start_at, end_at) WITH &&) WHERE (status IN ('planned','active'))
);
CREATE INDEX schedule_blocks_time_idx ON schedule_blocks (start_at) WHERE status IN ('planned','active');
CREATE INDEX schedule_blocks_task_idx ON schedule_blocks (task_id);
CREATE UNIQUE INDEX schedule_blocks_one_active ON schedule_blocks ((true)) WHERE status = 'active';

-- ------------------------------------------------------------------ cognitive feedback
CREATE TABLE pause_logs (
  id           bigserial PRIMARY KEY,
  block_id     bigint REFERENCES schedule_blocks(id) ON DELETE SET NULL,
  task_id      bigint NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  paused_at    timestamptz NOT NULL DEFAULT now(),
  resume_mode  text NOT NULL CHECK (resume_mode IN ('immediate','later')),
  reason       text NOT NULL CHECK (reason IN ('sleepy','urgent_work','blocked','lost_focus')),
  note         text NOT NULL DEFAULT '',
  minutes_done int NOT NULL DEFAULT 0 CHECK (minutes_done >= 0)
);

CREATE TABLE session_logs (
  id               bigserial PRIMARY KEY,
  block_id         bigint REFERENCES schedule_blocks(id) ON DELETE SET NULL,
  task_id          bigint NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  started_at       timestamptz NOT NULL,
  ended_at         timestamptz NOT NULL,
  actual_min       int NOT NULL CHECK (actual_min >= 0),
  planned_min      int NOT NULL CHECK (planned_min >= 0),
  cognitive_demand text NOT NULL,
  difficulty       text NOT NULL CHECK (difficulty IN ('easy','balanced','hard','unexpected')),
  comment          text NOT NULL DEFAULT '',
  created_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX session_logs_task_idx ON session_logs (task_id);

CREATE TABLE goal_journals (
  id           bigserial PRIMARY KEY,
  goal_id      bigint NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
  entry_date   date NOT NULL,
  did_today    text NOT NULL DEFAULT '',
  next_ideas   text NOT NULL DEFAULT '',
  source_path  text,
  content_hash text,
  embedding    vector(768),
  updated_at   timestamptz NOT NULL DEFAULT now(),
  UNIQUE (goal_id, entry_date)
);

-- Written by the on-demand PyMC batch job (tempus batch).
CREATE TABLE duration_calibration (
  cognitive_demand text PRIMARY KEY,
  ratio_mean       real NOT NULL,
  ratio_p10        real NOT NULL,
  ratio_p90        real NOT NULL,
  n                int NOT NULL,
  fitted_at        timestamptz NOT NULL DEFAULT now()
);

-- ------------------------------------------------------------------ temporal memory (Graphiti-style, in Postgres)
CREATE TABLE entities (
  id         bigserial PRIMARY KEY,
  kind       text NOT NULL,   -- Task, Skill, Expense, Market_Pain, Risk, Emotion, Goal, Person, ...
  name       text NOT NULL,
  embedding  vector(768),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (kind, name)
);

-- Bi-temporal facts. A fact with object_id is an edge between two entities.
-- valid_*  = when it was true in the world; recorded_at/invalidated_at = when Tempus believed it.
CREATE TABLE facts (
  id             bigserial PRIMARY KEY,
  subject_id     bigint NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
  predicate      text NOT NULL,
  object_id      bigint REFERENCES entities(id) ON DELETE CASCADE,
  value          jsonb,
  statement      text NOT NULL,
  embedding      vector(768),
  valid_from     timestamptz NOT NULL DEFAULT now(),
  valid_to       timestamptz,
  recorded_at    timestamptz NOT NULL DEFAULT now(),
  invalidated_at timestamptz,
  superseded_by  bigint REFERENCES facts(id) ON DELETE SET NULL,
  source_kind    text NOT NULL,  -- journal | session | pause | strategy | research | user
  source_id      text,
  CHECK (valid_to IS NULL OR valid_to >= valid_from)
);
CREATE INDEX facts_current_idx ON facts (subject_id, predicate) WHERE invalidated_at IS NULL AND valid_to IS NULL;
CREATE INDEX facts_object_idx ON facts (object_id) WHERE object_id IS NOT NULL;

CREATE INDEX tasks_embedding_idx    ON tasks         USING hnsw (embedding vector_cosine_ops);
CREATE INDEX journals_embedding_idx ON goal_journals USING hnsw (embedding vector_cosine_ops);
CREATE INDEX entities_embedding_idx ON entities      USING hnsw (embedding vector_cosine_ops);
CREATE INDEX facts_embedding_idx    ON facts         USING hnsw (embedding vector_cosine_ops);

-- ------------------------------------------------------------------ ops
CREATE TABLE llm_calls (
  id                bigserial PRIMARY KEY,
  at                timestamptz NOT NULL DEFAULT now(),
  model             text NOT NULL,
  purpose           text NOT NULL,
  prompt_hash       text NOT NULL,
  prompt_tokens     int,
  completion_tokens int,
  duration_ms       int,
  ok                boolean NOT NULL,
  remote            boolean NOT NULL DEFAULT false,
  error             text
);

-- Single-ownership bookkeeping for the Obsidian vault.
CREATE TABLE vault_notes (
  path         text PRIMARY KEY,           -- relative to the vault root
  kind         text NOT NULL,              -- plan | goal | strategy | journal | inbox
  direction    text NOT NULL CHECK (direction IN ('projected','ingested')),
  tempus_ref   text,
  content_hash text NOT NULL,
  synced_at    timestamptz NOT NULL DEFAULT now()
);
"""

TOUCHED = ["goals", "anchors", "strategies", "tasks", "schedule_blocks"]


def upgrade() -> None:
    op.execute(UPGRADE)
    for t in TOUCHED:
        op.execute(f"CREATE TRIGGER {t}_touch BEFORE UPDATE ON {t} FOR EACH ROW EXECUTE FUNCTION touch_updated_at()")


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE IF EXISTS vault_notes, llm_calls, facts, entities, duration_calibration, goal_journals,
          session_logs, pause_logs, schedule_blocks, plan_versions, task_dependencies, tasks, strategies,
          anchors, goals CASCADE;
        DROP FUNCTION IF EXISTS touch_updated_at();
        DROP SCHEMA IF EXISTS langgraph CASCADE;
        """
    )
