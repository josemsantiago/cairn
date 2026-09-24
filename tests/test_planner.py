from cairn.ledger import Ledger
from cairn.planner import PlanCache, Planner, default_classifier


def test_classifier_picks_multiple_domains():
    cats = default_classifier("Fix the login bug and add a regression test")
    domains = {d for d, _ in cats}
    assert "bug-fixing" in domains
    assert "testing" in domains


def test_testing_waits_for_its_producer():
    plan = Planner().plan("Add a feature and write tests for it")
    # feature produces before testing consumes -> at least two waves, testing last
    test_ids = [s.id for s in plan.subtasks if s.domain == "testing"]
    assert test_ids
    last_wave = plan.waves[-1]
    assert all(t in last_wave for t in test_ids)
    assert len(plan.waves) >= 2


def test_plan_cache_replays_the_same_plan():
    cache = PlanCache()
    p = Planner(cache=cache)
    task = "Refactor the parser and add tests"
    first = p.plan(task, repo_state_hash="sha-abc")
    second = p.plan(task, repo_state_hash="sha-abc")
    assert first.plan_hash == second.plan_hash
    assert first.to_json() == second.to_json()


def test_plan_is_logged_to_the_ledger():
    led = Ledger()
    Planner(ledger=led, cache=PlanCache()).plan("Add a feature", run_id="r1")
    verdicts = {r.verdict_token for r in led.query(run_id="r1")}
    assert "PLAN:built" in verdicts
    assert any(v.startswith("CLASSIFY") for v in verdicts)


def test_cache_hit_is_recorded_distinctly():
    led = Ledger()
    cache = PlanCache()
    p = Planner(ledger=led, cache=cache)
    p.plan("Add a feature", repo_state_hash="s", run_id="r1")
    p.plan("Add a feature", repo_state_hash="s", run_id="r2")
    assert any(r.verdict_token == "PLAN:cache_hit" for r in led.query(run_id="r2"))
