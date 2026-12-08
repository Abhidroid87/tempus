-- Phase A: side-bot change sets (propose, then Apply) and detector nudges from the phone. Idempotent.
alter table public.tempus_comments add column if not exists change_set jsonb;

alter table public.tempus_mobile_outbox drop constraint if exists tempus_mobile_outbox_op_check;
alter table public.tempus_mobile_outbox add constraint tempus_mobile_outbox_op_check check (op in (
  'task.session', 'task.pause', 'task.complete', 'task.comment', 'task.create',
  'plan.submit', 'strategy.answer', 'strategy.confirm', 'checkin', 'journal.append',
  'block.start', 'freetime.accept', 'reward.event', 'task.option', 'chat.message', 'chat.proposal',
  'block.extend', 'task.apply', 'nudge.answer'));
