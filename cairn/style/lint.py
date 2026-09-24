"""Stylometric alignment gate: deterministic linting, not AI-text detection.

Detectors that guess whether text is AI-written from statistics are near-random
and locked in an arms race with the models they target (Sadasivan et al., "Can
AI-Generated Text be Reliably Detected?", 2023). This module sidesteps that
fight. It flags concrete, checkable smells: filler vocabulary, hedging,
self-praise, run-on sentences, list-itis, and em-dash overuse in prose;
assertion roulette, magic numbers, and duplicate asserts in tests. Every finding
names a rule and a line, so a human or a follow-up edit can act on it without
re-litigating whether the text "feels" machine-written.

Matching is exact-token, not stemmed: a listed word matches but its inflected
forms do not unless listed separately. That is a deliberate precision tradeoff,
since false negatives on inflected forms beat false positives on unrelated words
in a linter trusted to block a merge.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from typing import Literal

# --- prose rules -------------------------------------------------------------

BANNED_WORDS = (
    "delve", "robust", "seamless", "comprehensive", "leverage", "crucial",
    "tapestry", "gracefully", "boasts", "testament", "underscores",
)
_BANNED_WORDS_RE = re.compile(
    r"\b(" + "|".join(re.escape(w) for w in BANNED_WORDS) + r")\b", re.IGNORECASE
)

HEDGES = (
    "it's worth noting", "it is worth noting", "it is important to note",
    "generally speaking",
)

SELF_PRAISE = (
    "ensures correctness", "robustly handles",
)

SENTENCE_WORD_LIMIT = 25
MAX_CONSECUTIVE_BULLETS = 3
EM_DASH_MIN_COUNT = 3       # do not flag a single stray em-dash
EM_DASH_PER_MILLE_LIMIT = 15  # >1.5% of words being em-dashes is dense

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_BULLET_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")


@dataclass(frozen=True)
class Finding:
    rule_id: str
    line: int
    message: str


def lint_prose(text: str) -> list[Finding]:
    """Flag AI-tell prose smells, one finding per offending line (or text-wide
    for em-dash density, which only makes sense as an aggregate)."""
    findings: list[Finding] = []
    lines = text.splitlines()

    bullet_streak = 0
    streak_reported = False
    for lineno, line in enumerate(lines, start=1):
        lower = line.lower()

        for match in _BANNED_WORDS_RE.finditer(line):
            findings.append(Finding(
                "banned-vocab", lineno,
                f"banned word {match.group(0)!r}",
            ))

        for phrase in HEDGES:
            if phrase in lower:
                findings.append(Finding(
                    "hedge", lineno, f"hedging phrase {phrase!r}",
                ))

        for phrase in SELF_PRAISE:
            if phrase in lower:
                findings.append(Finding(
                    "self-praise", lineno, f"self-praise phrase {phrase!r}",
                ))

        for sentence in _SENTENCE_SPLIT_RE.split(line.strip()):
            word_count = len(sentence.split())
            if word_count > SENTENCE_WORD_LIMIT:
                findings.append(Finding(
                    "sentence-length", lineno,
                    f"sentence has {word_count} words, cap is {SENTENCE_WORD_LIMIT}",
                ))

        if _BULLET_RE.match(line):
            bullet_streak += 1
        else:
            bullet_streak = 0
            streak_reported = False

        if bullet_streak > MAX_CONSECUTIVE_BULLETS and not streak_reported:
            findings.append(Finding(
                "list-itis", lineno,
                f"{bullet_streak} consecutive bullet lines exceeds cap of "
                f"{MAX_CONSECUTIVE_BULLETS}",
            ))
            streak_reported = True

    dash_count = text.count("—")
    word_count = len(text.split()) or 1
    per_mille = (dash_count * 1000) // word_count
    if dash_count >= EM_DASH_MIN_COUNT and per_mille > EM_DASH_PER_MILLE_LIMIT:
        first_line = next(
            (i for i, line in enumerate(lines, start=1) if "—" in line), 1
        )
        findings.append(Finding(
            "em-dash-density", first_line,
            f"{dash_count} em-dashes in {word_count} words "
            f"({per_mille} per 1000) exceeds {EM_DASH_PER_MILLE_LIMIT} per 1000",
        ))

    return findings


# --- test-source rules --------------------------------------------------------

MAX_ASSERTS_PER_TEST = 5
OPAQUE_ASSERT_CAP = 3  # this many bare truthiness asserts in one test is roulette
MAGIC_NUMBER_ALLOWED = frozenset({-1, 0, 1, 2})


class _DirectAssertCollector(ast.NodeVisitor):
    """Collects Assert nodes in a function's own body, not in nested defs."""

    def __init__(self) -> None:
        self.asserts: list[ast.Assert] = []

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        pass  # do not descend into nested functions

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        pass

    def visit_Lambda(self, node: ast.Lambda) -> None:
        pass

    def visit_Assert(self, node: ast.Assert) -> None:
        self.asserts.append(node)


def _direct_asserts(func: ast.FunctionDef | ast.AsyncFunctionDef) -> list[ast.Assert]:
    collector = _DirectAssertCollector()
    for stmt in func.body:
        collector.visit(stmt)
    return collector.asserts


def _magic_numbers(expr: ast.expr) -> list[ast.Constant]:
    found = []
    for node in ast.walk(expr):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            if node.value not in MAGIC_NUMBER_ALLOWED:
                found.append(node)
    return found


def lint_tests(source: str) -> list[Finding]:
    """Parse Python test source and flag assertion smells per test function."""
    findings: list[Finding] = []
    tree = ast.parse(source)

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not node.name.lower().startswith("test"):
            continue

        asserts = _direct_asserts(node)
        if not asserts:
            continue

        # pytest rewrites `assert a == b` to show both operands, so a bare
        # comparison is self-describing. Only opaque truthiness asserts (a bare
        # call or attribute) leave a failure ambiguous, and only in bulk.
        opaque_bare = [a for a in asserts
                       if a.msg is None and isinstance(a.test, (ast.Call, ast.Name,
                                                                ast.Attribute))]
        if len(opaque_bare) >= OPAQUE_ASSERT_CAP:
            findings.append(Finding(
                "assertion-roulette", node.lineno,
                f"{node.name} has {len(opaque_bare)} bare truthiness asserts with no "
                "message — add one so a failure says which broke",
            ))

        if len(asserts) > MAX_ASSERTS_PER_TEST:
            findings.append(Finding(
                "too-many-asserts", node.lineno,
                f"{node.name} has {len(asserts)} asserts, cap is "
                f"{MAX_ASSERTS_PER_TEST} — split into separate tests",
            ))

        seen_dumps: dict[str, int] = {}
        for a in asserts:
            dump = ast.dump(a.test)
            if dump in seen_dumps:
                findings.append(Finding(
                    "duplicate-assert", a.lineno,
                    f"{node.name} repeats an identical assert expression "
                    f"(first seen at line {seen_dumps[dump]})",
                ))
            else:
                seen_dumps[dump] = a.lineno

        for a in asserts:
            for constant in _magic_numbers(a.test):
                findings.append(Finding(
                    "magic-number", constant.lineno,
                    f"{node.name} compares against literal {constant.value!r} "
                    "— name the constant",
                ))

    return findings


# --- entry points --------------------------------------------------------------

Kind = Literal["prose", "tests"]


def check(text_or_source: str, kind: Kind) -> bool:
    """True if `text_or_source` trips no findings for the given kind."""
    if kind == "prose":
        return not lint_prose(text_or_source)
    if kind == "tests":
        return not lint_tests(text_or_source)
    raise ValueError(f"unknown kind {kind!r}, expected 'prose' or 'tests'")


def report(findings: list[Finding]) -> str:
    """Render findings as one line per finding, sorted by line number."""
    if not findings:
        return "clean: no findings"
    ordered = sorted(findings, key=lambda f: f.line)
    return "\n".join(f"{f.rule_id} line {f.line}: {f.message}" for f in ordered)
