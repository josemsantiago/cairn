from cairn.ledger import Ledger
from cairn.types import GateOutcome
from cairn.verify import FunctionVerifier, VerificationGate, cohen_kappa

PASS = GateOutcome.PASS
ESCALATE = GateOutcome.ESCALATE
REJECT = GateOutcome.REJECT


def _verifier(name, family, verdict, reason="") -> FunctionVerifier:
    return FunctionVerifier(name=name, family=family,
                             fn=lambda subject: _Result(verdict, reason, family))


class _Result:
    def __init__(self, verdict, reason, family):
        self.verdict = verdict
        self.reason = reason
        self.family = family


def test_passes_when_two_independent_families_pass():
    gate = VerificationGate(
        [_verifier("claude-check", "anthropic", PASS),
         _verifier("gpt-check", "openai", PASS)],
        min_pass=2,
    )
    rec = gate.evaluate("some output", run_id="r1")
    assert rec.verdict_token == "GATE:pass"


def test_fail_closed_on_a_single_reject_even_with_enough_passes():
    gate = VerificationGate(
        [_verifier("claude-check", "anthropic", PASS),
         _verifier("gpt-check", "openai", PASS),
         _verifier("scanner", "static-analysis", REJECT, "hardcoded secret")],
        min_pass=2,
    )
    rec = gate.evaluate("some output", run_id="r1")
    assert rec.verdict_token == "GATE:reject", "one REJECT must sink the whole panel"


def test_escalates_when_fewer_than_min_pass_verdicts_pass():
    gate = VerificationGate(
        [_verifier("claude-check", "anthropic", PASS),
         _verifier("gpt-check", "openai", ESCALATE, "unsure")],
        min_pass=2,
    )
    rec = gate.evaluate("some output", run_id="r1")
    assert rec.verdict_token == "GATE:escalate"


def test_escalates_when_all_passes_share_one_family():
    # Two verifiers from the same family both pass; a third family only
    # escalates. min_pass=2 is numerically satisfied, but the passers are
    # not independent, so the gate must not let one family carry the vote.
    gate = VerificationGate(
        [_verifier("claude-a", "anthropic", PASS),
         _verifier("claude-b", "anthropic", PASS),
         _verifier("gpt-check", "openai", ESCALATE, "unsure")],
        min_pass=2,
    )
    rec = gate.evaluate("some output", run_id="r1")
    assert rec.verdict_token == "GATE:escalate", "a single family must not satisfy min_pass alone"


def test_verdict_is_independent_of_verifier_order():
    verifiers = [
        _verifier("claude-check", "anthropic", PASS),
        _verifier("gpt-check", "openai", PASS),
        _verifier("scanner", "static-analysis", ESCALATE, "unsure"),
    ]
    forward = VerificationGate(verifiers, min_pass=2).evaluate("x", run_id="r1")
    backward = VerificationGate(list(reversed(verifiers)), min_pass=2).evaluate("x", run_id="r1")
    assert forward.verdict_token == backward.verdict_token


def test_gate_records_a_decision_record_per_verifier_candidate():
    ledger = Ledger()
    gate = VerificationGate(
        [_verifier("claude-check", "anthropic", PASS),
         _verifier("gpt-check", "openai", PASS)],
        min_pass=2,
        ledger=ledger,
    )
    rec = gate.evaluate("x", run_id="r1", subtask_id="s1")
    assert {c.option for c in rec.candidates} == {"claude-check", "gpt-check"}
    assert len(ledger.query(run_id="r1")) == 1
    assert ledger.verify_chain() is True


def test_cohen_kappa_is_1000_for_identical_sequences():
    seq = [PASS, ESCALATE, REJECT, PASS, PASS]
    assert cohen_kappa(seq, seq) == 1000


def test_cohen_kappa_is_negative_for_systematic_disagreement():
    # Same marginal distribution in both sequences, but every element
    # disagrees, so agreement is worse than chance would predict.
    a = [PASS, PASS, REJECT, REJECT]
    b = [REJECT, REJECT, PASS, PASS]
    assert cohen_kappa(a, b) < 0
