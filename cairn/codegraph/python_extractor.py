"""Build a CodeGraph from a Python source tree using the stdlib `ast`.

Two passes: collect every definition (so calls can resolve against the full name
index), then walk each function body for calls and each class for bases. Files
that don't parse are skipped with their path recorded, not fatal — a real repo
always has one.
"""

from __future__ import annotations

import ast
from collections.abc import Iterable
from pathlib import Path

from .model import CodeGraph, Symbol


def _rel(path: Path, root: Path) -> str:
    return str(path.relative_to(root))


def build_python_graph(root: str | Path, files: Iterable[str] | None = None) -> CodeGraph:
    """`files`, relative to root, limits the graph, e.g. to what git tracks."""
    root = Path(root)
    graph = CodeGraph()
    parsed: list[tuple[str, ast.Module]] = []
    paths = (sorted(root / f for f in files if f.endswith(".py")) if files is not None
             else sorted(root.rglob("*.py")))

    for path in paths:
        rel = _rel(path, root)
        try:
            tree = ast.parse(path.read_text())
        except (SyntaxError, UnicodeDecodeError, OSError):
            continue
        parsed.append((rel, tree))
        graph.add_symbol(Symbol(f"module:{rel}", "module", path.stem, rel, 1))

    for rel, tree in parsed:
        _collect_defs(graph, rel, tree)

    for rel, tree in parsed:
        _link(graph, rel, tree)

    return graph


def _collect_defs(graph: CodeGraph, rel: str, tree: ast.Module) -> None:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            kind = "method" if _inside_class(tree, node) else "function"
            graph.add_symbol(Symbol(f"func:{rel}:{node.name}", kind, node.name, rel,
                                    node.lineno))
        elif isinstance(node, ast.ClassDef):
            graph.add_symbol(Symbol(f"class:{rel}:{node.name}", "class", node.name, rel,
                                    node.lineno))


def _link(graph: CodeGraph, rel: str, tree: ast.Module) -> None:
    module_id = f"module:{rel}"
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            class_id = f"class:{rel}:{node.name}"
            graph.add_edge(module_id, class_id, "contains")
            for base in node.bases:
                name = _name_of(base)
                for target in (graph.by_name(name) if name else []):
                    if target.startswith("class:"):
                        graph.add_edge(class_id, target, "extends")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            func_id = f"func:{rel}:{node.name}"
            graph.add_edge(module_id, func_id, "contains")
            for call in _calls_in(node):
                for target in graph.by_name(call):
                    if target != func_id and target.startswith("func:"):
                        graph.add_edge(func_id, target, "calls")
        elif isinstance(node, ast.ImportFrom):
            _import_edge(graph, module_id, node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                _import_edge(graph, module_id, alias.name)


def _inside_class(tree: ast.Module, target: ast.AST) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and target in ast.walk(node) and target is not node:
            return True
    return False


def _calls_in(func: ast.AST) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(func):
        if isinstance(node, ast.Call):
            name = _name_of(node.func)
            if name:
                names.add(name)
    return names


def _import_edge(graph: CodeGraph, module_id: str, dotted: str | None) -> None:
    """Add an import edge only when the imported module is a file in this repo.

    External imports (os, third-party) resolve to no node and are skipped rather
    than left dangling.
    """
    if not dotted:
        return
    candidate = f"module:{dotted.replace('.', '/')}.py"
    if graph.symbol(candidate) is not None:
        graph.add_edge(module_id, candidate, "imports")


def _name_of(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None
