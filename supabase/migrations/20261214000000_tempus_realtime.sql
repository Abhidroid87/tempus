-- Live phone -> PC: the PC listens for new outbox rows over Supabase Realtime instead of waiting
-- for the 10-minute sync. Only INSERT events on the outbox are used; RLS is unchanged.
do $$
begin
  if not exists (select 1 from pg_publication_tables
                 where pubname = 'supabase_realtime' and schemaname = 'public' and tablename = 'tempus_mobile_outbox') then
    alter publication supabase_realtime add table public.tempus_mobile_outbox;
  end if;
end $$;
