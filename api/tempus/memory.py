"""Bi-temporal memory: entities + facts in Postgres (the Graphiti idea, without Graphiti).

A fact is either an attribute (`value`) or an edge to another entity (`object_id`).
Asserting a new value for the same (subject, predicate) closes the old fact
(valid_to = now, superseded_by = new) instead of overwriting it, so the vault can
show how a pattern or belief changed over time. Re-asserting the current value is a no-op.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from tempus.models import Entity, Fact


def entity(s: Session, kind: str, name: str) -> Entity:
    e = s.scalar(select(Entity).where(Entity.kind == kind, Entity.name == name))
    if e is None:
        e = Entity(kind=kind, name=name)
        s.add(e)
        s.flush()
    return e


def current(s: Session, subject: Entity, predicate: str) -> Fact | None:
    return s.scalar(select(Fact).where(
        Fact.subject_id == subject.id, Fact.predicate == predicate,
        Fact.valid_to.is_(None), Fact.invalidated_at.is_(None),
    ))


def assert_fact(
    s: Session, subject: Entity, predicate: str, statement: str, *, at: datetime, source_kind: str,
    value: dict | None = None, obj: Entity | None = None, source_id: str | None = None,
) -> Fact | None:
    """Record that `subject predicate value/obj` holds from `at`. Returns the new fact, or None if unchanged."""
    old = current(s, subject, predicate)
    if old is not None and old.value == value and old.object_id == (obj.id if obj else None):
        return None
    new = Fact(subject_id=subject.id, predicate=predicate, object_id=obj.id if obj else None, value=value,
               statement=statement, valid_from=at, source_kind=source_kind, source_id=source_id)
    s.add(new)
    s.flush()
    if old is not None:
        old.valid_to, old.superseded_by = at, new.id
    return new


def retract(s: Session, subject: Entity, predicate: str, at: datetime) -> None:
    """The fact stopped being true (e.g. a friction pattern faded): close it without a successor."""
    old = current(s, subject, predicate)
    if old is not None:
        old.valid_to = at


def facts_touching(s: Session, entity_ids: list[int]) -> list[Fact]:
    if not entity_ids:
        return []
    return list(s.scalars(select(Fact).where(
        Fact.invalidated_at.is_(None), or_(Fact.subject_id.in_(entity_ids), Fact.object_id.in_(entity_ids)),
    ).order_by(Fact.valid_from, Fact.id)))
