"""Fail if a test module defines fixtures or helpers; they belong in tests/conftest.py.

Test modules (tests/test_*.py) contain tests only: functions and methods named
test_*, Test* classes holding them, and pytest's setup/teardown hooks.
Fixtures and setup helpers live in tests/conftest.py, where every test module
can reuse them.

Usage: python resources/scripts/check_test_helpers.py [paths...]
With no paths, every tests/test_*.py is checked.
"""

import ast
import glob
import sys

# pytest's own setup and teardown hooks for test classes and modules
PYTEST_HOOKS = {
    "setup_method",
    "teardown_method",
    "setup_class",
    "teardown_class",
    "setup_module",
    "teardown_module",
}


def _is_fixture(node):
    return any("fixture" in ast.unparse(d) for d in node.decorator_list)


def problems(path):
    """Return (line, message) for each fixture or helper defined in a test module."""
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read(), filename=path)
    found = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if _is_fixture(node):
                found.append((node.lineno, f"fixture '{node.name}'"))
            elif not node.name.startswith("test") and node.name not in PYTEST_HOOKS:
                found.append((node.lineno, f"helper function '{node.name}'"))
        elif isinstance(node, ast.ClassDef):
            if not node.name.startswith("Test"):
                found.append((node.lineno, f"helper class '{node.name}'"))
                continue
            for item in node.body:
                if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                if _is_fixture(item):
                    found.append((item.lineno, f"fixture '{node.name}.{item.name}'"))
                elif not item.name.startswith("test") and item.name not in PYTEST_HOOKS:
                    found.append((item.lineno, f"helper method '{node.name}.{item.name}'"))
    return found


def main(paths):
    paths = [p for p in paths if p.rsplit("/", 1)[-1].startswith("test_")] or sorted(
        glob.glob("tests/test_*.py")
    )
    failed = False
    for path in paths:
        for line, message in problems(path):
            failed = True
            print(f"{path}:{line}: {message} belongs in tests/conftest.py")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
