"""Supabase relay against an in-memory fake of the PostgREST tables (no network)."""
from __future__ import annotations

from datetime import timedelta

import pytest

from tests.conftest import NOW
from tests.test_api_flow import blocks, seed


class FakeRest:
    def __init__(self):
        self.tables: dict[str, dict] = {}

    def select(self, table, **params):
        rows = list(self.tables.get(table, {}).values())
        if params.get("status") == "eq.pending":
            rows = [r for r in rows if r["status"] == "pending"]
        return sorted(rows, key=lambda r: r["created_at"])

    def upsert(self, table, rows, key):
        t = self.tables.setdefault(table, {})
        for r in rows:
            t[str(r[key])] = {**t.get(str(r[key]), {}), **r}

    def update(self, table, match, values):
        key = match["id"].removeprefix("eq.")
        self.tables[table][key].update(values)

    def delete_except(self, table, key, keep, **extra):
        keep = {str(k) for k in keep}
        self.tables[table] = {k: v for k, v in self.tables.get(table, {}).items() if k in keep}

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


def test_push_mirrors_plan_and_marks_pc_state(client, tmp_path, relay_on):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Write report", "estimate_min": 60, "time_windows": "Mon-Fri 9-17"}).json()
    out = run_sync(relay_on, pc_state="offline")
    assert out["pushed"]["tempus_tasks"] == 1 and out["pushed"]["tempus_blocks"] > 0
    task = relay_on.tables["tempus_tasks"][str(t["task"]["id"])]
    assert task["time_windows_text"] == "Mon-Fri 09:00-17:00"
    assert relay_on.tables["tempus_sync_state"]["pc"]["value"]["state"] == "offline"
    assert {r["kind"] for r in relay_on.tables["tempus_blocks"].values()} >= {"task", "goal", "routine"}


def test_phone_ops_apply_once_then_replan_and_ack(client, tmp_path, relay_on, fake_llm):
    seed(tmp_path)
    a = client.post("/v1/tasks", json={"title": "Read paper", "estimate_min": 60}).json()["task"]
    b = client.post("/v1/tasks", json={"title": "Email landlord", "estimate_min": 15}).json()["task"]
    fake_llm["relay_comment"] = {"intent": "defer", "defer_until": "", "reason": "said later"}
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
    landlord = next(t for t in client.get("/v1/tasks").json() if t["title"] == "Email landlord")
    assert landlord["not_before"] and landlord["not_before"] >= (NOW + timedelta(days=1)).date().isoformat()
    assert all(x["task_id"] != b["id"] or x["start_at"] >= (NOW + timedelta(days=1)).date().isoformat()
               for x in blocks(client, 0))
    assert any(r["title"] == "Trek" for r in relay_on.tables["tempus_pending_strategies"].values())
    assert any(c["intent"] == "defer" for c in relay_on.tables["tempus_comments"].values())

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
