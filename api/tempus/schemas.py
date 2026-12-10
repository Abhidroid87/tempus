from __future__ import annotations

from datetime import date, datetime, time
from typing import ClassVar, Literal

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from tempus import windows as tw


class Orm(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class GoalIn(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    title: str
    why: str = ""
    target_rate: float = Field(0.8, gt=0, le=1)
    target_date: date | None = None


class GoalOut(Orm):
    id: int
    slug: str
    title: str
    why: str
    target_rate: float
    status: str


class AnchorIn(BaseModel):
    kind: Literal["routine", "goal"]
    title: str
    goal_slug: str | None = None
    start: time
    duration_min: int = Field(gt=0, le=720)
    flex_min: int = Field(0, ge=0, le=240)
    days: list[int] = [0, 1, 2, 3, 4, 5, 6]
    why: str = ""


class AnchorOut(Orm):
    id: int
    kind: str
    title: str
    goal_id: int | None
    start_time: time
    duration_min: int
    flex_min: int
    days: list[int]


class TaskIn(BaseModel):
    title: str
    tier: Literal[1, 2, 3] = 2
    importance: int = Field(3, ge=1, le=5)
    estimate_min: int = Field(gt=0, le=60 * 40)
    deadline: datetime | None = None
    not_before: datetime | None = None
    cognitive_demand: Literal["fresh_mind", "free_time"] = "free_time"
    min_block_min: int = Field(25, ge=5)
    max_block_min: int = Field(90, ge=5)
    goal_slug: str | None = None
    why: str = ""
    notes: str = ""
    area: Literal["work", "learning", "health", "home", "money", "people", "other"] | None = None
    fixed: bool = False  # starts exactly at not_before (meetings, appointments)
    remind_min: int | None = Field(None, ge=0, le=1440)
    alarm: bool = False
    depends_on: list[int] = []
    # "Mon-Fri 18:00-21:00" or the stored list form; None/"any" = no restriction
    time_windows: list[dict] | None = None

    @field_validator("time_windows", mode="before")
    @classmethod
    def parse_windows(cls, v: Any):
        return tw.parse(v) if isinstance(v, str) else tw.validate(v)

    @model_validator(mode="after")
    def tier1_needs_deadline(self) -> TaskIn:
        if self.tier == 1 and self.deadline is None:
            raise ValueError("Tier 1 is for hard-deadline tasks; give a deadline or use tier 2")
        if self.max_block_min < self.min_block_min:
            raise ValueError("max_block_min must be >= min_block_min")
        return self


class TaskPatch(BaseModel):
    title: str | None = None
    tier: Literal[1, 2, 3] | None = None
    importance: int | None = Field(None, ge=1, le=5)
    estimate_min: int | None = Field(None, gt=0)
    remaining_min: int | None = Field(None, ge=0)
    deadline: datetime | None = None
    not_before: datetime | None = None
    cognitive_demand: Literal["fresh_mind", "free_time"] | None = None
    status: Literal["pending", "dropped", "done"] | None = None
    why: str | None = None
    notes: str | None = None
    checklist: list[dict] | None = None
    context: dict[str, str] | None = None  # what the AI knows about the task; you can edit or forget items
    area: Literal["work", "learning", "health", "home", "money", "people", "other"] | None = None
    fixed: bool | None = None
    remind_min: int | None = Field(None, ge=0, le=1440)
    alarm: bool | None = None
    goal_slug: str | None = None
    time_windows: list[dict] | None = None

    @field_validator("time_windows", mode="before")
    @classmethod
    def parse_windows(cls, v: Any):
        return tw.parse(v) if isinstance(v, str) else tw.validate(v)

    # Fields that change the plan; editing only notes/checklist never triggers a re-solve.
    SCHEDULE_FIELDS: ClassVar[set[str]] = {"tier", "importance", "estimate_min", "remaining_min", "deadline",
                                            "not_before", "cognitive_demand", "status", "time_windows", "fixed"}


class TaskOut(Orm):
    id: int
    title: str
    tier: int
    importance: int
    status: str
    estimate_min: int
    remaining_min: int
    cognitive_demand: str
    deadline: datetime | None
    not_before: datetime | None = None
    goal_id: int | None
    strategy_id: int | None = None
    why: str
    notes: str = ""
    source: str
    checklist: list = []
    time_windows: list | None = None
    time_windows_text: str = "any"
    practice: bool = False
    context: dict = {}
    area: str = "other"
    fixed: bool = False
    remind_min: int | None = None
    alarm: bool = False

    @model_validator(mode="after")
    def windows_text(self) -> TaskOut:
        self.time_windows_text = tw.format(self.time_windows)
        return self


class BlockOut(Orm):
    id: int
    task_id: int | None
    anchor_id: int | None
    start_at: datetime
    end_at: datetime
    status: str
    why: str
    title: str = ""
    kind: str = ""  # task | goal | routine
    area: str = "other"  # life area of the task or the goal (colour in the UI)
    goal_slug: str | None = None  # for goal sessions: opens the goal page


class PauseIn(BaseModel):
    resume_mode: Literal["immediate", "later"]
    reason: Literal["sleepy", "urgent_work", "blocked", "lost_focus", "break", "other"]
    note: str = ""


class CompleteIn(BaseModel):
    difficulty: Literal["easy", "balanced", "hard", "unexpected"]
    comment: str = ""
    task_finished: bool = False


class StrategyIn(BaseModel):
    raw_input: str = Field(min_length=3)
    title: str = "Untitled plan"
    start: bool = True


class AnswerIn(BaseModel):
    answers: dict[str, str]


class ConfirmIn(BaseModel):
    option: str | None = None
    reject: bool = False
    answers: dict[str, str] | None = None  # tweak and re-price instead of choosing


class StrategyOut(Orm):
    id: int
    title: str
    status: str
    questions: list | None
    options: list | None
    chosen_option: str | None
