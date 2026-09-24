from cairn.style import Finding, check, lint_prose, lint_tests, report

CLAUDISH_PARAGRAPH = (
    "It's worth noting that this seamless and robust design is a testament "
    "to comprehensive engineering. We leverage a crucial tapestry of "
    "patterns, which underscores our approach, and it boasts gracefully "
    "written code."
)

CLEAN_SENTENCE = "The router picks the highest-scoring candidate and records the margin."

# Opaque truthiness asserts leave a failure ambiguous even under pytest.
ROULETTE_SOURCE = """
def test_thing():
    obj = build()
    assert obj.ready
    assert obj.valid()
    assert check(obj)
"""

# Comparison asserts against literals: pytest shows the operands, so these are
# not roulette, but the literals are still magic numbers.
MAGIC_SOURCE = """
def test_thing():
    result = compute()
    assert result == 4
    assert result != 5
    assert result > 0
    assert result < 100
"""

EXPECTED_RESULT = 4
TIDY_SOURCE = f"""
EXPECTED_RESULT = {EXPECTED_RESULT}

def test_router_picks_highest_score():
    result = compute()
    assert result == EXPECTED_RESULT, f"expected {{EXPECTED_RESULT}}, got {{result}}"
"""


def test_claudish_paragraph_trips_banned_vocab_and_hedge():
    findings = lint_prose(CLAUDISH_PARAGRAPH)
    rule_ids = {f.rule_id for f in findings}
    assert "banned-vocab" in rule_ids
    assert "hedge" in rule_ids


def test_claudish_paragraph_hits_every_banned_word_once():
    findings = lint_prose(CLAUDISH_PARAGRAPH)
    banned = [f for f in findings if f.rule_id == "banned-vocab"]
    words = {f.message.split("'")[1] for f in banned}
    assert words == {
        "seamless", "robust", "testament", "comprehensive", "leverage",
        "crucial", "tapestry", "underscores", "boasts", "gracefully",
    }


def test_clean_sentence_passes():
    assert check(CLEAN_SENTENCE, "prose")
    assert lint_prose(CLEAN_SENTENCE) == []


def test_report_on_clean_prose_says_clean():
    assert report(lint_prose(CLEAN_SENTENCE)) == "clean: no findings"


def test_opaque_bare_asserts_trip_roulette():
    rule_ids = {f.rule_id for f in lint_tests(ROULETTE_SOURCE)}
    assert "assertion-roulette" in rule_ids


def test_comparison_asserts_do_not_trip_roulette():
    # pytest's assert rewriting makes bare comparisons self-describing.
    rule_ids = {f.rule_id for f in lint_tests(MAGIC_SOURCE)}
    assert "assertion-roulette" not in rule_ids


def test_literal_comparisons_trip_magic_number():
    # 0 is allowed (`assert result > 0`), so 3 of the 4 literals (4, 5, 100) flag.
    magic = [f for f in lint_tests(MAGIC_SOURCE) if f.rule_id == "magic-number"]
    literals = {f.message for f in magic}
    assert len(literals) == 3, "expected one magic-number finding per non-allowed literal"


def test_tidy_test_passes():
    assert check(TIDY_SOURCE, "tests")
    assert lint_tests(TIDY_SOURCE) == []


def test_check_rejects_unknown_kind():
    import pytest

    with pytest.raises(ValueError):
        check("anything", "narrative")  # type: ignore[arg-type]


def test_finding_is_a_plain_record():
    f = Finding("banned-vocab", 3, "banned word 'robust'")
    assert (f.rule_id, f.line, f.message) == ("banned-vocab", 3, "banned word 'robust'")
