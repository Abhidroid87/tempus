"""Chat sessions (each conversation is about something: a task, a goal, today's plan or a new task),
the "About me" document the assistant keeps about you, and flexible goals (N sessions a week placed
around your schedule instead of a fixed slot).

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-10
"""
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE chat_sessions (
          id          bigserial PRIMARY KEY,
          title       text NOT NULL DEFAULT 'New chat',
          focus_kind  text NOT NULL DEFAULT 'general'
                      CHECK (focus_kind IN ('general','task','goal','plan','day','new_task')),
          focus_id    bigint,
          draft       jsonb,            -- pending changes the conversation is shaping, applied on Apply
          summary     text NOT NULL DEFAULT '',
          status      text NOT NULL DEFAULT 'open' CHECK (status IN ('open','archived')),
          created_at  timestamptz NOT NULL DEFAULT now(),
          updated_at  timestamptz NOT NULL DEFAULT now()
        );
        ALTER TABLE chat_messages ADD COLUMN session_id bigint REFERENCES chat_sessions(id) ON DELETE CASCADE;
        CREATE INDEX chat_messages_session ON chat_messages (session_id, id);
        -- what was said before sessions existed stays readable as one earlier conversation
        INSERT INTO chat_sessions (id, title, summary, created_at, updated_at, status)
          SELECT 1, 'Earlier chats', 'Conversations from before chat sessions', min(created_at), max(created_at), 'archived'
          FROM chat_messages HAVING count(*) > 0;
        UPDATE chat_messages SET session_id = 1 WHERE session_id IS NULL AND EXISTS (SELECT 1 FROM chat_sessions WHERE id = 1);
        SELECT setval(pg_get_serial_sequence('chat_sessions', 'id'), greatest(1, (SELECT coalesce(max(id), 0) FROM chat_sessions)),
                      (SELECT count(*) > 0 FROM chat_sessions));

        ALTER TABLE profile ADD COLUMN doc text NOT NULL DEFAULT '';
        ALTER TABLE profile ADD COLUMN interview_done boolean NOT NULL DEFAULT false;
        UPDATE profile SET interview_done = true WHERE summary <> '{}'::jsonb AND NOT (summary ? 'pending');

        ALTER TABLE goals ADD COLUMN per_week smallint CHECK (per_week BETWEEN 1 AND 14);
        ALTER TABLE goals ADD COLUMN session_min smallint CHECK (session_min BETWEEN 10 AND 240);
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE goals DROP COLUMN session_min;
        ALTER TABLE goals DROP COLUMN per_week;
        ALTER TABLE profile DROP COLUMN interview_done;
        ALTER TABLE profile DROP COLUMN doc;
        DROP INDEX chat_messages_session;
        ALTER TABLE chat_messages DROP COLUMN session_id;
        DROP TABLE chat_sessions;
    """)
