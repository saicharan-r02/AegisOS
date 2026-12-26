"""Faults in an analysis that can be found without running anything."""

from __future__ import annotations

import ast
import re
import warnings
from collections.abc import Sequence
from typing import Any

_ASK_FIRST_LABELS = ("maintainer", "blocked", "wontfix", "won't fix", "duplicate", "invalid", "on hold", "discussion")
_CONTRIBUTING = ("CONTRIBUTING.md", ".github/CONTRIBUTING.md", "docs/CONTRIBUTING.md")
_USES = re.compile(r"^[ \t]*(?:-[ \t]+)?uses:[ \t]*['\"]?([\w.-]+)/([\w.-]+)(?:/[\w./-]+)?@([\w./-]+)")


def issue_warnings(issue: Any, username: str) -> list[str]:
    """Reasons to ask the maintainers before working on an issue."""
    found: list[str] = []
    if getattr(issue, "state", "open") == "closed":
        found.append("This issue is closed. Pick an open one.")
    others = [login for login in getattr(issue, "assignees", []) if login.lower() != username.lower()]
    if others:
        found.append(f"This issue is assigned to {', '.join(others)}. Ask before you work on it.")
    for label in getattr(issue, "labels", []):
        if any(word in label.lower() for word in _ASK_FIRST_LABELS):
            found.append(f"This issue is labelled “{label}”. Ask the maintainers before you work on it.")
    blockers = getattr(issue, "blocked_by", [])
    if blockers:
        numbers = ", ".join(f"#{number}" for number in blockers)
        found.append(f"This issue is blocked by {numbers}, which is still open.")
    return found


def unchecked_test_warnings(code: str) -> list[str]:
    """Python test code that could never fail. Other languages are not judged."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return []
    if not tree.body:
        return []
    checks = tests = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Assert):
            checks = True
        elif isinstance(node, ast.Call):
            name = getattr(node.func, "attr", getattr(node.func, "id", ""))
            checks = checks or name.startswith("assert") or name in ("raises", "warns", "fail")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            tests = tests or node.name.startswith("test")
    if not checks:
        return ["The test has no assertions, so it passes even with the bug. Do not add it as it is."]
    if not tests:
        return ["The test has no test_ function, so pytest will not run it."]
    return []


def action_warnings(patch: str, client: Any) -> list[str]:
    """GitHub Actions the change adds that GitHub cannot find."""
    if client is None or not hasattr(client, "ref_exists"):
        return []
    is_diff = "diff --git" in patch
    actions: list[tuple[str, str, str]] = []
    for line in patch.splitlines():
        if is_diff:
            if not line.startswith("+"):
                continue
            line = line[1:]
        match = _USES.match(line)
        if match:
            actions.append((match[1], match[2], match[3]))
    return [
        f"The workflow uses {owner}/{repo}@{ref}, which GitHub could not find. The workflow would fail."
        for owner, repo, ref in list(dict.fromkeys(actions))[:8]
        if client.ref_exists(owner, repo, ref) is False
    ]


def contributing_path(tree: Sequence[str]) -> str | None:
    """Where the contributing guide is. "" if the repository has none, None if unknown."""
    if not tree:
        return None
    return next((path for path in _CONTRIBUTING if path in tree), "")
