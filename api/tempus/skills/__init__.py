"""The assistant's skills: what it can read and what it can change, one module per area.

Every chat turn reads each skill's facts (`read`) into the model's context, and every action the model
returns belongs to exactly one skill (`ops`). The reply card carries a trace of which skills were read
and which wrote, so you can see how an answer was made. Skills with a background `check` also run on
their own from n8n (POST /v1/ai/skills/<key>/check), so they show up there by name.

  schedule   read: your schedule, free slots, how today is going vs the plan
             write: add / move / change / remove / postpone tasks, add steps
  reminders  read: which upcoming blocks have a reminder or alarm (and which don't)
             write: set a reminder or alarm on a task   check: give fixed/important blocks one
  timeline   read: goal slots, overlaps   write: change/remove goal slots, fill free time, start a plan
  context    read: what this chat is about (task, goal, day, new task), the task's details and notes
  rewards    read: unlock minutes earned/spent, streak (read-only in chat)
  cognitive  read: energy by hour, pauses, focus pattern, day ratings, your plan style
             check: one feedback note a day into your notifications
  strategies read: today's experiment, which techniques work for you   check: the daily pick (playbook)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from sqlalchemy.orm import Session

from tempus.models import ChatSession


@dataclass(frozen=True)
class Skill:
    key: str
    name: str
    reads: str
    writes: str
    read: Callable[[Session, ChatSession], str]
    ops: tuple[str, ...] = ()
    check: Callable[[Session], dict] | None = field(default=None)


def registry() -> list[Skill]:
    from tempus.skills import cognitive, context, reminders, rewards, schedule, strategies, timeline

    return [context.SKILL, schedule.SKILL, timeline.SKILL, reminders.SKILL, rewards.SKILL, cognitive.SKILL, strategies.SKILL]


def by_op() -> dict[str, str]:
    return {op: sk.key for sk in registry() for op in sk.ops}


def get(key: str) -> Skill | None:
    return next((sk for sk in registry() if sk.key == key), None)
