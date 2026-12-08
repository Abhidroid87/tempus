-- Life areas (colour + covers on the phone) and "+10 min" from the notification. Idempotent.
alter table public.tempus_tasks  add column if not exists area text not null default 'other';
alter table public.tempus_blocks add column if not exists area text not null default 'other';
alter table public.tempus_goals  add column if not exists area text not null default 'other';

alter table public.tempus_mobile_outbox drop constraint if exists tempus_mobile_outbox_op_check;
alter table public.tempus_mobile_outbox add constraint tempus_mobile_outbox_op_check check (op in (
  'task.session', 'task.pause', 'task.complete', 'task.comment', 'task.create',
  'plan.submit', 'strategy.answer', 'strategy.confirm', 'checkin', 'journal.append',
  'block.start', 'freetime.accept', 'reward.event', 'task.option', 'chat.message', 'chat.proposal',
  'block.extend'));
