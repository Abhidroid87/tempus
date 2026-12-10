-- Money on the phone (owner's decision 2026-12-11: finance may pass through this private relay).
-- The last 60 days of transactions are mirrored; the month summary and insights travel in tempus_sync_state.
-- Like every mirror table, only the owner's login can read it (RLS), and only the PC writes it.
create table if not exists public.tempus_money (
  id          text primary key,
  occurred_on date not null,
  amount      numeric(12,2) not null,
  direction   text not null,
  category    text not null,
  necessity   text not null,
  note        text not null default '',
  goal_slug   text,
  updated_at  timestamptz not null default now()
);
alter table public.tempus_money enable row level security;
drop policy if exists owner_reads_money on public.tempus_money;
create policy owner_reads_money on public.tempus_money for select to authenticated using (public.tempus_is_owner());
grant select on public.tempus_money to authenticated;
revoke all on public.tempus_money from anon;
do $$ begin
  alter publication supabase_realtime add table public.tempus_money;
exception when undefined_object or duplicate_object then null;
end $$;

alter table public.tempus_mobile_outbox drop constraint if exists tempus_mobile_outbox_op_check;
alter table public.tempus_mobile_outbox add constraint tempus_mobile_outbox_op_check check (op in (
  'task.session', 'task.pause', 'task.complete', 'task.comment', 'task.create',
  'plan.submit', 'strategy.answer', 'strategy.confirm', 'checkin', 'journal.append',
  'block.start', 'freetime.accept', 'reward.event', 'task.option', 'chat.message', 'chat.proposal',
  'block.extend', 'task.apply', 'nudge.answer', 'goal.comment', 'goal.apply', 'task.update', 'goal.update',
  'assistant.message', 'assistant.apply', 'assistant.discard', 'assistant.undo', 'assistant.choose',
  'assistant.pending.remove', 'money.add', 'money.delete'));
