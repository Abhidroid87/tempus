-- Phone companion: new outbox ops, free-time prompts and the reward ledger, all owner-only (RLS).
-- One write path stays true: the phone INSERTS into tempus_mobile_outbox only; the PC (service key)
-- applies ops locally and pushes the mirror tables below.

alter table public.tempus_mobile_outbox drop constraint if exists tempus_mobile_outbox_op_check;
alter table public.tempus_mobile_outbox add constraint tempus_mobile_outbox_op_check check (op in (
  'task.session', 'task.pause', 'task.complete', 'task.comment', 'task.create',
  'plan.submit', 'strategy.answer', 'strategy.confirm', 'checkin', 'journal.append',
  'block.start', 'freetime.accept', 'reward.event'));

-- Unplanned gaps in your hours + what you could do with them (computed on the PC).
create table if not exists public.tempus_free_time (
  id          text primary key,        -- start_at of the gap
  start_at    timestamptz not null,
  end_at      timestamptz not null,
  minutes     int not null,
  suggestions jsonb not null default '[]',
  updated_at  timestamptz not null default now()
);

-- Earned and spent unlock minutes. Earn ids are derived from the block ("earn-block-<id>"), so an
-- offline phone completion and the PC's record of the same block are one row, never two.
create table if not exists public.tempus_reward_ledger (
  id         text primary key,
  kind       text not null check (kind in ('earn', 'spend')),
  minutes    int not null check (minutes > 0),
  reason     text not null default '',
  task_id    bigint,
  block_id   bigint,
  source     text not null check (source in ('pc', 'phone')),
  created_at timestamptz not null default now()
);
create index if not exists tempus_reward_ledger_created_idx on public.tempus_reward_ledger (created_at);

alter table public.tempus_free_time     enable row level security;
alter table public.tempus_reward_ledger enable row level security;

drop policy if exists owner_reads_free_time on public.tempus_free_time;
create policy owner_reads_free_time on public.tempus_free_time for select to authenticated using (public.tempus_is_owner());
drop policy if exists owner_reads_rewards on public.tempus_reward_ledger;
create policy owner_reads_rewards on public.tempus_reward_ledger for select to authenticated using (public.tempus_is_owner());

-- Re-assert the phone's only write: enqueue pending ops (status/result belong to the PC).
drop policy if exists owner_enqueues on public.tempus_mobile_outbox;
create policy owner_enqueues on public.tempus_mobile_outbox for insert to authenticated
  with check (public.tempus_is_owner() and status = 'pending' and result is null and processed_at is null);

grant select on public.tempus_free_time, public.tempus_reward_ledger to authenticated;
revoke all on public.tempus_free_time, public.tempus_reward_ledger from anon;

do $$ begin
  alter publication supabase_realtime add table public.tempus_free_time, public.tempus_reward_ledger;
exception when undefined_object or duplicate_object then null;
end $$;

-- Lessons inside a goal (e.g. one song for piano) ride that goal's slots; the phone shows them as subtasks.
alter table public.tempus_tasks add column if not exists practice boolean not null default false;
alter table public.tempus_blocks add column if not exists goal_slug text;
