-- Tempus async relay: a thin mirror of the PC brain so the phone works while the PC is off.
-- Local Postgres stays the source of truth. The PC (service key, bypasses RLS) pushes mirror
-- rows and drains tempus_mobile_outbox. The phone (signed-in owner) only READS the mirror
-- and WRITES to the outbox: one write path, nothing on the phone can rewrite the plan directly.
-- Deliberately NOT mirrored: journals, embeddings, finance, raw plan texts, LLM logs.

create table if not exists public.tempus_owner (
  user_id uuid primary key references auth.users (id) on delete cascade
);

create or replace function public.tempus_is_owner() returns boolean
language sql stable security definer set search_path = public as $$
  select exists (select 1 from public.tempus_owner where user_id = auth.uid())
$$;

create table if not exists public.tempus_tasks (
  id                bigint primary key,
  title             text not null,
  tier              smallint not null,
  status            text not null,
  importance        smallint not null,
  estimate_min      int not null,
  remaining_min     int not null,
  cognitive_demand  text not null,
  deadline          timestamptz,
  goal_slug         text,
  why               text not null default '',
  notes             text not null default '',
  checklist         jsonb not null default '[]',
  time_windows_text text not null default 'any',
  updated_at        timestamptz not null default now()
);

create table if not exists public.tempus_blocks (
  id         bigint primary key,
  task_id    bigint,
  title      text not null,
  kind       text not null check (kind in ('task','goal','routine')),
  start_at   timestamptz not null,
  end_at     timestamptz not null,
  status     text not null,
  tier       smallint,
  why        text not null default '',
  updated_at timestamptz not null default now()
);
create index if not exists tempus_blocks_start_idx on public.tempus_blocks (start_at);

create table if not exists public.tempus_goals (
  slug         text primary key,
  title        text not null,
  why          text not null default '',
  kind         text not null default 'habit',
  p_hit_target real,
  ci_lo        real,
  ci_hi        real,
  n            int not null default 0,
  updated_at   timestamptz not null default now()
);

create table if not exists public.tempus_pending_strategies (
  id         bigint primary key,
  title      text not null,
  status     text not null,
  questions  jsonb,
  options    jsonb,
  updated_at timestamptz not null default now()
);

create table if not exists public.tempus_comments (
  id         text primary key,          -- 'pc-<id>' or the outbox uuid that created it
  task_id    bigint not null,
  body       text not null,
  source     text not null check (source in ('pc','mobile')),
  intent     text,
  created_at timestamptz not null default now()
);
create index if not exists tempus_comments_task_idx on public.tempus_comments (task_id, created_at);

create table if not exists public.tempus_mobile_outbox (
  id           uuid primary key default gen_random_uuid(),
  device       text not null default 'phone',
  op           text not null check (op in (
                 'task.session', 'task.pause', 'task.complete', 'task.comment', 'task.create',
                 'plan.submit', 'strategy.answer', 'strategy.confirm', 'checkin', 'journal.append')),
  payload      jsonb not null default '{}',
  created_at   timestamptz not null default now(),
  status       text not null default 'pending' check (status in ('pending','applied','rejected')),
  result       jsonb,
  processed_at timestamptz
);
create index if not exists tempus_outbox_pending_idx on public.tempus_mobile_outbox (created_at) where status = 'pending';

create table if not exists public.tempus_sync_state (
  key        text primary key,          -- 'pc'
  value      jsonb not null,            -- {"state": "online"|"offline", "last_push": ..., "plan_version": ...}
  updated_at timestamptz not null default now()
);

-- ---------------------------------------------------------------- row level security
alter table public.tempus_owner              enable row level security;
alter table public.tempus_tasks              enable row level security;
alter table public.tempus_blocks             enable row level security;
alter table public.tempus_goals              enable row level security;
alter table public.tempus_pending_strategies enable row level security;
alter table public.tempus_comments           enable row level security;
alter table public.tempus_mobile_outbox      enable row level security;
alter table public.tempus_sync_state         enable row level security;

create policy owner_reads_self on public.tempus_owner for select to authenticated using (user_id = auth.uid());
create policy owner_reads_tasks on public.tempus_tasks for select to authenticated using (public.tempus_is_owner());
create policy owner_reads_blocks on public.tempus_blocks for select to authenticated using (public.tempus_is_owner());
create policy owner_reads_goals on public.tempus_goals for select to authenticated using (public.tempus_is_owner());
create policy owner_reads_strategies on public.tempus_pending_strategies for select to authenticated using (public.tempus_is_owner());
create policy owner_reads_comments on public.tempus_comments for select to authenticated using (public.tempus_is_owner());
create policy owner_reads_sync on public.tempus_sync_state for select to authenticated using (public.tempus_is_owner());
create policy owner_reads_outbox on public.tempus_mobile_outbox for select to authenticated using (public.tempus_is_owner());
-- The phone may only enqueue new pending ops; status/result are written by the PC alone.
create policy owner_enqueues on public.tempus_mobile_outbox for insert to authenticated
  with check (public.tempus_is_owner() and status = 'pending' and result is null and processed_at is null);

-- The anon role gets nothing on Tempus tables (scoped, so other apps in the project are untouched).
revoke all on public.tempus_owner, public.tempus_tasks, public.tempus_blocks, public.tempus_goals,
  public.tempus_pending_strategies, public.tempus_comments, public.tempus_mobile_outbox,
  public.tempus_sync_state from anon;

-- Live updates on the phone without polling.
do $$ begin
  alter publication supabase_realtime add table public.tempus_blocks, public.tempus_tasks, public.tempus_sync_state,
    public.tempus_pending_strategies, public.tempus_mobile_outbox;
exception when undefined_object or duplicate_object then null;
end $$;
