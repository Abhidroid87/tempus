"""Run the assistant against the live local model on real conversations (evals/chat_cases.yaml) and score
it. Everything happens in one transaction that is rolled back: your data is never changed.

    python -m evals.chat_eval [--cases evals/chat_cases.yaml] [--only NAME]

Checks per turn: the router's intent, which actions it produced, where things really landed (times read
back from the schedule after the change), facts remembered, and that a reply never claims a change that
wasn't made. Prints a table and a pass rate; exit code 1 if anything failed.
"""
from __future__ import annotations

import re

import argparse
import sys
import time
from pathlib import Path

import yaml

from datetime import timedelta

from tempus.db import SessionLocal
from tempus.models import Block, Task
from tempus.services import agent
from tempus.services.planner import now_local


def check(expect: dict, msgs, card_lines, s) -> list[str]:
    problems = []
    cards = [m.card or {} for m in msgs]
    pipeline = next((c.get("pipeline") for c in cards if c.get("pipeline")), []) or []
    route = next((p["detail"].split(";")[0] for p in pipeline if p["stage"] == "route"), "?")
    acts = [a for c in cards for a in c.get("actions") or []]
    ops = [a["op"] for a in acts]
    want = expect.get("intent")
    if want and route not in (want if isinstance(want, list) else [want]):
        problems.append(f"intent {route}, wanted {want}")
    if expect.get("no_actions") and acts:
        problems.append("changed things nobody asked for: " + "; ".join(a["label"] for a in acts))
    for op in expect.get("ops", []):
        if op not in ops:
            problems.append(f"no {op} (got {ops or 'nothing'})")
    if expect.get("max_creates") is not None and ops.count("create_task") > expect["max_creates"]:
        problems.append(f"{ops.count('create_task')} new tasks, wanted at most {expect['max_creates']} (a copy of existing work?)")
    if expect.get("no_ids") and re.search(r"#\d+", " ".join(m.content or "" for m in msgs)):
        problems.append("the reply names things by id (#31) instead of by title")
    if expect.get("min_creates") and ops.count("create_task") < expect["min_creates"]:
        problems.append(f"{ops.count('create_task')} new tasks, wanted {expect['min_creates']}+")
    def first_block(word: str):
        tid = next((ln.get("task_id") for ln in card_lines if word.lower() in ln["text"].lower() and ln.get("task_id")), None)
        return (s.query(Block).filter(Block.task_id == tid, Block.status.in_(("planned", "active")))
                .order_by(Block.start_at).first()) if tid else None

    for word, window in (expect.get("starts") or {}).items():
        day = None
        if window.startswith("+"):
            off, window = window[1:].split(" ", 1)
            day = now_local().date() + timedelta(days=int(off))
        lo, hi = window.split("-")
        b = first_block(word)
        if b is None:
            problems.append(f"nothing about '{word}' was placed")
            continue
        hm = f"{b.start_at.astimezone(now_local().tzinfo):%H:%M}"
        if not (lo <= hm <= hi) or (day and b.start_at.astimezone(now_local().tzinfo).date() != day):
            problems.append(f"'{word}' at {b.start_at:%a %H:%M}, wanted {('+' + str((day - now_local().date()).days) + ' ') if day else ''}{window}")
    for word, least in (expect.get("min_minutes") or {}).items():
        tid = next((ln.get("task_id") for ln in card_lines if word.lower() in ln["text"].lower() and ln.get("task_id")), None)
        t = s.get(Task, tid) if tid else None
        if t is None or t.estimate_min < least:
            problems.append(f"'{word}' is {t.estimate_min if t else 0} min, wanted {least}+")
    if expect.get("same_day"):
        days = {b.start_at.astimezone(now_local().tzinfo).date() for ln in card_lines if ln.get("task_id")
                for b in [s.query(Block).filter(Block.task_id == ln["task_id"]).order_by(Block.start_at).first()] if b}
        if len(days) > 1:
            problems.append("day plan spread over " + ", ".join(f"{d:%a}" for d in sorted(days)))
    if expect.get("within_hours"):
        lo, hi = expect["within_hours"].split("-")
        for a in acts:
            for t in s.query(Task).filter(Task.goal_id == a.get("goal_id")).all() if a.get("goal_id") else []:
                for b in s.query(Block).filter(Block.task_id == t.id, Block.status == "planned"):
                    hm = f"{b.start_at.astimezone(now_local().tzinfo):%H:%M}"
                    if not (lo <= hm <= hi):
                        problems.append(f"session at {b.start_at:%a %H:%M}, outside {lo}-{hi}")
    if expect.get("flexible") and not any(a.get("per_week") for a in acts):
        problems.append("goal has a fixed slot, wanted flexible sessions")
    if expect.get("remembers") and not any(p["stage"] == "learn" for p in pipeline):
        problems.append("remembered nothing")
    text = " ".join(m.content for m in msgs)
    if "reply_has" in expect and expect["reply_has"] not in text:
        problems.append(f"reply lacks '{expect['reply_has']}'")
    if expect.get("no_false_claims") and agent.CLAIM.search(text) and not acts:
        problems.append("claims a change it didn't make")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default=str(Path(__file__).with_name("chat_cases.yaml")))
    ap.add_argument("--only")
    args = ap.parse_args()
    cases = yaml.safe_load(Path(args.cases).read_text())
    rows, failed = [], 0
    for case in cases:
        if args.only and args.only not in case["name"]:
            continue
        with SessionLocal() as s:
            try:
                cs = agent.open_session(s, "general")
                for turn in case["turns"]:
                    t0 = time.monotonic()
                    msgs = agent.turn(s, cs, turn["say"].strip(), "auto")
                    lines = [ln for m in msgs for ln in (m.card or {}).get("lines") or []]
                    problems = check(turn.get("expect") or {}, msgs, lines, s)
                    failed += bool(problems)
                    rows.append((case["name"][:44], turn["say"][:40], f"{time.monotonic() - t0:5.1f}s",
                                 "ok" if not problems else "; ".join(problems)))
                    for m in msgs:
                        print(f"  [{case['name'][:30]}] {m.content[:160]}", file=sys.stderr)
                        for ln in (m.card or {}).get("lines") or []:
                            print(f"      {'✓' if ln['ok'] else '!'} {ln['text']}", file=sys.stderr)
            finally:
                s.rollback()  # never keep anything
    for r in rows:
        print(" | ".join(r))
    total = len(rows)
    print(f"\n{total - failed}/{total} turns passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
