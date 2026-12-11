"""ORM mapping of the tables in alembic/versions. The migrations are the source of truth;
constraints (CHECKs, the no-overlap EXCLUDE) live there, not here."""
from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import ARRAY, BigInteger, ForeignKey, SmallInteger, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

EMBED_DIM = 768


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JSONB, list[Any]: JSONB, str: Text}


class Goal(Base):
    __tablename__ = "goals"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    slug: Mapped[str]
    title: Mapped[str]
    why: Mapped[str] = mapped_column(default="")
    target_rate: Mapped[float] = mapped_column(default=0.8)
    status: Mapped[str] = mapped_column(default="active")
    target_date: Mapped[date | None]
    kind: Mapped[str] = mapped_column(default="habit")  # habit | finance
    area: Mapped[str] = mapped_column(default="other")  # life area: colour + cover in the UI
    per_week: Mapped[int | None] = mapped_column(SmallInteger)  # flexible goal: sessions a week, placed by the solver
    session_min: Mapped[int | None] = mapped_column(SmallInteger)
    target_amount: Mapped[Decimal | None]
    saved_amount: Mapped[Decimal] = mapped_column(default=Decimal("0"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Anchor(Base):
    __tablename__ = "anchors"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    kind: Mapped[str]  # routine | goal
    title: Mapped[str]
    goal_id: Mapped[int | None] = mapped_column(ForeignKey("goals.id"))
    start_time: Mapped[time]
    duration_min: Mapped[int]
    flex_min: Mapped[int] = mapped_column(default=0)
    days: Mapped[list[int]] = mapped_column(ARRAY(SmallInteger), default=lambda: [0, 1, 2, 3, 4, 5, 6])
    why: Mapped[str] = mapped_column(default="")
    active: Mapped[bool] = mapped_column(default=True)


class Strategy(Base):
    __tablename__ = "strategies"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    title: Mapped[str]
    status: Mapped[str] = mapped_column(default="pending_strategy")
    raw_input: Mapped[str]
    source: Mapped[str] = mapped_column(default="api")
    source_ref: Mapped[str | None]
    mode: Mapped[str | None]
    questions: Mapped[list[Any] | None]
    answers: Mapped[dict[str, Any] | None]
    options: Mapped[list[Any] | None]
    chosen_option: Mapped[str | None]
    thread_id: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    locked_at: Mapped[datetime | None]


class Task(Base):
    __tablename__ = "tasks"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    title: Mapped[str]
    notes: Mapped[str] = mapped_column(default="")
    tier: Mapped[int] = mapped_column(SmallInteger)
    importance: Mapped[int] = mapped_column(SmallInteger, default=3)
    status: Mapped[str] = mapped_column(default="pending")
    estimate_min: Mapped[int]
    remaining_min: Mapped[int]
    min_block_min: Mapped[int] = mapped_column(default=25)
    max_block_min: Mapped[int] = mapped_column(default=90)
    cognitive_demand: Mapped[str] = mapped_column(default="free_time")
    deadline: Mapped[datetime | None]
    not_before: Mapped[datetime | None]
    goal_id: Mapped[int | None] = mapped_column(ForeignKey("goals.id"))
    strategy_id: Mapped[int | None] = mapped_column(ForeignKey("strategies.id"))
    why: Mapped[str] = mapped_column(default="")
    source: Mapped[str] = mapped_column(default="user")
    time_windows: Mapped[list[Any] | None]
    checklist: Mapped[list[Any]] = mapped_column(default=list)
    practice: Mapped[bool] = mapped_column(default=False)  # lives inside its goal's slots, not scheduled alone
    context: Mapped[dict[str, Any]] = mapped_column(default=dict)  # what the AI learned about this task
    area: Mapped[str] = mapped_column(default="other")  # life area (tempus.areas); guessed if not given
    fixed: Mapped[bool] = mapped_column(default=False)  # meeting/appointment: exactly at not_before
    remind_min: Mapped[int | None]  # remind this many minutes before (phone)
    alarm: Mapped[bool] = mapped_column(default=False)  # ring like an alarm instead of a quiet notification
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBED_DIM))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())
    completed_at: Mapped[datetime | None]


class TaskDependency(Base):
    __tablename__ = "task_dependencies"
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id"), primary_key=True)
    depends_on_id: Mapped[int] = mapped_column(ForeignKey("tasks.id"), primary_key=True)


class PlanVersion(Base):
    __tablename__ = "plan_versions"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    trigger: Mapped[str]
    reason: Mapped[str] = mapped_column(default="")
    solver_status: Mapped[str]
    objective: Mapped[float | None]
    preemption: Mapped[dict[str, Any] | None]
    diff: Mapped[dict[str, Any] | None]


class Block(Base):
    __tablename__ = "schedule_blocks"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    plan_version_id: Mapped[int] = mapped_column(ForeignKey("plan_versions.id"))
    task_id: Mapped[int | None] = mapped_column(ForeignKey("tasks.id"))
    anchor_id: Mapped[int | None] = mapped_column(ForeignKey("anchors.id"))
    chunk_index: Mapped[int] = mapped_column(SmallInteger, default=0)
    start_at: Mapped[datetime]
    end_at: Mapped[datetime]
    status: Mapped[str] = mapped_column(default="planned")
    why: Mapped[str] = mapped_column(default="")


class PauseLog(Base):
    __tablename__ = "pause_logs"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    block_id: Mapped[int | None] = mapped_column(ForeignKey("schedule_blocks.id"))
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id"))
    paused_at: Mapped[datetime] = mapped_column(server_default=func.now())
    resume_mode: Mapped[str]
    reason: Mapped[str]
    note: Mapped[str] = mapped_column(default="")
    minutes_done: Mapped[int] = mapped_column(default=0)


class SessionLog(Base):
    __tablename__ = "session_logs"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    block_id: Mapped[int | None] = mapped_column(ForeignKey("schedule_blocks.id"))
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id"))
    started_at: Mapped[datetime]
    ended_at: Mapped[datetime]
    actual_min: Mapped[int]
    planned_min: Mapped[int]
    cognitive_demand: Mapped[str]
    difficulty: Mapped[str]
    comment: Mapped[str] = mapped_column(default="")


class GoalJournal(Base):
    __tablename__ = "goal_journals"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    goal_id: Mapped[int] = mapped_column(ForeignKey("goals.id"))
    entry_date: Mapped[date]
    did_today: Mapped[str] = mapped_column(default="")
    next_ideas: Mapped[str] = mapped_column(default="")
    source_path: Mapped[str | None]
    content_hash: Mapped[str | None]
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBED_DIM))


class Entity(Base):
    __tablename__ = "entities"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    kind: Mapped[str]
    name: Mapped[str]
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBED_DIM))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Fact(Base):
    __tablename__ = "facts"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("entities.id"))
    predicate: Mapped[str]
    object_id: Mapped[int | None] = mapped_column(ForeignKey("entities.id"))
    value: Mapped[dict[str, Any] | None]
    statement: Mapped[str]
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBED_DIM))
    valid_from: Mapped[datetime]
    valid_to: Mapped[datetime | None]
    recorded_at: Mapped[datetime] = mapped_column(server_default=func.now())
    invalidated_at: Mapped[datetime | None]
    superseded_by: Mapped[int | None] = mapped_column(ForeignKey("facts.id"))
    source_kind: Mapped[str]
    source_id: Mapped[str | None]


class PlanStyle(Base):
    """How your days should be shaped; adjusted from your end-of-day reviews (services/daystyle.py)."""
    __tablename__ = "plan_style"
    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=1)
    break_min: Mapped[int] = mapped_column(default=10)
    max_block_min: Mapped[int] = mapped_column(default=90)
    focus_cap_min: Mapped[int] = mapped_column(default=300)
    history: Mapped[list[Any]] = mapped_column(default=list)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class DetectorPref(Base):
    __tablename__ = "detector_prefs"
    kind: Mapped[str] = mapped_column(primary_key=True)
    enabled: Mapped[bool] = mapped_column(default=True)
    sensitivity: Mapped[float] = mapped_column(default=1.0)


class Nudge(Base):
    __tablename__ = "nudges"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    kind: Mapped[str]
    task_id: Mapped[int | None] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"))
    block_id: Mapped[int | None] = mapped_column(BigInteger)
    message: Mapped[str]
    evidence: Mapped[str] = mapped_column(default="")
    status: Mapped[str] = mapped_column(default="shown")
    suggestions: Mapped[list[Any] | None]  # free-time ideas you can accept in one tap
    gap_start: Mapped[datetime | None]
    gap_end: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class GoalComment(Base):
    """A conversation about one long-term goal (its slot, lessons, why): same propose-then-Apply rules."""
    __tablename__ = "goal_comments"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    goal_id: Mapped[int] = mapped_column(ForeignKey("goals.id", ondelete="CASCADE"))
    body: Mapped[str]
    source: Mapped[str] = mapped_column(default="pc")
    change_set: Mapped[dict[str, Any] | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class FinanceMessage(Base):
    __tablename__ = "finance_messages"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    role: Mapped[str]
    body: Mapped[str]
    change_set: Mapped[dict[str, Any] | None]
    advice: Mapped[list[Any] | None]
    source: Mapped[str] = mapped_column(default="pc")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Experiment(Base):
    __tablename__ = "experiments"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    day: Mapped[date]
    task_id: Mapped[int | None] = mapped_column(ForeignKey("tasks.id", ondelete="SET NULL"))
    kind: Mapped[str]
    label: Mapped[str]
    original: Mapped[dict[str, Any]] = mapped_column(default=dict)
    outcome: Mapped[str | None]
    reverted: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Play(Base):
    """One technique in the playbook (services/playbook.py)."""
    __tablename__ = "playbook"
    key: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    area: Mapped[str] = mapped_column(default="focus")
    source: Mapped[str] = mapped_column(default="library")
    status: Mapped[str] = mapped_column(default="active")
    card: Mapped[dict[str, Any]] = mapped_column(default=dict)
    wins: Mapped[int] = mapped_column(default=0)
    losses: Mapped[int] = mapped_column(default=0)
    level: Mapped[int] = mapped_column(SmallInteger, default=1)
    streak: Mapped[int] = mapped_column(SmallInteger, default=0)
    last_tried: Mapped[date | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Memory(Base):
    __tablename__ = "memories"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    area: Mapped[str] = mapped_column(default="other")
    kind: Mapped[str] = mapped_column(default="approach")
    text: Mapped[str]
    source: Mapped[str] = mapped_column(default="")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class AiActivity(Base):
    """What the AI did on its own, shown as notifications instead of a chat log."""
    __tablename__ = "ai_activity"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    kind: Mapped[str]  # created | changed | learned | planned | advised
    summary: Mapped[str]
    task_id: Mapped[int | None] = mapped_column(ForeignKey("tasks.id", ondelete="SET NULL"))
    seen: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class TaskComment(Base):
    __tablename__ = "task_comments"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id"))
    body: Mapped[str]
    source: Mapped[str] = mapped_column(default="pc")
    intent: Mapped[str | None]
    options: Mapped[list[Any] | None]  # choices the AI offered in this reply
    change_set: Mapped[dict[str, Any] | None]  # edits the side bot proposes; applied only on "Apply"
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Transaction(Base):
    __tablename__ = "transactions"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    occurred_on: Mapped[date]
    amount: Mapped[Decimal]
    direction: Mapped[str]  # expense | income
    category: Mapped[str] = mapped_column(default="other")
    necessity: Mapped[str] = mapped_column(default="useful")  # essential | useful | waste
    note: Mapped[str] = mapped_column(default="")
    goal_id: Mapped[int | None] = mapped_column(ForeignKey("goals.id"))
    source: Mapped[str] = mapped_column(default="manual")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class ChatSession(Base):
    """One conversation, about one thing (focus): a task, a goal, a plan, today, a new task or anything."""
    __tablename__ = "chat_sessions"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    title: Mapped[str] = mapped_column(default="New chat")
    focus_kind: Mapped[str] = mapped_column(default="general")
    focus_id: Mapped[int | None] = mapped_column(BigInteger)
    draft: Mapped[dict[str, Any] | None]  # pending changes the conversation is shaping (applied on Apply)
    summary: Mapped[str] = mapped_column(default="")
    status: Mapped[str] = mapped_column(default="open")
    client_key: Mapped[str | None]  # set when the phone started it (before the PC assigned an id)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    session_id: Mapped[int | None] = mapped_column(ForeignKey("chat_sessions.id", ondelete="CASCADE"))
    role: Mapped[str]
    content: Mapped[str]
    card: Mapped[dict[str, Any] | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Checkin(Base):
    __tablename__ = "checkins"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    day: Mapped[date]
    kind: Mapped[str]
    rating: Mapped[int | None] = mapped_column(SmallInteger)
    energy: Mapped[int | None] = mapped_column(SmallInteger)
    note: Mapped[str] = mapped_column(default="")
    source: Mapped[str] = mapped_column(default="pc")
    helpful: Mapped[str | None]
    tags: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    adjustments: Mapped[dict[str, Any] | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class AppSetting(Base):
    """Choices made on the PC that the phone follows too (services/appearance.py)."""
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(default=dict)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class RelayOp(Base):
    __tablename__ = "relay_ops"
    outbox_id: Mapped[str] = mapped_column(primary_key=True)
    op: Mapped[str]
    status: Mapped[str]
    result: Mapped[dict[str, Any] | None]
    processed_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Profile(Base):
    __tablename__ = "profile"
    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=1)
    answers: Mapped[dict[str, Any]] = mapped_column(default=dict)
    summary: Mapped[dict[str, Any]] = mapped_column(default=dict)
    doc: Mapped[str] = mapped_column(Text, default="")  # "About me": Markdown the assistant keeps and you can edit
    interview_done: Mapped[bool] = mapped_column(default=False)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class RewardEvent(Base):
    __tablename__ = "reward_events"
    id: Mapped[str] = mapped_column(primary_key=True)
    kind: Mapped[str]
    minutes: Mapped[int]
    reason: Mapped[str] = mapped_column(default="")
    task_id: Mapped[int | None] = mapped_column(ForeignKey("tasks.id"))
    block_id: Mapped[int | None] = mapped_column(ForeignKey("schedule_blocks.id"))
    source: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class LlmCall(Base):
    __tablename__ = "llm_calls"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    at: Mapped[datetime] = mapped_column(server_default=func.now())
    model: Mapped[str]
    purpose: Mapped[str]
    prompt_hash: Mapped[str]
    prompt_tokens: Mapped[int | None]
    completion_tokens: Mapped[int | None]
    duration_ms: Mapped[int | None]
    ok: Mapped[bool]
    remote: Mapped[bool] = mapped_column(default=False)
    error: Mapped[str | None]


class VaultNote(Base):
    __tablename__ = "vault_notes"
    path: Mapped[str] = mapped_column(primary_key=True)
    kind: Mapped[str]
    direction: Mapped[str]
    tempus_ref: Mapped[str | None]
    content_hash: Mapped[str]
    synced_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


# Every task/goal gets a life area: the one you or the model chose, else the goal's, else a guess
# from the title (tempus.areas). One place, so every creation path (API, chat, relay, nightly) agrees.
from sqlalchemy import event  # noqa: E402


@event.listens_for(Task, "before_insert")
def _task_area(mapper, conn, t: Task) -> None:  # noqa: ARG001
    from tempus.areas import guess

    if not t.area or t.area == "other":
        goal_area = conn.execute(Goal.__table__.select().with_only_columns(Goal.__table__.c.area)
                                 .where(Goal.__table__.c.id == t.goal_id)).scalar() if t.goal_id else None
        t.area = guess(t.title, goal_area)


@event.listens_for(Goal, "before_insert")
def _goal_area(mapper, conn, g: Goal) -> None:  # noqa: ARG001
    from tempus.areas import guess

    if not g.area or g.area == "other":
        g.area = guess(f"{g.title} {g.why}")
