"""A small AST lint for the Python code (no ruff or pyflakes is installed here, so this checks the two things that matter most and that are easy to get wrong:
unused imports, and bare `except:` clauses). It prints every finding and exits 1 when there is one. It is not a replacement for ruff."""
from __future__ import annotations

import ast
import os
import sys

ROOTS = ["services/zeros-worker/zeros_worker", "services/zeros-worker/tests", "evals/worker", "scripts"]


def findings_for(path: str) -> list[str]:
    src = open(path, encoding="utf-8").read()
    tree = ast.parse(src, filename=path)
    out: list[str] = []
    imported: dict[str, int] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                imported[(a.asname or a.name).split(".")[0]] = node.lineno
        elif isinstance(node, ast.ImportFrom):
            for a in node.names:
                if a.name != "*":
                    imported[a.asname or a.name] = node.lineno
        elif isinstance(node, ast.ExceptHandler) and node.type is None:
            out.append(f"{path}:{node.lineno}: bare except (name the exception)")
    used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.value.id for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)}
    exported = set()
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets):
            exported = {e.value for e in getattr(node.value, "elts", []) if isinstance(e, ast.Constant)}
    is_init = os.path.basename(path) == "__init__.py"
    for name, line in imported.items():
        if name in used or name in exported or name == "annotations" or is_init:
            continue
        if "# noqa" in src.splitlines()[line - 1]:
            continue
        out.append(f"{path}:{line}: '{name}' is imported but never used")
    return out


def main() -> int:
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    problems: list[str] = []
    files = 0
    for r in ROOTS:
        for dp, _, fns in os.walk(os.path.join(root, r)):
            if "__pycache__" in dp:
                continue
            for fn in fns:
                if fn.endswith(".py"):
                    files += 1
                    problems += findings_for(os.path.join(dp, fn))
    for p in problems:
        print(p)
    print(f"{files} Python files checked, {len(problems)} finding(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
