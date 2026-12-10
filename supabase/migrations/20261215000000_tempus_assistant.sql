-- The assistant on the phone: chat sessions mirrored from the PC, messages tagged with their session,
-- and the assistant's ops in the outbox. Everything stays PC-decided; the phone only asks.
alter table public.tempus_chat add column if not exists session_id bigint;
alter table public.tempus_chat add column if not exists client_key text;
create index if not exists tempus_chat_session_idx on public.tempus_chat (session_id, created_at);

create table if not exists public.tempus_chat_sessions (
  id          bigint primary key,
  client_key  text,
  title       text not null,
  focus_kind  text not null,
  focus_id    bigint,
  focus_label text not null,
  pending     integer not null default 0,
  status      text not null default 'open',
  updated_at  timestamptz not null default now()
);
alter table public.tempus_chat_sessions enable row level security;
drop policy if exists owner_reads_chat_sessions on public.tempus_chat_sessions;
create policy owner_reads_chat_sessions on public.tempus_chat_sessions for select to authenticated using (public.tempus_is_owner());
grant select on public.tempus_chat_sessions to authenticated;
revoke all on public.tempus_chat_sessions from anon;
do $$ begin
  alter publication supabase_realtime add table public.tempus_chat_sessions;
exception when undefined_object or duplicate_object then null;
end $$;
do $$ begin
  alter publication supabase_realtime add table public.tempus_comments;
exception when undefined_object or duplicate_object then null;
end $$;

alter table public.tempus_mobile_outbox drop constraint if exists tempus_mobile_outbox_op_check;
alter table public.tempus_mobile_outbox add constraint tempus_mobile_outbox_op_check check (op in (
  'task.session', 'task.pause', 'task.complete', 'task.comment', 'task.create',
  'plan.submit', 'strategy.answer', 'strategy.confirm', 'checkin', 'journal.append',
  'block.start', 'freetime.accept', 'reward.event', 'task.option', 'chat.message', 'chat.proposal',
  'block.extend', 'task.apply', 'nudge.answer', 'goal.comment', 'goal.apply', 'task.update', 'goal.update',
  'assistant.message', 'assistant.apply', 'assistant.discard', 'assistant.undo', 'assistant.choose',
  'assistant.pending.remove'));
