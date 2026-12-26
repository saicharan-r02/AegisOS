"""Reads the files an issue is about and turns the model's edits into a diff that applies."""

from __future__ import annotations

import ast
import builtins
import difflib
import logging
import re
import sys
import warnings
from collections.abc import Iterable, Sequence
from pathlib import PurePosixPath
from typing import Any

logger = logging.getLogger("aegis_os.pr_pilot")

MAX_FILES = 3
MAX_FILE_CHARS = 80_000
MAX_TOTAL_CHARS = 120_000

_CODE = ("py", "js", "jsx", "ts", "tsx", "go", "rs", "java", "kt", "rb", "php", "c", "cc", "cpp", "h", "hpp", "cs", "swift", "dart", "vue", "svelte")
_DATA = ("toml", "yaml", "yml", "json", "md")
_PATH = re.compile(rf"[\w./-]*[\w-]\.(?:{'|'.join(_CODE + _DATA)})(?![\w-])")

Edit = tuple[str, str, str]


def mentioned_paths(text: str) -> list[str]:
    """File names written in the issue, code files first."""
    found = list(dict.fromkeys(_PATH.findall(text or "")))
    return sorted(found, key=lambda name: name.rsplit(".", 1)[-1] not in _CODE)


def match_paths(tree: Sequence[str], names: Iterable[str]) -> list[str]:
    """Repository paths that the names clearly point at. Ambiguous names are skipped."""
    known = set(tree)
    matches: list[str] = []
    for raw in names:
        name = str(raw).replace("(guess)", "").strip().strip("`'\"")
        name = re.sub(r"^(?:\./|/)+", "", name)
        if not name:
            continue
        if name in known:
            matches.append(name)
            continue
        longer = [path for path in tree if path.endswith(f"/{name}")]
        if len(longer) == 1:
            matches.append(longer[0])
            continue
        # A link or stack trace may carry a longer prefix than the repository path.
        inside = [path for path in tree if name.endswith(f"/{path}")]
        if inside:
            matches.append(max(inside, key=len))
    return list(dict.fromkeys(matches))


def read_sources(client: Any, owner: str, repo: str, branch: str, tree: Sequence[str], names: Iterable[str]) -> dict[str, str]:
    """Up to MAX_FILES of the named files, small enough to send to the model."""
    sources: dict[str, str] = {}
    total = 0
    for path in match_paths(tree, names):
        if len(sources) == MAX_FILES:
            break
        try:
            content = client.read_file(owner, repo, path, branch)
        except Exception as exc:
            logger.warning("Could not read %s from %s/%s: %s", path, owner, repo, exc)
            continue
        if not content or len(content) > MAX_FILE_CHARS or total + len(content) > MAX_TOTAL_CHARS:
            continue
        sources[path] = content
        total += len(content)
    return sources


def _find(content: str, block: str) -> tuple[int, int] | None:
    """Where ``block`` sits in ``content``, only if there is exactly one such place."""
    if content.count(block) == 1:
        start = content.index(block)
        return start, start + len(block)
    lines = content.splitlines(keepends=True)
    wanted = [line.rstrip() for line in block.rstrip("\n").split("\n")]
    bare = [line.rstrip() for line in lines]
    hits = [i for i in range(len(lines) - len(wanted) + 1) if bare[i : i + len(wanted)] == wanted]
    if len(hits) != 1:
        return None
    start = sum(len(line) for line in lines[: hits[0]])
    return start, start + sum(len(line) for line in lines[hits[0] : hits[0] + len(wanted)])


def _compiles(path: str, content: str) -> bool:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            compile(content, path, "exec")
    except (SyntaxError, ValueError):
        return False
    return True


_MODULE_NAMES = frozenset(dir(builtins)) | {
    "__annotations__", "__builtins__", "__cached__", "__class__", "__doc__", "__file__", "__loader__",
    "__module__", "__name__", "__package__", "__path__", "__qualname__", "__spec__", "WindowsError",
}


def _unbound_names(code: str) -> set[str]:
    """Names a Python file reads but never defines or imports anywhere in it."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return set()
    bound = set(_MODULE_NAMES)
    used: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            if any(alias.name == "*" for alias in node.names):
                return set()
            bound.update(alias.asname or alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.Name):
            (used if isinstance(node.ctx, ast.Load) else bound).add(node.id)
        elif isinstance(node, ast.arg):
            bound.add(node.arg)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            bound.update(node.names)
        elif isinstance(node, ast.MatchMapping) and node.rest:
            bound.add(node.rest)
        else:
            declared = getattr(node, "name", None)  # functions, classes, except clauses, match and type names
            if isinstance(declared, str):
                bound.add(declared)
    return used - bound


def _defines(content: str, name: str) -> bool:
    try:
        body = ast.parse(content).body
    except (SyntaxError, ValueError):
        return False
    for node in body:
        if getattr(node, "name", None) == name:
            return True
        targets = node.targets if isinstance(node, ast.Assign) else [getattr(node, "target", None)]
        if any(isinstance(target, ast.Name) and target.id == name for target in targets):
            return True
    return False


def _add_import(content: str, name: str, sources: dict[str, str], target: str) -> str | None:
    """``content`` with ``name`` added to an import it already has from the module that defines it."""
    modules = [
        path[: -len(".py")].replace("/", ".")
        for path, text in sources.items()
        if path != target and path.endswith(".py") and _defines(text, name)
    ]
    newline = "\r\n" if "\r\n" in content else "\n"
    for line in re.finditer(r"^from[ \t]+([\w.]+)[ \t]+import[ \t]+(\([^)]*\)|[\w \t,]+?)[ \t]*(?=\r?$)", content, re.MULTILINE):
        wanted = line.group(1).lstrip(".")
        if not any(module == wanted or module.endswith(f".{wanted}") for module in modules):
            continue
        names = [part.strip() for part in line.group(2).strip("()").split(",") if part.strip()]
        statement = f"from {line.group(1)} import {', '.join([*names, name])}"
        if len(statement) > 88 or line.group(2).startswith("("):
            listed = "".join(f"    {item},{newline}" for item in [*names, name])
            statement = f"from {line.group(1)} import ({newline}{listed})"
        return content[: line.start()] + statement + content[line.end() :]
    return None


def _add_module_import(content: str, name: str) -> str | None:
    """``content`` with ``import name`` added, when ``name`` is a standard library module it uses."""
    if name not in sys.stdlib_module_names or not re.search(rf"(?<![\w.]){re.escape(name)}\.\w", content):
        return None
    newline = "\r\n" if "\r\n" in content else "\n"
    first = re.search(r"^(?:import|from)[ \t]+(?!__future__)", content, re.MULTILINE)
    at = first.start() if first else 0
    return f"{content[:at]}import {name}{newline}{content[at:]}"


def _file_holding(sources: dict[str, str], find: str) -> str:
    """The one source file that contains these lines, or "" if none or several do."""
    holders = [
        path
        for path, content in sources.items()
        if _find(content, find.replace("\n", "\r\n") if "\r\n" in content else find) is not None
    ]
    return holders[0] if len(holders) == 1 else ""


def make_diff(path: str, old: str, new: str) -> str:
    def lines(text: str) -> list[str]:
        return re.findall(r"[^\n]*\n|[^\n]+\Z", text)

    body = "".join(
        line if line.endswith("\n") else f"{line}\n\\ No newline at end of file\n"
        for line in difflib.unified_diff(lines(old), lines(new), f"a/{path}" if old else "/dev/null", f"b/{path}")
    )
    mode = "" if old else "new file mode 100644\n"
    return f"diff --git a/{path} b/{path}\n{mode}{body}" if body else ""


def apply_edits(sources: dict[str, str], tree: Sequence[str], edits: Sequence[Edit]) -> tuple[str, list[str]]:
    """Apply find/replace edits to copies of the files. Returns the diff and what went wrong."""
    changed: dict[str, str] = {}
    problems: list[str] = []
    for path, find, replace in edits:
        path = re.sub(r"^(?:path|file)[ \t]*:[ \t]*", "", path.strip(), flags=re.IGNORECASE).strip("`'\"")
        if not path and len(sources) == 1:
            path = next(iter(sources))
        if not path and find.strip():
            path = _file_holding(sources, find)
            if not path:
                problems.append("An EDIT block has no file path.")
                continue
        parts = PurePosixPath(path).parts
        if not parts or path.startswith("/") or ".." in parts or parts[0] == ".git":
            problems.append(f"{path!r} is not a path inside the repository.")
            continue
        if not find.strip():
            if path in tree or path in changed:
                problems.append(f"{path} already exists, so FIND must not be empty.")
            else:
                changed[path] = replace
            continue
        if path not in changed and path not in sources:
            problems.append(f"{path} is not one of the source files provided.")
            continue
        content = changed.get(path, sources.get(path, ""))
        if "\r\n" in content:
            find, replace = find.replace("\n", "\r\n"), replace.replace("\n", "\r\n")
        span = _find(content, find)
        if span is None and find.endswith("\n"):
            find, replace = find.rstrip("\r\n"), replace.rstrip("\r\n")
            span = _find(content, find)
        if span is None:
            problems.append(f"In {path}, the FIND lines do not match exactly one place: {find.strip()[:120]!r}")
            continue
        if not content[: span[1]].endswith("\n"):
            replace = replace.rstrip("\r\n")
        changed[path] = content[: span[0]] + replace + content[span[1] :]

    diffs = []
    for path, new in changed.items():
        old = sources.get(path, "")
        if path.endswith(".py") and not _compiles(path, new) and (not old or _compiles(path, old)):
            problems.append(f"After the edit, {path} has a Python syntax error.")
        if path.endswith(".py") and old and _compiles(path, new):
            for name in sorted(_unbound_names(new) - _unbound_names(old)):
                imported = _add_import(new, name, sources, path) or _add_module_import(new, name)
                if imported is None:
                    problems.append(f"After the edit, {path} uses {name} but never imports or defines it.")
                else:
                    new = imported
        diffs.append(make_diff(path, old, new))
    patch = "".join(diffs)
    if not patch and not problems:
        problems.append("No EDIT block changed anything.")
    return patch, problems


def describe_edits(edits: Sequence[Edit]) -> str:
    """The edits as plain text, for when they cannot be turned into a safe diff."""
    return "\n\n".join(
        f"In {path}, find:\n\n{find.rstrip()}\n\nReplace with:\n\n{replace.rstrip()}" for path, find, replace in edits
    )
