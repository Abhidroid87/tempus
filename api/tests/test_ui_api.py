"""Dashboard API: one-call state, verification that never persists, chat routing, Actual lane."""
from __future__ import annotations

from datetime import timedelta

import httpx

from tests.conftest import NOW
from tests.test_api_flow import blocks, seed


def test_dashboard_shows_focus_progress_and_odds(client, tmp_path):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Write report", "estimate_min": 60, "goal_slug": "piano",
                                       "why": "Ships the client deliverable"}).json()["task"]
    blk = next(b for b in blocks(client) if b["task_id"] == t["id"])
    client.post(f"/v1/blocks/{blk['id']}/start")
    d = client.get("/v1/dashboard").json()
    assert d["current"]["title"] == "Write report" and d["current"]["kind"] == "task"
    assert d["focus"]["why"] == "Ships the client deliverable" and d["focus"]["goal"]["slug"] == "piano"
    assert d["today"]["planned_min"] >= 60 and d["goals"][0]["odds"]["n"] == 0
    assert d["next"] and all(b["start_at"] > d["now"] for b in d["next"])


def test_verify_previews_impact_without_saving(client, tmp_path):
    seed(tmp_path)
    client.post("/v1/tasks", json={"title": "A", "estimate_min": 60})
    before = client.get("/v1/tasks").json()
    r = client.post("/v1/verify/task", json={"ai": False, "draft": {
        "title": "Urgent fix", "estimate_min": 30, "tier": 1, "deadline": (NOW + timedelta(hours=3)).isoformat()}}).json()
    assert r["lockable"] and r["starts_at"]
    assert any(g["draft"] and g["title"] == "Urgent fix" for g in r["ghost"])
    assert {c["code"] for c in r["checks"]} >= {"no_goal"}
    assert client.get("/v1/tasks").json() == before  # nothing persisted


def test_verify_blocks_impossible_and_conflicting_entries(client, tmp_path):
    seed(tmp_path)
    past = client.post("/v1/verify/task", json={"ai": False, "draft": {
        "title": "Too late", "estimate_min": 30, "tier": 1, "deadline": (NOW - timedelta(hours=1)).isoformat()}}).json()
    assert not past["lockable"] and past["checks"][0]["code"] == "deadline_past"
    tight = client.post("/v1/verify/task", json={"ai": False, "draft": {
        "title": "Huge", "estimate_min": 300, "tier": 1, "deadline": (NOW + timedelta(hours=2)).isoformat()}}).json()
    assert not tight["lockable"] and "deadline_impossible" in {c["code"] for c in tight["checks"]}


def test_verify_edit_shows_domino_and_rolls_back(client, tmp_path):
    seed(tmp_path)
    a = client.post("/v1/tasks", json={"title": "A", "estimate_min": 60}).json()["task"]
    client.post("/v1/tasks", json={"title": "B", "estimate_min": 60})
    r = client.post("/v1/verify/task", json={"ai": False, "task_id": a["id"], "patch": {"estimate_min": 180,
                                                                                       "remaining_min": 180}}).json()
    assert r["lockable"]
    assert client.get(f"/v1/tasks/{a['id']}/detail").json()["estimate_min"] == 60


def test_alignment_suggests_a_goal(client, tmp_path, fake_llm):
    seed(tmp_path)
    fake_llm["verify_alignment"] = {"goal": "piano", "fit": "strong", "reason": "practice"}
    r = client.post("/v1/verify/task", json={"draft": {"title": "Hanon exercises", "estimate_min": 20}}).json()
    assert r["alignment"]["goal"] == "piano"
    assert any("Suggested: piano" in c["message"] for c in r["checks"])


def test_comments_and_task_detail(client, tmp_path):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Draft essay", "estimate_min": 45}).json()["task"]
    d = client.post(f"/v1/tasks/{t['id']}/comments", json={"body": "Outline first"}).json()
    assert d["comments"][0]["body"] == "Outline first" and d["upcoming"]
    p = client.patch(f"/v1/tasks/{t['id']}", json={"checklist": [{"id": "1", "title": "Outline", "done": True}]}).json()
    assert p["plan"] is None and p["task"]["checklist"][0]["done"] is True  # checklist edits never replan


def test_chat_routes_task_and_plan(client, tmp_path, fake_llm):
    seed(tmp_path)
    base = {"title": "", "estimate_min": 0, "deadline": "", "hard_deadline": False, "cognitive_demand": "free_time",
            "time_windows": "", "goal": "", "answer": ""}
    fake_llm["chat_route"] = {**base, "intent": "task", "title": "Call bank", "estimate_min": 15}
    fake_llm["verify_alignment"] = {"goal": "", "fit": "none", "reason": "errand"}
    r = client.post("/v1/chat", json={"message": "remind me to call the bank, 15 min"}).json()
    card = r[0]["card"]
    assert card["kind"] == "task_verification" and card["draft"]["title"] == "Call bank"
    assert card["verification"]["lockable"]
    assert client.get("/v1/tasks").json() == []  # still only a draft

    fake_llm["chat_route"] = {**base, "intent": "plan", "title": "Learn Rust"}
    fake_llm["strategy_extract"] = {"title": "Learn Rust", "summary": "s", "why": "w", "questions": [],
                                    "tasks": [{"title": "Read the book", "estimate_min": 60,
                                               "cognitive_demand": "fresh_mind", "depends_on": [], "why": ""}],
                                    "time_windows": []}
    r = client.post("/v1/chat", json={"message": "I want to learn Rust this month"}).json()
    assert r[0]["card"]["kind"] == "strategy" and r[0]["card"]["waiting_for"]["kind"] == "questions"
    history = client.get("/v1/chat").json()
    assert [m["role"] for m in history] == ["user", "assistant", "user", "assistant"]


def test_actual_lane_merges_and_handles_missing_activitywatch(client, monkeypatch):
    from tempus.services import activity

    def fake_post(url, json, headers, timeout):
        assert url.endswith("/api/0/query/") and headers["Host"] == "localhost:5600"
        ev = lambda t, d, app: {"timestamp": t, "duration": d, "data": {"app": app, "title": app + " doc"}}  # noqa: E731
        body = [{"window": [ev("2026-12-08T03:30:00+00:00", 600, "code"), ev("2026-12-08T03:40:20+00:00", 300, "code"),
                            ev("2026-12-08T03:46:00+00:00", 20, "firefox")],
                 "afk": [{"timestamp": "2026-12-08T05:00:00+00:00", "duration": 900, "data": {"status": "afk"}}]}]
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))

    monkeypatch.setattr(activity.httpx, "post", fake_post)
    r = client.get("/v1/activity/day").json()
    assert r["available"] and len(r["events"]) == 1 and r["events"][0]["app"] == "code"  # merged, blip dropped
    assert len(r["afk"]) == 1

    monkeypatch.setattr(activity.httpx, "post", lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("no")))
    r = client.get("/v1/activity/day").json()
    assert r["available"] is False and r["events"] == []
