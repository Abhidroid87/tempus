"""Supabase relay against an in-memory fake of the PostgREST tables (no network)."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from tests.conftest import NOW
from tests.test_api_flow import blocks, seed


class FakeRest:
    def __init__(self):
        self.tables: dict[str, dict] = {}
        self.warnings: list[str] = []

    def select(self, table, **params):
        rows = list(self.tables.get(table, {}).values())
        if params.get("status") == "eq.pending":
            rows = [r for r in rows if r["status"] == "pending"]
        return sorted(rows, key=lambda r: r.get("created_at", ""))

    def upsert(self, table, rows, key):
        assert all(r.get("value", {}) is not None for r in rows), f"{table}: NULL value (Supabase refuses it)"
        t = self.tables.setdefault(table, {})
        for r in rows:
            t[str(r[key])] = {**t.get(str(r[key]), {}), **r}

    def update(self, table, match, values):
        key = match["id"].removeprefix("eq.")
        self.tables[table][key].update(values)

    def delete_except(self, table, key, keep, **extra):
        keep = {str(k) for k in keep}
        self.tables[table] = {k: v for k, v in self.tables.get(table, {}).items() if k in keep}

    @property
    def http(self):  # only what prune_history uses: DELETE outbox rows not pending and created before a time
        rest = self

        class H:
            def delete(self, path, params=None):
                before = datetime.fromisoformat(params["created_at"].removeprefix("lt."))
                rows = rest.tables.get(path.strip("/"), {})
                for k in [k for k, r in rows.items() if r["status"] != "pending" and datetime.fromisoformat(r["created_at"]) < before]:
                    del rows[k]
        return H()

    def enqueue(self, op_id, op, payload, minute=0):
        self.tables.setdefault("tempus_mobile_outbox", {})[op_id] = {
            "id": op_id, "op": op, "payload": payload, "status": "pending",
            "created_at": (NOW + timedelta(minutes=minute)).isoformat()}


@pytest.fixture
def relay_on(monkeypatch):
    from tempus.config import settings

    monkeypatch.setattr(settings(), "supabase_url", "https://example.supabase.co")
    monkeypatch.setattr(settings(), "supabase_service_key", "sb_secret_test")
    return FakeRest()


def run_sync(rest, pc_state="online"):
    from tempus import relay
    from tempus.db import SessionLocal

    with SessionLocal() as s:
        return relay.sync(s, pc_state=pc_state, rest=rest)


def test_disabled_without_keys(client):
    assert client.post("/v1/relay/sync").json()["enabled"] is False


def test_masked_service_key_gives_a_clear_error_not_a_crash(client, monkeypatch):
    from tempus.config import settings

    monkeypatch.setattr(settings(), "supabase_url", "https://example.supabase.co")
    monkeypatch.setattr(settings(), "supabase_service_key", "sb_secret_abcde" + "\u2022" * 26)  # CLI's masked preview
    r = client.post("/v1/relay/sync")
    assert r.status_code == 502 and "tempus supabase key" in r.json()["detail"]


def test_push_mirrors_plan_and_marks_pc_state(client, tmp_path, relay_on):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Write report", "estimate_min": 60, "time_windows": "Mon-Fri 9-17"}).json()
    out = run_sync(relay_on, pc_state="offline")
    assert out["pushed"]["tempus_tasks"] == 1 and out["pushed"]["tempus_blocks"] > 0
    task = relay_on.tables["tempus_tasks"][str(t["task"]["id"])]
    assert task["time_windows_text"] == "Mon-Fri 09:00-17:00"
    assert relay_on.tables["tempus_sync_state"]["pc"]["value"]["state"] == "offline"
    assert relay_on.tables["tempus_sync_state"]["appearance"]["value"]["accent"] == "#ededed"  # the phone follows the PC
    assert {r["kind"] for r in relay_on.tables["tempus_blocks"].values()} >= {"task", "goal", "routine"}


def test_phone_ops_apply_once_then_replan_and_ack(client, tmp_path, relay_on, fake_llm):
    seed(tmp_path)
    a = client.post("/v1/tasks", json={"title": "Read paper", "estimate_min": 60}).json()["task"]
    b = client.post("/v1/tasks", json={"title": "Email landlord", "estimate_min": 15}).json()["task"]
    fake_llm["task_chat"] = {"reply": "Okay, tomorrow then.", "intent": "defer", "defer_until": "", "learned": [], "add_subtasks": [],
                             "options": []}
    relay_on.enqueue("op-1", "task.session", {"task_id": a["id"], "started_at": (NOW - timedelta(hours=2)).isoformat(),
                                              "ended_at": (NOW - timedelta(hours=1)).isoformat(),
                                              "difficulty": "hard", "finished": True})
    relay_on.enqueue("op-2", "task.comment", {"task_id": b["id"], "body": "do this later"}, minute=1)
    relay_on.enqueue("op-3", "plan.submit", {"text": "Plan a weekend trek", "title": "Trek"}, minute=2)
    relay_on.enqueue("op-4", "task.pause", {"task_id": 999999, "reason": "sleepy"}, minute=3)
    out = run_sync(relay_on)
    assert [x["id"] for x in out["applied"]] == ["op-1", "op-2", "op-3"]
    assert [x["id"] for x in out["rejected"]] == ["op-4"]
    assert out["plan"] is not None
    outbox = relay_on.tables["tempus_mobile_outbox"]
    assert outbox["op-1"]["status"] == "applied" and outbox["op-4"]["status"] == "rejected"

    tasks = {t["title"]: t for t in client.get("/v1/tasks", params={"status": "done"}).json()}
    assert "Read paper" in tasks
    ai = next(c for c in relay_on.tables["tempus_comments"].values() if c["source"] == "ai")
    relay_on.enqueue("op-5", "task.apply", {"task_id": b["id"], "comment_id": int(ai["id"].split("-")[1])}, minute=4)
    run_sync(relay_on)  # you pressed Apply on the phone
    assert any("Move it to" in a["summary"] for a in relay_on.tables["tempus_ai_activity"].values())
    landlord = next(t for t in client.get("/v1/tasks").json() if t["title"] == "Email landlord")
    assert landlord["not_before"] and landlord["not_before"] >= (NOW + timedelta(days=1)).date().isoformat()
    assert all(x["task_id"] != b["id"] or x["start_at"] >= (NOW + timedelta(days=1)).date().isoformat()
               for x in blocks(client, 0))
    assert any(r["title"] == "Trek" for r in relay_on.tables["tempus_pending_strategies"].values())
    assert any(c["intent"] == "defer" for c in relay_on.tables["tempus_comments"].values())
    # the phone sees the AI's answer in that task's thread, with the change proposed (not applied yet)
    ai = next(c for c in relay_on.tables["tempus_comments"].values() if c["source"] == "ai" and c["body"] == "Okay, tomorrow then.")
    assert ai["change_set"]["rows"][0]["field"] == "not_before"

    # A remote ack that never arrived must not re-apply the op on the next sync.
    outbox["op-1"]["status"] = "pending"
    again = run_sync(relay_on)
    assert [x["id"] for x in again["applied"]] == ["op-1"]
    assert len(client.get("/v1/tasks", params={"status": "done"}).json()) == 1


def test_comment_waits_for_the_model_instead_of_guessing(client, tmp_path, relay_on, monkeypatch):
    seed(tmp_path)
    from tempus import llm

    def down(*a, **k):
        raise llm.LlmUnavailable("ollama is off")

    monkeypatch.setattr(llm, "complete_json", down)
    t = client.post("/v1/tasks", json={"title": "Taxes", "estimate_min": 30}).json()["task"]
    relay_on.enqueue("op-9", "task.comment", {"task_id": t["id"], "body": "drop this"})
    out = run_sync(relay_on)
    assert out["deferred"][0]["id"] == "op-9"
    assert relay_on.tables["tempus_mobile_outbox"]["op-9"]["status"] == "pending"


def test_rewards_ledger_earns_once_per_completed_block_and_records_spends(client, tmp_path, relay_on):
    seed(tmp_path)
    from tempus.services.rewards import earned_minutes

    assert earned_minutes(50, 60) == 12 and earned_minutes(20, 60) == 0 and earned_minutes(30, 30) == 6
    assert earned_minutes(200, 200) == 30 and earned_minutes(10, 15) == 5
    t = client.post("/v1/tasks", json={"title": "Deep work", "estimate_min": 60}).json()["task"]
    blk = next(b for b in blocks(client) if b["task_id"] == t["id"])
    # completed offline on the phone (twice delivered!) + a spend with a client id
    for op_id in ("op-a", "op-a"):
        relay_on.enqueue(op_id, "task.session", {"task_id": t["id"], "block_id": blk["id"], "started_at": NOW.isoformat(),
                                                 "ended_at": (NOW + timedelta(minutes=55)).isoformat(), "planned_min": 60,
                                                 "finished": True})
    relay_on.enqueue("op-b", "reward.event", {"id": "spend-123", "kind": "spend", "minutes": 5, "reason": "YouTube"}, minute=1)
    out = run_sync(relay_on)
    assert {x["id"] for x in out["applied"]} == {"op-a", "op-b"}
    ledger = relay_on.tables["tempus_reward_ledger"]
    assert set(ledger) == {f"earn-block-{blk['id']}", "spend-123"}  # one earn for the block, no duplicates
    assert ledger[f"earn-block-{blk['id']}"]["minutes"] == 12 and ledger["spend-123"]["source"] == "phone"
    run_sync(relay_on)
    assert len(relay_on.tables["tempus_reward_ledger"]) == 2  # stable across syncs


def test_phone_starts_blocks_and_accepts_free_time(client, tmp_path, relay_on):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Write", "estimate_min": 30}).json()["task"]
    blk = next(b for b in blocks(client) if b["task_id"] == t["id"])
    relay_on.enqueue("op-1", "block.start", {"block_id": blk["id"], "at": NOW.isoformat()})
    relay_on.enqueue("op-2", "freetime.accept", {"start_at": (NOW + timedelta(hours=5)).isoformat(), "title": "Read Rust book ch.3",
                                                 "minutes": 40, "why": "Learn Rust"}, minute=1)
    out = run_sync(relay_on)
    assert out["applied"][0]["result"]["status"] == "active"
    assert client.get("/v1/dashboard").json()["current"]["task_id"] == t["id"]
    filler = next(x for x in client.get("/v1/tasks").json() if x["title"] == "Read Rust book ch.3")
    assert filler["tier"] == 3 and filler["not_before"] >= (NOW + timedelta(hours=5)).isoformat()[:16]
    assert "tempus_free_time" in out["pushed"]


def test_phone_plans_by_chat_and_taps_task_options(client, tmp_path, relay_on, fake_llm):
    seed(tmp_path)
    base = {"reply": "", "ready": False, "kind": "task", "title": "", "why": "", "goal_slug": "", "days": [], "start": "",
            "minutes": 0, "deadline": "", "time_windows": "", "target": "", "until": ""}
    fake_llm["converse"] = {**base, "reply": "Sure. How long will it take?", "title": "Renew passport"}
    relay_on.enqueue("c-1", "chat.message", {"text": "I need to renew my passport"})
    run_sync(relay_on)
    chat = sorted(relay_on.tables["tempus_chat"].values(), key=lambda m: m["created_at"])
    assert [m["role"] for m in chat] == ["user", "assistant"] and chat[1]["content"].endswith("?")
    fake_llm["converse"] = {**base, "ready": True, "reply": "45 min this week, OK?", "title": "Renew passport", "minutes": 45}
    relay_on.enqueue("c-2", "chat.message", {"text": "45 minutes, any time this week"}, minute=1)
    run_sync(relay_on)
    card = next(m for m in relay_on.tables["tempus_chat"].values() if (m.get("card") or {}).get("kind") == "proposal")
    relay_on.enqueue("c-3", "chat.proposal", {"message_id": int(card["id"].split("-")[1]), "accept": True}, minute=2)
    out = run_sync(relay_on)
    assert [x["id"] for x in out["applied"]] == ["c-3"]
    task = next(t for t in relay_on.tables["tempus_tasks"].values() if t["title"] == "Renew passport")
    assert any("Scheduled “Renew passport”" in a["summary"] for a in relay_on.tables["tempus_ai_activity"].values())

    fake_llm["task_chat"] = {"reply": "Want to split it?", "intent": "note", "defer_until": "", "learned": [], "add_subtasks": [],
                             "options": [{"label": "Move to tomorrow", "detail": "", "kind": "defer", "minutes": 0, "until": "",
                                          "pause_reason": "lost_focus"}]}
    relay_on.enqueue("c-4", "task.comment", {"task_id": task["id"], "body": "can't today"}, minute=3)
    run_sync(relay_on)
    ai = next(c for c in relay_on.tables["tempus_comments"].values() if c["source"] == "ai" and c.get("options"))
    relay_on.enqueue("c-5", "task.option", {"task_id": task["id"], "comment_id": int(ai["id"].split("-")[1]), "key": "o1"}, minute=4)
    out = run_sync(relay_on)
    assert out["applied"][0]["result"]["summary"].startswith("Moved “Renew passport”")


def test_phone_day_review_reshapes_the_plan_and_the_day_summary_reaches_the_phone(client, tmp_path, relay_on):
    seed(tmp_path)
    client.post("/v1/tasks", json={"title": "Write report", "estimate_min": 120})
    run_sync(relay_on)
    day = relay_on.tables["tempus_sync_state"]["day"]["value"]
    assert day["focus_min"] > 0 and day["style"]["break_min"] == 10 and not day["reviewed_today"]
    relay_on.enqueue("r-1", "checkin", {"kind": "review", "rating": 2, "helpful": "no", "tags": ["too_much", "few_breaks"],
                                         "note": "", "energy": 2})
    out = run_sync(relay_on)
    assert out["applied"][0]["result"]["style"] == {**out["applied"][0]["result"]["style"], "break_min": 15, "focus_cap_min": 270}
    day = relay_on.tables["tempus_sync_state"]["day"]["value"]
    assert day["reviewed_today"] and day["style"]["break_min"] == 15


def test_phone_sets_a_fixed_time_with_a_reminder_and_moves_a_goal_slot(client, tmp_path, relay_on):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Dentist", "estimate_min": 30}).json()["task"]
    at = (NOW + timedelta(hours=5)).replace(minute=0)
    relay_on.enqueue("u-1", "task.update", {"task_id": t["id"], "not_before": at.isoformat(), "fixed": True,
                                             "importance": 5, "remind_min": 15, "alarm": True})
    relay_on.enqueue("u-2", "goal.update", {"goal_slug": "piano", "start": "6 am", "minutes": 40}, minute=1)
    run_sync(relay_on)
    row = relay_on.tables["tempus_tasks"][str(t["id"])]
    assert row["fixed"] and row["remind_min"] == 15 and row["alarm"]
    b = next(x for x in relay_on.tables["tempus_blocks"].values() if x["task_id"] == t["id"])
    assert b["start_at"][:16] == at.isoformat()[:16]
    assert relay_on.tables["tempus_goals"]["piano"]["slot"]["start"] == "06:00"


def test_phone_talks_to_the_same_assistant_and_can_undo(client, tmp_path, relay_on, fake_llm):
    seed(tmp_path)
    from tests.test_assistant import act, at, route

    fake_llm["agent_route"] = route("change", "new")
    fake_llm["agent"] = act("", [{"op": "create_task", "title": "Gym", "minutes": 60, "start_at": at(18)}], title="Evening gym")
    relay_on.enqueue("a-1", "assistant.message", {"client_key": "k1", "focus_kind": "general", "text": "gym at 6 pm for an hour"})
    out = run_sync(relay_on)
    sid = out["applied"][0]["result"]["session_id"]
    sess = relay_on.tables["tempus_chat_sessions"][str(sid)]
    assert sess["client_key"] == "k1" and sess["title"] == "Evening gym"
    msgs = sorted((m for m in relay_on.tables["tempus_chat"].values() if m["session_id"] == sid), key=lambda m: m["created_at"])
    done = msgs[-1]
    assert done["card"]["status"] == "applied" and "undo" not in done["card"]  # bookkeeping stays on the PC
    assert any(b["title"] == "Gym" for b in blocks(client))

    relay_on.enqueue("a-2", "assistant.undo", {"client_key": "k1", "message_id": int(done["id"].split("-")[1])}, minute=1)
    run_sync(relay_on)
    assert not any(b["title"] == "Gym" for b in blocks(client))

    fake_llm["agent"] = act("", [{"op": "create_task", "title": "Read", "minutes": 30, "start_at": at(20)}])
    relay_on.enqueue("a-3", "assistant.message", {"session_id": sid, "text": "reading at 8", "mode": "ask"}, minute=2)
    run_sync(relay_on)
    assert relay_on.tables["tempus_chat_sessions"][str(sid)]["pending"] == 1
    relay_on.enqueue("a-4", "assistant.apply", {"session_id": sid}, minute=3)
    run_sync(relay_on)
    assert any(b["title"] == "Read" for b in blocks(client))


def test_phone_assistant_waits_while_the_model_is_off(client, tmp_path, relay_on, monkeypatch):
    seed(tmp_path)
    from tempus import llm

    def off(*a, **k):
        raise llm.LlmUnavailable("off")

    monkeypatch.setattr(llm, "complete_json", off)
    relay_on.enqueue("a-1", "assistant.message", {"client_key": "k2", "text": "plan my day"})
    out = run_sync(relay_on)
    assert out["deferred"] and relay_on.tables["tempus_mobile_outbox"]["a-1"]["status"] == "pending"  # tried again later


def test_coming_back_online_settles_what_happened_and_replans(client, tmp_path, relay_on, monkeypatch):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Report", "estimate_min": 120, "max_block_min": 60}).json()["task"]
    first, second = sorted((b for b in blocks(client) if b["task_id"] == t["id"]), key=lambda b: b["start_at"])[:2]
    run_sync(relay_on)
    # the PC is off; the phone records the first block as done (with its real times)
    relay_on.enqueue("p-1", "block.start", {"block_id": first["id"], "at": first["start_at"]})
    relay_on.enqueue("p-2", "task.session", {"task_id": t["id"], "block_id": first["id"], "started_at": first["start_at"],
                                             "ended_at": first["end_at"], "planned_min": 60, "finished": False,
                                             "difficulty": "balanced"}, minute=1)
    from tempus.services import catchup, planner

    planner.clock = lambda: NOW + timedelta(days=1, hours=1)  # back a day later
    monkeypatch.setenv("TEMPUS_CATCHUP", "on")
    import tempus.services.live as live

    monkeypatch.setattr(live, "sync_now", lambda: run_sync(relay_on))
    out = catchup.run()
    assert out["away"] and out["done"] >= 1
    acts = client.get("/v1/ai/activity").json()
    assert any(a["summary"].startswith("While your PC was off") for a in acts)
    assert relay_on.tables["tempus_mobile_outbox"]["p-2"]["status"] == "applied"


def test_pc_tells_the_phone_how_it_listens(client, tmp_path, relay_on):
    seed(tmp_path)
    run_sync(relay_on)
    assert relay_on.tables["tempus_sync_state"]["pc"]["value"]["listening"] in ("off", "watching", "realtime")


def test_phone_logs_expenses_and_gets_an_economists_note(client, tmp_path, relay_on):
    seed(tmp_path)
    from datetime import date
    from decimal import Decimal

    from tempus.db import SessionLocal
    from tempus.models import Goal, Transaction

    with SessionLocal() as s:  # three months of history: salary in, some shopping out, a laptop goal
        for m in (9, 10, 11):
            s.add(Transaction(occurred_on=date(2026, m, 1), amount=Decimal("50000"), direction="income", category="salary"))
            s.add(Transaction(occurred_on=date(2026, m, 10), amount=Decimal("4000"), direction="expense", category="shopping"))
            s.add(Transaction(occurred_on=date(2026, m, 12), amount=Decimal("30000"), direction="expense", category="rent", necessity="essential"))
        s.add(Goal(slug="laptop", title="New laptop", kind="finance", target_amount=Decimal("120000"), target_date=date(2027, 12, 1)))
        s.commit()
    relay_on.enqueue("m-1", "money.add", {"amount": 2500, "category": "Shopping", "note": "shoes", "occurred_on": "2026-12-08", "client_id": "c1"})
    relay_on.enqueue("m-2", "money.add", {"amount": 2500, "category": "Shopping", "note": "shoes", "client_id": "c1"}, minute=1)  # sent twice
    out = run_sync(relay_on)
    advice = out["applied"][0]["result"]["advice"]
    assert advice.startswith("2,500 on shopping; 2,500 this month") and "weeks sooner" in advice and "“New laptop”" in advice
    assert out["applied"][1]["result"]["duplicate"] is True
    tx = [r for r in relay_on.tables["tempus_money"].values() if r["category"] == "shopping" and r["occurred_on"] == "2026-12-08"]
    assert len(tx) == 1 and tx[0]["note"] == "shoes"  # the de-duplication tag stays on the PC
    money = relay_on.tables["tempus_sync_state"]["money"]["value"]
    assert money["month"]["spend"] == 2500 and any(i["kind"] == "goal" for i in money["insights"])
    assert any(a["kind"] == "advised" and "shopping" in a["summary"] for a in client.get("/v1/ai/activity").json())
    relay_on.enqueue("m-3", "money.delete", {"id": tx[0]["id"]}, minute=2)
    run_sync(relay_on)
    assert not any(r["occurred_on"] == "2026-12-08" for r in relay_on.tables["tempus_money"].values())



def test_a_supabase_project_behind_this_pc_still_gets_everything_else(client, tmp_path, relay_on, monkeypatch):
    """Migrations not pushed yet: a missing column is left out, a missing table is skipped, and the sync
    still reaches the phone, which is told what's behind."""
    seed(tmp_path)
    import httpx

    from tempus import relay

    client.post("/v1/tasks", json={"title": "Report", "estimate_min": 60})
    calls = {"n": 0}

    class Resp:
        def __init__(self, code, text=""):
            self.status_code, self.text = code, text
            self.request = httpx.Request("POST", "https://x/rest/v1/t")

    class Http:
        def post(self, path, params=None, json=None, headers=None):
            calls["n"] += 1
            if path == "/tempus_money":
                return Resp(404, '{"code":"PGRST205","message":"Could not find the table public.tempus_money"}')
            if path == "/tempus_tasks" and any("ai" in r for r in json):
                return Resp(400, '{"code":"PGRST204","message":"Could not find the \'ai\' column of \'tempus_tasks\' in the schema cache"}')
            relay_on.upsert(path.strip("/"), json, params["on_conflict"])
            return Resp(201)

        def delete(self, path, params=None):
            if path == "/tempus_money":
                return Resp(404, '{"code":"PGRST205","message":"Could not find the table public.tempus_money"}')
            return Resp(204)

        def get(self, path, params=None):
            class J(Resp):
                def json(self):
                    return []
            return J(200)

        def patch(self, *a, **k):
            return Resp(204)

    rest = relay.Rest.__new__(relay.Rest)
    rest.http, rest.warnings = Http(), []
    out = run_sync(rest)
    assert any("tempus_tasks is missing ai" in w for w in out["warnings"]) and any("tempus_money" in w for w in out["warnings"])
    assert any(t["title"] == "Report" for t in relay_on.tables["tempus_tasks"].values())  # tasks still arrived
    assert relay_on.tables["tempus_sync_state"]["pc"]["value"]["schema_behind"]


def test_relay_check_names_the_broken_link(client, tmp_path, relay_on, monkeypatch):
    seed(tmp_path)
    from tempus import relaycheck

    assert client.get("/v1/relay/check").json()["steps"][0] == {"name": "Relay configured", "ok": True, "detail": "", "fix": ""}
    monkeypatch.setattr("tempus.config.settings", lambda: type("S", (), {"supabase_url": None, "supabase_service_key": None})())
    import tempus.relay as relay

    monkeypatch.setattr(relay, "enabled", lambda: False)
    out = relaycheck.run()
    assert out["ok"] is False and out["steps"][0]["fix"] == "Run: tempus supabase setup"



def test_a_pause_from_the_notification_and_a_broken_op_never_stop_the_sync(client, tmp_path, relay_on, monkeypatch):
    """The notification pauses with reason "break"; and any op that fails in an unexpected way is rejected
    on its own while the ops after it (e.g. the chat message) still go through."""
    seed(tmp_path)
    from tempus import relay

    tid = client.post("/v1/tasks", json={"title": "Report", "estimate_min": 60}).json()["task"]["id"]
    relay_on.enqueue("p1", "task.pause", {"task_id": tid, "reason": "break", "note": "paused from the notification"}, 1)
    relay_on.enqueue("p2", "task.pause", {"task_id": tid, "reason": "something-new"}, 2)
    real = relay.apply_op

    def boom(s, op, p, now, op_id=None):
        if p.get("boom"):
            raise RuntimeError("unexpected")
        return real(s, op, p, now, op_id)

    monkeypatch.setattr(relay, "apply_op", boom)
    relay_on.enqueue("b1", "task.pause", {"task_id": tid, "boom": True}, 3)
    relay_on.enqueue("p3", "task.pause", {"task_id": tid, "reason": "sleepy"}, 4)
    out = run_sync(relay_on)
    assert [a["op"] for a in out["applied"]] == ["task.pause"] * 3
    assert len(out["rejected"]) == 1 and "RuntimeError" in out["rejected"][0]["result"]["error"]


def test_chats_link_to_their_goal_and_the_phone_can_delete_one(client, tmp_path, relay_on):
    seed(tmp_path)
    client.post("/v1/goals", json={"slug": "fit", "title": "Get fit", "why": "energy"})
    gid = next(g["id"] for g in client.get("/v1/goals").json() if g["slug"] == "fit")
    goal_chat = client.post("/v1/chat/sessions", json={"focus_kind": "goal", "focus_id": gid}).json()
    side = client.post("/v1/chat/sessions", json={"focus_kind": "general"}).json()
    assert goal_chat["focus_slug"] == "fit" and side["focus_slug"] is None
    run_sync(relay_on)
    assert relay_on.tables["tempus_chat_sessions"][str(goal_chat["id"])]["focus_slug"] == "fit"
    relay_on.enqueue("d-1", "assistant.delete", {"session_id": side["id"]})
    relay_on.enqueue("d-2", "assistant.delete", {"session_id": side["id"]}, minute=1)  # twice: still fine
    out = run_sync(relay_on)
    assert not out["rejected"] and str(side["id"]) not in relay_on.tables["tempus_chat_sessions"]
    assert client.get(f"/v1/chat/sessions/{side['id']}").status_code == 404



def test_a_fresh_start_with_no_data_syncs(client, tmp_path, relay_on, monkeypatch):
    """After tempus reset there are no tasks and no nudge: the sync still goes through (no NULL values)."""
    seed(tmp_path)
    from tempus.services import detectors

    monkeypatch.setattr(detectors, "current", lambda s: None)
    out = run_sync(relay_on)
    assert out["enabled"] and relay_on.tables["tempus_sync_state"]["nudge"]["value"] == {}



def test_sync_history_older_than_a_week_is_deleted_but_waiting_actions_stay(client, tmp_path, relay_on):
    seed(tmp_path)
    tid = client.post("/v1/tasks", json={"title": "Report", "estimate_min": 60}).json()["task"]["id"]
    relay_on.enqueue("old-done", "task.comment", {"task_id": tid, "text": "x"}, minute=-60 * 24 * 9)
    out = run_sync(relay_on)
    assert [x["id"] for x in out["applied"] + out["rejected"]] == ["old-done"]  # handled first, then its history row goes
    assert "old-done" not in relay_on.tables["tempus_mobile_outbox"]
    relay_on.tables["tempus_mobile_outbox"]["old-waiting"] = {
        "id": "old-waiting", "op": "task.comment", "payload": {}, "status": "pending",
        "created_at": (NOW - timedelta(days=9)).isoformat()}
    from tempus import relay

    from tempus.db import SessionLocal

    with SessionLocal() as s:
        relay.prune_history(s, relay_on, NOW)
        s.commit()
    assert "old-waiting" in relay_on.tables["tempus_mobile_outbox"]


def test_phone_password_is_reset_from_the_pc(relay_on, monkeypatch):
    """tempus phone password: the one phone login gets a new password; an unknown email is created and allowed."""
    import json as _json

    import httpx

    from tempus import relay

    users = [{"id": "u1", "email": "me@example.com"}, {"id": "u2", "email": "other@example.com"}]
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append((req.method, req.url.path, _json.loads(req.content) if req.content else None))
        if req.method == "GET":
            return httpx.Response(200, json={"users": users if req.url.params["page"] == "1" else []})
        if req.method == "POST":
            return httpx.Response(200, json={"id": "u3", "email": "new@example.com"})
        return httpx.Response(200, json={})

    monkeypatch.setattr(relay, "Rest", lambda: relay_on)
    monkeypatch.setattr(relay, "_auth", lambda rest: httpx.Client(base_url="https://x/auth/v1", transport=httpx.MockTransport(handler)))
    relay_on.upsert("tempus_owner", [{"user_id": "u1"}], "user_id")
    assert relay.phone_logins() == ["me@example.com"]
    assert relay.set_phone_password("long-enough-1") == "me@example.com"
    assert ("PUT", "/auth/v1/admin/users/u1", {"password": "long-enough-1", "email_confirm": True, "ban_duration": "none"}) in calls
    assert relay.set_phone_password("long-enough-2", "new@example.com") == "new@example.com"
    assert "u3" in relay_on.tables["tempus_owner"]
    with pytest.raises(relay.RelayError):
        relay.set_phone_password("short")


def test_not_ready_from_the_phone_tells_the_model_why(client, tmp_path, relay_on, fake_llm):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Tax forms", "estimate_min": 60}).json()["task"]
    b = next(x for x in client.get("/v1/schedule").json() if x["task_id"] == t["id"])
    fake_llm["task_chat"] = {"reply": "Fair. Tomorrow morning when you're fresh?", "intent": "defer", "defer_until": "",
                             "learned": [], "add_subtasks": [], "options": []}
    relay_on.enqueue("op-skip", "block.skip", {"block_id": b["id"], "task_id": t["id"], "reason": "tired", "note": "slept 4h"})
    out = run_sync(relay_on)
    assert [a["op"] for a in out["applied"]] == ["block.skip"]
    d = client.get(f"/v1/tasks/{t['id']}/detail").json()
    bodies = [c["body"] for c in d["comments"]]
    assert any("Too tired" in x and "slept 4h" in x for x in bodies) and bodies[-1].startswith("Fair.")  # it answered
    assert d["comments"][-1]["change_set"]["status"] == "proposed"  # and proposed a better time
    from tempus.db import SessionLocal
    from tempus.models import Block, PauseLog

    with SessionLocal() as s:
        assert s.get(Block, b["id"]).status in ("missed", "superseded")
        assert s.query(PauseLog).filter_by(task_id=t["id"]).one().reason == "sleepy"  # the insights read it


def test_tempus_asks_why_a_planned_task_did_not_happen(client, tmp_path):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Call the bank", "estimate_min": 30}).json()["task"]
    b = next(x for x in client.get("/v1/schedule").json() if x["task_id"] == t["id"])
    from tempus.db import SessionLocal
    from tempus.services import whys

    with SessionLocal() as s:
        later = datetime.fromisoformat(b["end_at"]) + timedelta(minutes=30)
        n = whys.ask_missed(s, later)
        assert n.kind == "why" and n.task_id == t["id"] and "Call the bank" in n.message
        s.add(n)
        s.commit()
        assert whys.ask_missed(s, later) is None  # asked once per block
    d = client.get(f"/v1/tasks/{t['id']}/detail").json()
    assert d["comments"][-1]["source"] == "ai" and "What happened?" in d["comments"][-1]["body"]
    # answering on the PC closes the question and keeps the reason
    r = client.post(f"/v1/blocks/{b['id']}/skip", json={"reason": "busy", "note": "boss called"}).json()
    assert r["reason"] == "busy"
