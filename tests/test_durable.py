from __future__ import annotations

from cairn.durable import DurableRunner, idempotency_key

WAVE_KEY = idempotency_key("wave", 0, "task-1")


def test_step_runs_once_across_a_simulated_crash(tmp_path):
    journal = tmp_path / "journal.db"
    calls = {"n": 0}

    def do_work():
        calls["n"] += 1
        return {"value": calls["n"]}

    runner_a = DurableRunner(journal_path=str(journal))
    first = runner_a.step(WAVE_KEY, do_work)
    runner_a.close()

    # A crash is modeled by a new DurableRunner over the same journal file.
    runner_b = DurableRunner(journal_path=str(journal))
    replayed = runner_b.step(WAVE_KEY, do_work)

    assert calls["n"] == 1, "fn must not run again once its key is recorded"
    assert replayed == first == {"value": 1}


def test_replay_returns_the_identical_recorded_result(tmp_path):
    journal = tmp_path / "journal.db"

    runner_a = DurableRunner(journal_path=str(journal))
    runner_a.step("k", lambda: {"a": 1, "b": [1, 2, 3]})
    runner_a.close()

    runner_b = DurableRunner(journal_path=str(journal))
    replayed = runner_b.step("k", lambda: {"should": "not run"})

    assert replayed == {"a": 1, "b": [1, 2, 3]}


def test_distinct_key_runs_fn_again(tmp_path):
    journal = tmp_path / "journal.db"
    calls = {"n": 0}

    def do_work():
        calls["n"] += 1
        return calls["n"]

    runner = DurableRunner(journal_path=str(journal))
    runner.step("step-1", do_work)
    runner.step("step-2", do_work)

    assert calls["n"] == 2, "a distinct key must run fn, not replay step-1's result"


def test_completed_keys_reflects_the_journal():
    runner = DurableRunner()
    runner.step("a", lambda: 1)
    runner.step("b", lambda: 2)

    assert runner.completed_keys() == {"a", "b"}


def test_reset_clears_the_journal_so_fn_runs_again():
    calls = {"n": 0}

    def do_work():
        calls["n"] += 1
        return calls["n"]

    runner = DurableRunner()
    runner.step("k", do_work)
    runner.reset()
    runner.step("k", do_work)

    assert calls["n"] == 2, "reset must forget prior completions"
    assert runner.completed_keys() == {"k"}


def test_idempotency_key_is_stable_and_order_and_value_sensitive():
    assert idempotency_key("wave", 0, "task-1") == idempotency_key("wave", 0, "task-1")
    assert idempotency_key("wave", 0, "task-1") != idempotency_key("wave", 1, "task-1")
    assert idempotency_key("a", "b") != idempotency_key("b", "a")
