"""Milestone 2: finance odds, transaction verification, analytics, drift, graph, shutdown review."""
from __future__ import annotations

from datetime import date, timedelta

from tests.conftest import NOW
from tests.test_api_flow import blocks, seed


def add_tx(client, day: date, amount: float, direction="expense", category="food", necessity="useful", goal=None):
    r = client.post("/v1/finance/transactions", json={"occurred_on": day.isoformat(), "amount": amount, "direction": direction,
                                                      "category": category, "necessity": necessity, "goal_slug": goal})
    assert r.status_code == 200, r.text


def months_back(n: int) -> date:
    y, m = NOW.year, NOW.month - n
    while m <= 0:
        y, m = y - 1, m + 12
    return date(y, m, 10)


def history(client, months=6, income=60000, spend=45000, waste=5000):
    for i in range(1, months + 1):
        d = months_back(i)
        add_tx(client, d, income, "income", "salary")
        add_tx(client, d, spend - waste, category="rent", necessity="essential")
        add_tx(client, d, waste, category="delivery", necessity="waste")


def test_finance_odds_need_history_and_respond_to_cuts(client, tmp_path):
    seed(tmp_path)
    client.post("/v1/finance/goals", json={"slug": "emergency", "title": "Emergency fund", "target_amount": 150000,
                                           "target_date": (NOW + timedelta(days=270)).date().isoformat(), "saved_amount": 40000})
    g = client.get("/v1/finance/goals").json()[0]
    assert g["enough_data"] is False and g["p_hit"] is None  # no fake certainty without data

    history(client)
    g = client.get("/v1/finance/goals", params={"cut": 5000}).json()[0]
    assert g["enough_data"] and g["history_months"] == 6 and g["months_left"] == 9
    assert g["monthly_net_mean"] == 15000 and g["waste_monthly_avg"] == 5000
    # 40k + 9 x 15k = 175k >= 150k with zero variance -> certain; the cut can only help
    assert g["p_hit"] == 1.0 and g["p_hit_with_cut"] == 1.0
    assert len(g["fan"]) == 9 and g["fan"][-1]["p50"] == 175000


def test_finance_odds_reflect_variance(client, tmp_path):
    seed(tmp_path)
    client.post("/v1/finance/goals", json={"slug": "laptop", "title": "New laptop", "target_amount": 90000,
                                           "target_date": (NOW + timedelta(days=95)).date().isoformat(), "saved_amount": 30000})
    for i, net in enumerate([30000, -5000, 25000, 0, 20000, 10000], start=1):
        add_tx(client, months_back(i), 50000, "income", "salary")
        add_tx(client, months_back(i), 50000 - net, category="living", necessity="essential")
    g = client.get("/v1/finance/goals", params={"cut": 10000}).json()[0]
    assert 0.0 < g["p_hit"] < 1.0
    assert g["p_hit_with_cut"] > g["p_hit"]
    assert g["fan"][-1]["p10"] < g["fan"][-1]["p50"] < g["fan"][-1]["p90"]


def test_transaction_verification_flags_duplicates_and_goal_impact(client, tmp_path):
    seed(tmp_path)
    client.post("/v1/finance/goals", json={"slug": "trip", "title": "Goa trip", "target_amount": 60000,
                                           "target_date": (NOW + timedelta(days=60)).date().isoformat(), "saved_amount": 20000})
    for i, net in enumerate([25000, 15000, 20000], start=1):
        add_tx(client, months_back(i), 40000, "income", "salary")
        add_tx(client, months_back(i), 40000 - net, category="living", necessity="essential")
    today = NOW.date().isoformat()
    add_tx(client, NOW.date(), 799, category="delivery", necessity="waste")
    v = client.post("/v1/verify/transaction", json={"occurred_on": today, "amount": 799, "category": "delivery",
                                                    "necessity": "waste"}).json()
    codes = {c["code"] for c in v["checks"]}
    assert "duplicate" in codes and "waste" in codes
    big = client.post("/v1/verify/transaction", json={"occurred_on": today, "amount": 30000, "category": "gadgets",
                                                      "necessity": "waste"}).json()
    impact = [c for c in big["checks"] if c["code"] == "goal_impact"]
    assert impact and "Goa trip" in impact[0]["message"]


def test_finance_summary_splits_spending(client, tmp_path):
    seed(tmp_path)
    today = NOW.date()
    add_tx(client, today, 50000, "income", "salary")
    add_tx(client, today, 20000, category="rent", necessity="essential")
    add_tx(client, today, 1500, category="delivery", necessity="waste")
    s = client.get("/v1/finance/summary").json()
    assert s["income"] == 50000 and s["spend"] == 21500 and s["by_necessity"]["waste"] == 1500
    assert list(s["by_category"]) == ["rent", "delivery"] and len(s["transactions"]) == 3
    tid = s["transactions"][0]["id"]
    assert client.delete(f"/v1/finance/transactions/{tid}").status_code == 200


def test_patterns_and_odds_trend(client, tmp_path):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Deep work", "estimate_min": 60}).json()["task"]
    blk = next(b for b in blocks(client) if b["task_id"] == t["id"])
    client.post(f"/v1/blocks/{blk['id']}/start")
    from tempus.services import planner

    planner.clock = lambda: NOW + timedelta(minutes=25)
    client.post(f"/v1/blocks/{blk['id']}/pause", json={"resume_mode": "immediate", "reason": "sleepy"})
    p = client.get("/v1/analytics/patterns").json()
    assert sum(sum(r) for r in p["pause_heatmap"]["sleepy"]) == 1
    trend = client.get("/v1/analytics/odds-trend", params={"weeks": 4}).json()
    assert trend[0]["slug"] == "piano" and len(trend[0]["points"]) == 4


def test_daily_analytics_and_drift_use_activitywatch(client, tmp_path, monkeypatch):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Write report", "estimate_min": 60}).json()["task"]
    blk = next(b for b in blocks(client) if b["task_id"] == t["id"])
    client.post(f"/v1/blocks/{blk['id']}/start")
    from tempus.services import activity, planner

    start = NOW
    fake = {"available": True, "afk": [], "events": [
        {"start_at": start.isoformat(), "end_at": (start + timedelta(minutes=20)).isoformat(), "app": "code", "title": "report"},
        {"start_at": (start + timedelta(minutes=20)).isoformat(), "end_at": (start + timedelta(minutes=35)).isoformat(),
         "app": "firefox", "title": "YouTube - funny cats"}]}
    monkeypatch.setattr(activity, "day", lambda d: fake if d == NOW.date() else {"available": True, "events": [], "afk": []})
    planner.clock = lambda: NOW + timedelta(minutes=40)
    d = client.get("/v1/activity/drift").json()
    assert d["drift_min"] == 15 and d["nudge"] and d["top_app"] == "firefox"
    a = client.get("/v1/analytics/daily", params={"days": 3}).json()
    assert a["days"][-1]["pc_active_min"] == 35 and a["days"][-1]["distracted_min"] == 15
    assert a["top_apps"][0]["app"] == "code"


def test_knowledge_graph_links_tasks_goals_friction(client, tmp_path):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Scales", "estimate_min": 30, "goal_slug": "piano"}).json()["task"]
    blk = next(b for b in blocks(client) if b["task_id"] == t["id"])
    client.post(f"/v1/blocks/{blk['id']}/start")
    client.post(f"/v1/blocks/{blk['id']}/pause", json={"resume_mode": "later", "reason": "lost_focus"})
    g = client.get("/v1/graph").json()
    ids = {n["id"] for n in g["nodes"]}
    assert {"goal:piano", f"task:{t['id']}", "friction:lost_focus"} <= ids
    pairs = {(e["from"], e["to"]) for e in g["edges"]}
    assert (f"task:{t['id']}", "goal:piano") in pairs and (f"task:{t['id']}", "friction:lost_focus") in pairs
    assert next(n for n in g["nodes"] if n["id"] == "goal:piano")["path"] == "Goals/piano/piano"


def test_end_of_day_review_writes_journal_and_plans_tomorrow(client, tmp_path):
    seed(tmp_path)
    client.post("/v1/tasks", json={"title": "Plan Q1", "estimate_min": 60})
    day = client.get("/v1/review/day").json()
    assert day["planned_min"] >= 60 and day["goals"][0]["slug"] == "piano"
    r = client.post("/v1/review/shutdown", json={"rating": 4, "energy": 3, "use_llm": False, "journals": [
        {"slug": "piano", "did_today": "Hanon 1-3", "next_ideas": "Try 4"}]}).json()
    assert "tomorrow" in r
    j = client.get(f"/v1/goals/piano/journal/{NOW.date().isoformat()}").json()
    assert j["did_today"] == "Hanon 1-3"


def test_planning_on_a_free_day_proposes_filling_the_rest_from_profile_and_backlog(client, tmp_path, fake_llm):
    seed(tmp_path)
    fake_llm["profile_summary"] = {
        "identity": "You are a developer.", "current_focus": ["job"], "work_style": "deep_focus", "preferred_block_min": 50,
        "aspirations": [{"title": "Learn Rust", "why": "systems programming career"}],
        "peak_hours": "09:00-12:00", "low_hours": "after 16:00", "pitfalls": ["phone", "YouTube"],
        "availability": [{"days": ["mon", "tue", "wed", "thu", "fri"], "start": "09:00", "end": "17:00"}]}
    client.put("/v1/profile", json={"answers": {"doing": "dev"}})
    client.put("/v1/day/style", json={"focus_cap_min": 600})  # a long-day target, so the fill isn't capped here
    client.put(f"/v1/goals/piano/journal/{NOW.date().isoformat()}", json={"did_today": "scales", "next_ideas": "Hanon 4 at 80 bpm"})
    backlog = client.post("/v1/tasks", params={"replan_now": "false"},
                          json={"title": "Refactor billing module", "estimate_min": 90, "cognitive_demand": "fresh_mind"}).json()["task"]

    r = client.post("/v1/tasks", params={"propose_fill": "true"}, json={"title": "Write client report", "estimate_min": 60}).json()
    fill = r["day_fill"]
    assert fill["free_min"] >= 240, fill  # 09:00-17:00 minus lunch and the report: most of the day is free
    sources = {i["source"] for i in fill["items"]}
    assert {"journal", "profile"} <= sources
    # the backlog task was placed into today by the same replan; the proposal fills what's left around it
    assert any(b["task_id"] == backlog["id"] for b in blocks(client))
    assert fill["fill_min"] >= fill["free_min"] * 0.5        # actually fills the day...
    assert fill["fill_min"] <= fill["free_min"] * 0.8 + 50   # ...but keeps real rest
    assert any("phone" in reason for reason in fill["reasons"])  # explains it against your derailers
    client.put("/v1/day/style", json={"focus_cap_min": 180})  # a lighter target (e.g. after "too much" reviews)...
    light = client.post("/v1/day-fill/propose").json()
    planned = client.get("/v1/day/plan").json()["focus_min"]
    assert light["fill_min"] <= max(0, 180 - planned) + 5  # ...fills only up to it
    client.put("/v1/day/style", json={"focus_cap_min": 600})
    late_fresh = [i for i in fill["items"] if i["fresh_mind"] and i["start_at"][11:13] >= "16"]
    assert not late_fresh  # fresh-mind work kept out of low-energy hours (after 16:00)
    assert all(i["planned_start"] for i in fill["items"])  # each item has a real slot (solver dry-run)
    assert len(client.get("/v1/tasks").json()) == 2  # proposal only: nothing new was created
    unplaced = client.post("/v1/tasks", params={"replan_now": "false"}, json={"title": "Read paper", "estimate_min": 40}).json()["task"]
    again = client.post("/v1/day-fill/propose").json()
    assert any(i.get("task_id") == unplaced["id"] and i["source"] == "backlog" for i in again["items"])  # unplaced work comes first

    items = [i for i in again["items"] if i.get("task_id") != unplaced["id"]]
    done = client.post("/v1/day-fill/confirm", json={"items": [*items[:-1], {**items[-1], "accepted": False}]}).json()
    assert done["locked"] == len(items) - 1
    tasks = client.get("/v1/tasks").json()
    fillers = [t for t in tasks if t["source"] == "ai"]
    assert fillers and all(t["tier"] == 3 for t in fillers)  # never pushes real work
    today = [b for b in blocks(client) if b["task_id"]]
    assert {b["task_id"] for b in today} >= {t["id"] for t in fillers}  # they landed today


def test_strategy_lock_includes_a_day_fill_proposal(client, tmp_path, fake_llm):
    seed(tmp_path)
    fake_llm["strategy_extract"] = {"title": "Essay", "summary": "s", "why": "w", "questions": [], "time_windows": [],
                                    "tasks": [{"title": "Outline", "estimate_min": 30, "cognitive_demand": "free_time", "depends_on": [], "why": ""}]}
    client.put(f"/v1/goals/piano/journal/{NOW.date().isoformat()}", json={"did_today": "x", "next_ideas": "Hanon 5"})
    sid = client.post("/v1/strategies", json={"raw_input": "essay"}).json()["strategy"]["id"]
    client.post(f"/v1/strategies/{sid}/answer", json={"answers": {"deadline": "", "start": "", "cognitive_demand": "mixed", "mode": "lenient", "goal": ""}})
    r = client.post(f"/v1/strategies/{sid}/confirm", json={"option": "A"}).json()
    assert r["strategy"]["status"] == "locked"
    fill = r["result"]["day_fill"]
    assert fill["free_min"] > 0 and any("Hanon 5" in i["title"] for i in fill["items"])


def test_insights_summarise_the_day_and_week(client, tmp_path):
    seed(tmp_path)
    t = client.post("/v1/tasks", json={"title": "Write report", "estimate_min": 50}).json()["task"]
    b = next(x for x in blocks(client) if x["task_id"] == t["id"])
    # ticked off as planned (starting it would log 0 minutes: the test clock doesn't move)
    client.post(f"/v1/blocks/{b['id']}/complete", json={"difficulty": "balanced", "task_finished": True})
    r = client.get("/v1/insights").json()
    assert r["stats"]["blocks_done"] == 1 and r["stats"]["streak_days"] >= 1
    assert any(p["kind"] == "plan" for p in r["points"]) and r["headline"]
