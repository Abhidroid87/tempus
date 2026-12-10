-- Goal chats link to their goal page on the phone (task chats use focus_id).
alter table public.tempus_chat_sessions add column if not exists focus_slug text;

-- Delete a chat from the phone.
alter table public.tempus_mobile_outbox drop constraint if exists tempus_mobile_outbox_op_check;
alter table public.tempus_mobile_outbox add constraint tempus_mobile_outbox_op_check check (op in (
  'task.session', 'task.pause', 'task.complete', 'task.comment', 'task.create',
  'plan.submit', 'strategy.answer', 'strategy.confirm', 'checkin', 'journal.append',
  'block.start', 'freetime.accept', 'reward.event', 'task.option', 'chat.message', 'chat.proposal',
  'block.extend', 'task.apply', 'nudge.answer', 'goal.comment', 'goal.apply', 'task.update', 'goal.update',
  'assistant.message', 'assistant.apply', 'assistant.discard', 'assistant.undo', 'assistant.choose',
  'assistant.pending.remove', 'money.add', 'money.delete', 'playbook.set', 'playbook.today', 'task.research', 'assistant.delete'));
