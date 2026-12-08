"""`tempus reset`: start over. Empties every Tempus table (tasks, goals, anchors, profile, chat, journals
index, rewards, AI memory, LangGraph checkpoints) and, with --remote, the Supabase mirror and the
phone outbox. The launcher backs up the DB, the vault and anchors.yaml BEFORE calling this.

usage: python -m tempus.reset [--remote]
"""
from __future__ import annotations

import sys

from sqlalchemy import text

from tempus.db import engine


def wipe_local() -> list[str]:
    with engine.begin() as c:
        tables = c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
                                "AND tablename <> 'alembic_version'")).scalars().all()
        if tables:
            c.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))
        graph = c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'langgraph'")).scalars().all()
        if graph:
            c.execute(text(f"TRUNCATE {', '.join('langgraph.' + t for t in graph)}"))
    return list(tables)


def wipe_remote() -> list[str]:
    from tempus import relay

    if not relay.enabled():
        return []
    rest = relay.Rest()
    done = []
    for table, key in [*relay.KEYS.items(), ("tempus_sync_state", "key"), ("tempus_mobile_outbox", "id")]:
        try:
            rest.delete_except(table, key, [])
            done.append(table)
        except relay.RelayError as e:  # a table that doesn't exist yet (older schema) is fine
            print(f"  skipped {table}: {e}", file=sys.stderr)
    return done


if __name__ == "__main__":
    local = wipe_local()
    print(f"emptied {len(local)} tables")
    if "--remote" in sys.argv[1:]:
        print(f"emptied Supabase: {', '.join(wipe_remote()) or 'relay not configured'}")
