"""Cairn passes its own stylometric gate. If a docstring turns claudish or a
test grows an opaque assert pile, this fails — the linter is not decoration."""

import ast
import pathlib

import cairn
from cairn.style import lint_prose, lint_tests

PKG = pathlib.Path(cairn.__file__).parent
TESTS = PKG.parent / "tests"
ENFORCED_TEST_SMELLS = {"too-many-asserts", "assertion-roulette"}


def _docstrings(path: pathlib.Path):
    tree = ast.parse(path.read_text())
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                             ast.AsyncFunctionDef)):
            doc = ast.get_docstring(node)
            if doc:
                yield doc


def test_package_docstrings_are_not_claudish():
    hits = [
        (f.name, h.rule_id, h.message)
        for f in sorted(PKG.rglob("*.py"))
        for doc in _docstrings(f)
        for h in lint_prose(doc)
    ]
    assert hits == [], hits


def test_tests_have_no_roulette_or_overassert():
    hits = [
        (f.name, h.line, h.rule_id)
        for f in sorted(TESTS.glob("*.py"))
        for h in lint_tests(f.read_text())
        if h.rule_id in ENFORCED_TEST_SMELLS
    ]
    assert hits == [], hits
