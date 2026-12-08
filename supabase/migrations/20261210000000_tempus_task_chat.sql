-- Task-wise conversation with the AI, what it learned per task, and what it did (notifications).
-- Idempotent on purpose: it also re-asserts the 20261209 columns in case that file was pushed
-- before they were added.

alter table public.tempus_tasks  add column if not exists practice boolean not null default false;
alter table public.tempus_blocks add column if not exists goal_slug text;
alter table public.tempus_tasks  add column if not exists context jsonb not null default '{}';

alter table public.tempus_comments drop constraint if exists tempus_comments_source_check;
alter table public.tempus_comments add constraint tempus_comments_source_check check (source in ('pc', 'mobile', 'ai'));

create table if not exists public.tempus_ai_activity (
  id         text primary key,
  kind       text not null,
  summary    text not null,
  task_id    bigint,
  created_at timestamptz not null default now()
);
create index if not exists tempus_ai_activity_created_idx on public.tempus_ai_activity (created_at);

alter table public.tempus_ai_activity enable row level security;
drop policy if exists owner_reads_ai_activity on public.tempus_ai_activity;
create policy owner_reads_ai_activity on public.tempus_ai_activity for select to authenticated using (public.tempus_is_owner());
grant select on public.tempus_ai_activity to authenticated;
revoke all on public.tempus_ai_activity from anon;

do $$ begin
  alter publication supabase_realtime add table public.tempus_ai_activity;
exception when undefined_object or duplicate_object then null;
end $$;

-- Options the AI offers in a task's chat ("15 min break, then finish by 19:00"), tapped on the phone.
alter table public.tempus_comments add column if not exists options jsonb;

-- Planning chat from the phone: you write, the PC's model answers when it's on.
alter table public.tempus_mobile_outbox drop constraint if exists tempus_mobile_outbox_op_check;
alter table public.tempus_mobile_outbox add constraint tempus_mobile_outbox_op_check check (op in (
  'task.session', 'task.pause', 'task.complete', 'task.comment', 'task.create',
  'plan.submit', 'strategy.answer', 'strategy.confirm', 'checkin', 'journal.append',
  'block.start', 'freetime.accept', 'reward.event', 'task.option', 'chat.message', 'chat.proposal'));

create table if not exists public.tempus_chat (
  id         text primary key,
  role       text not null check (role in ('user', 'assistant')),
  content    text not null,
  card       jsonb,
  created_at timestamptz not null default now()
);
create index if not exists tempus_chat_created_idx on public.tempus_chat (created_at);
alter table public.tempus_chat enable row level security;
drop policy if exists owner_reads_chat on public.tempus_chat;
create policy owner_reads_chat on public.tempus_chat for select to authenticated using (public.tempus_is_owner());
grant select on public.tempus_chat to authenticated;
revoke all on public.tempus_chat from anon;
do $$ begin
  alter publication supabase_realtime add table public.tempus_chat;
exception when undefined_object or duplicate_object then null;
end $$;
