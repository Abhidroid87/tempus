-- Goals as pages on the phone (slot, status, own conversation), fixed-time tasks and reminders. Idempotent.
alter table public.tempus_tasks add column if not exists fixed boolean not null default false;
alter table public.tempus_tasks add column if not exists remind_min integer;
alter table public.tempus_tasks add column if not exists alarm boolean not null default false;
alter table public.tempus_tasks add column if not exists not_before timestamptz;
alter table public.tempus_goals add column if not exists status text not null default 'active';
alter table public.tempus_goals add column if not exists slot jsonb;

create table if not exists public.tempus_goal_comments (
  id         text primary key,
  goal_slug  text not null,
  body       text not null,
  source     text not null check (source in ('pc', 'mobile', 'ai')),
  change_set jsonb,
  created_at timestamptz not null default now()
);
alter table public.tempus_goal_comments enable row level security;
drop policy if exists owner_reads_goal_comments on public.tempus_goal_comments;
create policy owner_reads_goal_comments on public.tempus_goal_comments for select to authenticated using (public.tempus_is_owner());
grant select on public.tempus_goal_comments to authenticated;
revoke all on public.tempus_goal_comments from anon;

alter table public.tempus_mobile_outbox drop constraint if exists tempus_mobile_outbox_op_check;
alter table public.tempus_mobile_outbox add constraint tempus_mobile_outbox_op_check check (op in (
  'task.session', 'task.pause', 'task.complete', 'task.comment', 'task.create',
  'plan.submit', 'strategy.answer', 'strategy.confirm', 'checkin', 'journal.append',
  'block.start', 'freetime.accept', 'reward.event', 'task.option', 'chat.message', 'chat.proposal',
  'block.extend', 'task.apply', 'nudge.answer', 'goal.comment', 'goal.apply', 'task.update', 'goal.update'));
