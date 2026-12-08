"""Terminal front-end for the PC loop (runs inside the API container via `tempus <cmd>`).

  now                     current + next blocks
  add "title" MIN [--tier N] [--deadline ISO] [--fresh] [--goal slug]
  start ID | done ID [--finished] | pause ID
  tasks                   open tasks
  plan ["text" | --file path | --id N]   negotiate a new plan (Draft -> Confirm -> Lock)
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime

import httpx

API = httpx.Client(base_url="http://127.0.0.1:8000/v1", headers={"X-Tempus-Key": os.environ["TEMPUS_API_KEY"]}, timeout=900)


def call(method: str, path: str, **kw) -> dict:
    r = API.request(method, path, **kw)
    if r.status_code >= 400:
        sys.exit(f"error {r.status_code}: {r.json().get('detail', r.text)}")
    return r.json()


def hm(iso: str) -> str:
    return datetime.fromisoformat(iso).strftime("%a %H:%M")


def show_plan(plan: dict | None) -> None:
    if not plan:
        return
    if plan.get("preemption"):
        print(f"  preemption: {plan['preemption']['reason']}")
    for p in plan["placed"]:
        print(f"  + {p['title']} at {hm(p['start'])}")
    for m in plan["moved"]:
        print(f"  ~ {m['title']} {hm(m['from'])} -> {hm(m['to'])} ({m['shift_min']:+} min)")
    for b in plan["bumped"]:
        print(f"  ! {b['title']}: {b['unscheduled_min']} min did not fit this week")
    for late in plan["late"]:
        print(f"  !! {late['title']} will miss its deadline")
    if plan["conflict"]:
        print("  CONFLICT: a Tier 1 deadline cannot be met. Extend it, drop work, or lower another task's tier.")


def ask(q: dict) -> str:
    choices = [c for c in q.get("choices", []) if c]
    hint = f" [{'/'.join(choices)}]" if choices else (f" [{q['default']}]" if q.get("default") else "")
    while True:
        ans = input(f"? {q['question']}{hint} ").strip() or q.get("default", "")
        if not choices or ans in choices or (ans == "" and "" in q.get("choices", [])):
            return ans
        if ans == "" and choices:
            return choices[0]
        print(f"  choose one of: {', '.join(choices)}")


def negotiate(resp: dict) -> None:
    while True:
        waiting = resp.get("waiting_for")
        sid = resp["strategy"]["id"]
        if waiting is None:
            print(f"Strategy {sid}: {resp['strategy']['status']}")
            show_plan((resp.get("result") or {}).get("plan"))
            return
        if waiting["kind"] == "questions":
            print(f"\nDraft: {waiting['draft']['summary']}")
            for i, t in enumerate(waiting["draft"]["tasks"]):
                print(f"  {i}. {t['title']} · {t['estimate_min']} min · {t['cognitive_demand']}")
            answers = {q["key"]: ask(q) for q in waiting["questions"]}
            resp = call("POST", f"/strategies/{sid}/answer", json={"answers": answers})
        else:
            for o in waiting["options"]:
                star = "  (recommended)" if o["recommended"] else ""
                print(f"\nOption {o['key']}: {o['label']}{star}\n  {o['tradeoff']}")
            choice = input("\nChoose A/B, 'r' to reject, or 'e' to edit answers: ").strip()
            if choice.lower() == "r":
                body = {"reject": True}
            elif choice.lower() == "e":
                key = input("  answer key to change (deadline/start/mode/cognitive_demand/goal): ").strip()
                body = {"answers": {key: input("  new value: ").strip()}}
            else:
                body = {"option": choice.upper() or "A"}
            resp = call("POST", f"/strategies/{sid}/confirm", json=body)


def main(argv: list[str]) -> None:
    p = argparse.ArgumentParser(prog="tempus")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("now")
    sub.add_parser("tasks")
    a = sub.add_parser("add")
    a.add_argument("title")
    a.add_argument("minutes", type=int)
    a.add_argument("--tier", type=int, default=2)
    a.add_argument("--importance", type=int, default=3)
    a.add_argument("--deadline")
    a.add_argument("--fresh", action="store_true")
    a.add_argument("--goal")
    a.add_argument("--why", default="")
    for name in ("start", "done", "pause"):
        c = sub.add_parser(name)
        c.add_argument("block_id", type=int)
        if name == "done":
            c.add_argument("--finished", action="store_true")
    pl = sub.add_parser("plan")
    pl.add_argument("text", nargs="?")
    pl.add_argument("--file")
    pl.add_argument("--id", type=int)
    args = p.parse_args(argv)

    if args.cmd == "now":
        r = call("GET", "/schedule/now")
        cur = r["now"]
        print(f"NOW  [{cur['id']}] {cur['title']} until {hm(cur['end_at'])} ({cur['status']})\n     why: {cur['why']}" if cur else "NOW  free")
        for b in r["next"]:
            print(f"NEXT [{b['id']}] {hm(b['start_at'])} {b['title']}")
    elif args.cmd == "tasks":
        for t in call("GET", "/tasks"):
            dl = f" due {hm(t['deadline'])}" if t["deadline"] else ""
            print(f"[{t['id']}] T{t['tier']} {t['title']} · {t['remaining_min']}/{t['estimate_min']} min · {t['status']}{dl}")
    elif args.cmd == "add":
        body = {"title": args.title, "estimate_min": args.minutes, "tier": args.tier, "importance": args.importance,
                "deadline": args.deadline, "goal_slug": args.goal, "why": args.why,
                "cognitive_demand": "fresh_mind" if args.fresh else "free_time"}
        r = call("POST", "/tasks", json={k: v for k, v in body.items() if v is not None})
        print(f"Added task {r['task']['id']}")
        show_plan(r["plan"])
    elif args.cmd == "start":
        r = call("POST", f"/blocks/{args.block_id}/start")
        print(f"Started {r['block']['title']} until {hm(r['block']['end_at'])}\n  why: {r['block']['why']}")
    elif args.cmd == "pause":
        mode = ask({"question": "Resume", "choices": ["later", "immediate"]})
        reason = ask({"question": "Honest reason", "choices": ["lost_focus", "sleepy", "urgent_work", "blocked"]})
        note = input("? Note (optional) ")
        r = call("POST", f"/blocks/{args.block_id}/pause", json={"resume_mode": mode, "reason": reason, "note": note})
        print(f"Paused after {r['minutes_done']} min; {r['remaining_min']} min left")
        show_plan(r["plan"])
    elif args.cmd == "done":
        diff = ask({"question": "How was it", "choices": ["balanced", "easy", "hard", "unexpected"]})
        comment = input("? Comment (optional) ")
        r = call("POST", f"/blocks/{args.block_id}/complete",
                 json={"difficulty": diff, "comment": comment, "task_finished": args.finished})
        print(f"Logged {r['actual_min']} min")
        show_plan(r["plan"])
    elif args.cmd == "plan":
        if args.id:
            st = call("GET", f"/strategies/{args.id}")
            resp = call("POST", f"/strategies/{args.id}/start") if st["strategy"]["status"] == "pending_strategy" else st
        else:
            text = open(args.file).read() if args.file else (args.text or sys.stdin.read())
            print("Drafting with the local model (slow by design; it is CPU-capped)...")
            resp = call("POST", "/strategies", json={"raw_input": text})
        negotiate(resp)


if __name__ == "__main__":
    main(sys.argv[1:])
