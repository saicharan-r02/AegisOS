from __future__ import annotations

import logging
import os
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aegis_os.integrations.github import GitHubIntegration
from aegis_os.pr_pilot_checks import (
    action_warnings,
    contributing_path,
    issue_warnings,
    unchecked_test_warnings,
)
from aegis_os.pr_pilot_source import apply_edits, describe_edits, mentioned_paths, read_sources

logger = logging.getLogger("aegis_os.pr_pilot")

WORKSPACES_DIR = Path("workspaces")
LAST_REPLY = Path(".aegis") / "last_reply.txt"
WORKSPACE_PREFIX = "pr-pilot-"
KEEP_WORKSPACES_ENV = "AEGIS_PR_PILOT_KEEP_WORKSPACES"
DEFAULT_KEEP_WORKSPACES = 5
IN_FLIGHT_GRACE_SECONDS = 15 * 60  # a clone touched this recently may still belong to a live run

_GITHUB_ISSUE_OR_PR_RE = re.compile(
    r"https?://github\.com/(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+)/(?:issues|pull)/(?P<number>\d+)",
    re.IGNORECASE,
)

_SAFE_BRANCH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,99}$")
_GITHUB_LOGIN_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")


def is_safe_branch(name: str) -> bool:
    """A name git accepts as a branch and can never read as a command-line option."""
    return bool(_SAFE_BRANCH_RE.match(name)) and ".." not in name and not name.endswith((".lock", "/", "."))


def resolve_inside(workspace: Path, relative: str) -> Path | None:
    """``relative`` as a file inside ``workspace``, or None if it escapes it or is git metadata."""
    root = workspace.resolve()
    try:
        candidate = (root / relative).resolve()
        inside = candidate.relative_to(root)
    except (OSError, ValueError):
        return None
    if not candidate.is_file() or (inside.parts and inside.parts[0].lower() == ".git"):
        return None
    return candidate


def redact(text: str, secret: str) -> str:
    return text.replace(secret, "***") if secret else text


STAGES: tuple[str, ...] = (
    "Reading the issue",
    "Finding the root cause",
    "Designing the fix",
    "Writing the patch",
    "Building your PR guide",
)


@dataclass
class PRPilotGuideStep:
    step_number: int
    title: str
    description: str
    command: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "step_number": self.step_number,
            "title": self.title,
            "description": self.description,
            "command": self.command,
        }


@dataclass
class PRPilotResult:
    owner: str
    repo: str
    issue_number: int
    issue_url: str
    github_username: str
    analysis: dict[str, Any] | None
    guide: list[PRPilotGuideStep] = field(default_factory=list)
    branch: str = ""
    commit: str = ""
    pr_title: str = ""
    pr_body: str = ""
    ai_error: str = ""
    fetched_from_github: bool = False
    default_branch: str = "main"
    files_read: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "owner": self.owner,
            "repo": self.repo,
            "issue_number": self.issue_number,
            "issue_url": self.issue_url,
            "github_username": self.github_username,
            "analysis": self.analysis,
            "guide": [step.to_dict() for step in self.guide],
            "branch": self.branch,
            "commit": self.commit,
            "pr_title": self.pr_title,
            "pr_body": self.pr_body,
            "ai_error": self.ai_error,
            "fetched_from_github": self.fetched_from_github,
            "default_branch": self.default_branch,
            "files_read": self.files_read,
            "warnings": self.warnings,
        }


def parse_github_issue_url(url: str) -> tuple[str, str, int] | None:
    match = _GITHUB_ISSUE_OR_PR_RE.search((url or "").strip())
    if not match:
        return None
    return match.group("owner"), match.group("repo"), int(match.group("number"))


def sanitize_username(username: str | None) -> str:
    cleaned = re.sub(r"[^\w-]", "", (username or "").strip())
    return cleaned or "YOUR-USERNAME"


def slugify_branch(text: str | None, issue_number: int) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")[:40].strip("-")
    return slug or f"fix-issue-{issue_number}"


def build_pr_guide(
    owner: str,
    repo: str,
    issue_number: int,
    github_username: str,
    branch: str,
    commit: str,
    base_branch: str = "main",
    contributing: str | None = None,
) -> list[PRPilotGuideStep]:
    base = f"https://github.com/{owner}/{repo}"
    me = sanitize_username(github_username)
    guide_file = "CONTRIBUTING.md" if contributing is None else contributing
    rules = (
        f"Open {guide_file}" if guide_file else "This repository has no contributing guide, so read the README"
    )
    rules_link = f"{base}/blob/HEAD/{guide_file}" if guide_file else f"{base}#readme"
    raw_steps = [
        (
            "Read the rules and claim the issue",
            f"{rules}. Check the issue is open and unassigned, then comment “I’d like to work on this” "
            "so maintainers know.",
            f"{base}/issues/{issue_number}\n{rules_link}",
        ),
        (
            "Fork the repository",
            f"Click Fork on the repo page. This creates your own copy under {me}.",
            base,
        ),
        (
            "Clone your fork and link the original",
            "Add the original repo as “upstream” so you can stay in sync.",
            f"git clone https://github.com/{me}/{repo}.git\ncd {repo}\ngit remote add upstream {base}.git\ngit fetch upstream",
        ),
        (
            "Create a branch for this issue",
            f"Never work on {base_branch}. Use the branch name below. "
            "If the repository’s default branch has a different name, swap it in.",
            f"git checkout -b {branch} upstream/{base_branch}",
        ),
        (
            "Apply the fix",
            "Open the Patch tab, apply the changes to your files (or save the diff as fix.patch and apply it). "
            "Always compare against the real code first.",
            "git apply fix.patch",
        ),
        (
            "Run tests, linters and the app",
            "Use the commands in the README or CONTRIBUTING file. Add the tests from the Tests tab. "
            "Don’t open a PR with failing checks.",
            "git status\ngit diff",
        ),
        (
            "Commit with a clear message",
            "Reference the issue so GitHub links them. Add -s if the project requires a DCO sign-off.",
            f'git add -A\ngit commit -s -m "{commit}" -m "Fixes #{issue_number}"',
        ),
        (
            "Push your branch",
            "This uploads the branch to your fork.",
            f"git push -u origin {branch}",
        ),
        (
            "Open the pull request",
            "Open the link below (or use the “Compare & pull request” banner). "
            "Paste the title and body from the Pull request tab. Keep “Fixes #"
            f"{issue_number}” so the issue closes on merge.",
            f"{base}/compare/{base_branch}...{me}:{branch}?expand=1",
        ),
        (
            "Handle review feedback",
            "Maintainers may request changes. Commit to the same branch and push; the PR updates itself. "
            "If the base moved, rebase first.",
            f"git fetch upstream\ngit rebase upstream/{base_branch}\ngit push --force-with-lease",
        ),
    ]
    return [
        PRPilotGuideStep(step_number=idx, title=title, description=desc, command=cmd)
        for idx, (title, desc, cmd) in enumerate(raw_steps, start=1)
    ]


def build_analysis_prompt(
    owner: str,
    repo: str,
    issue_number: int,
    issue_url: str,
    issue_text: str,
    sources: dict[str, str] | None = None,
) -> str:
    if sources:
        code = "SOURCE FILES from the repository:\n" + "".join(
            f"===== {path} =====\n{content}\n===== end of {path} =====\n" for path, content in sources.items()
        )
        guidance = (
            "Base the fix on the source files above. Before you answer, check that it does not break code "
            "that is using the same data or objects at that moment, and put any doubt in risks.\n"
        )
        change_format = _EDIT_FORMAT
    else:
        code = ""
        guidance = (
            "If the code isn’t provided, write the most likely correct fix, state your assumptions in rootCause, "
            'mark guessed file paths with "(guess)", and never invent facts about the repository.\n'
        )
        change_format = "<<<PATCH>>>\na unified diff, or the full code per file with file paths\n<<<END PATCH>>>\n"
    return (
        "You are a senior open-source maintainer helping a contributor fix a GitHub issue.\n"
        f"Repository: {owner}/{repo}  Issue: #{issue_number} ({issue_url})\n\n"
        "ISSUE TEXT AND CODE PROVIDED BY THE CONTRIBUTOR:\n"
        '"""\n'
        f"{issue_text[:24000]}\n"
        '"""\n\n'
        f"{code}\n"
        "Analyze the issue completely: classify it, find the root cause, plan the fix, and write the change.\n"
        f"{guidance}"
        "Reply in two parts and add nothing else.\n"
        "PART 1 is a valid JSON object with exactly these keys, and no code inside it:\n"
        "kind (bug|feature|docs|test|refactor), difficulty (easy|medium|hard), "
        "summary (2-3 sentences), rootCause (string), affected (array of file paths), "
        "plan (array of short steps), branch (kebab-case, max 40 chars), "
        "commit (conventional commit message, max 72 chars), prTitle (string), "
        "risks (array), questions (array of things to confirm with maintainers).\n"
        'Write any double quote inside a JSON string as \\", or use single quotes there.\n'
        "PART 2 is plain text blocks. Do not escape anything in them.\n"
        f"{change_format}"
        "<<<TESTS>>>\n"
        "runnable test code\n"
        "<<<END TESTS>>>\n"
        "<<<PR_BODY>>>\n"
        "markdown with What, Why and How sections only\n"
        "<<<END PR_BODY>>>\n"
        "The tests must import the real code from its module, not copy it. They must use temporary folders "
        "for files and never read, write or delete the project's real data files.\n"
        "A test must fail on the current code and pass with your change, so make it trigger the failure the "
        "issue describes (for an interrupted write, make the write raise partway).\n"
        "Put the checks in test_ functions with assert statements. Printing a result is not a test.\n"
        "The change must add every import it needs.\n"
        "Follow the build, release and test setup the repository already has. In a CI workflow, use only actions "
        "that exist, and make any publishing job wait for the tests with needs:.\n"
        "Nothing has been run. Never say that anything was tested or verified."
    )


_BLOCK_KEYS = {"PATCH": "patch", "TESTS": "tests", "PR_BODY": "prBody"}
# Models vary the markers (END FIND, SEARCH, XML closing tags), so they are read line by line.
_MARKER = re.compile(
    r"^[ \t]*(?:(?P<arrows><{3,})[ \t]*(?P<end>END(?:[ _]+|\b)|/)?(?P<name>EDIT|FIND|SEARCH|REPLACE|PATCH|TESTS|PR_BODY)?"
    r"(?![A-Za-z_])[ \t:]*(?P<arg>.*?)[ \t>]*|</(?P<xml>EDIT|FIND|SEARCH|REPLACE|PATCH|TESTS|PR_BODY)>[ \t]*|>{5,} REPLACE)$"
)


def _unfence(body: str) -> str:
    fenced = re.fullmatch(r"\n*```[\w+-]*\n(.*?\n)?```\n*", body, re.DOTALL)
    return (fenced.group(1) or "") if fenced else body


def _split_reply(text: str, cut_off: bool) -> tuple[dict[str, Any], str]:
    """The marked blocks of a reply, and whatever lies outside them."""
    blocks: dict[str, Any] = {}
    edits: list[tuple[str, str, str]] = []
    outside: list[str] = []
    state = path = ""
    find: str | None = None
    buffer: list[str] = []
    conflict_style = False

    def close() -> None:
        nonlocal state, path, find, buffer
        body = _unfence("".join(f"{line}\n" for line in buffer))
        if state == "find":
            find = body
        elif state == "replace" and find is not None:
            edits.append((path, find, body))
            find = None
        elif state == "path":
            path = next((line.strip() for line in buffer if line.strip()), path)
        elif state in _BLOCK_KEYS and body.strip("\n"):
            blocks[_BLOCK_KEYS[state]] = body.strip("\n")
        state, buffer = "", []

    for line in text.split("\n"):
        if state == "find" and conflict_style and line.strip() == "=======":
            close()
            state = "replace"
            continue
        marker = _MARKER.match(line)
        name = (marker.group("name") or "") if marker else ""
        is_end = marker is not None and (not marker.group("arrows") or bool(marker.group("end")))
        if not marker or (not name and not is_end):
            (buffer if state else outside).append(line)
            continue
        if is_end:
            close()
            continue
        argument = marker.group("arg").strip().removeprefix("path=").strip("\"'` ")
        if name == "EDIT":
            close()
            path, find = argument, None
            state = "" if argument else "path"
        elif name in ("FIND", "SEARCH"):
            close()
            conflict_style = len(marker.group("arrows")) >= 5
            path = argument or path
            state = "find"
        elif name == "REPLACE":
            close()
            state = "replace"
        else:
            close()
            state = name
    if not cut_off:
        close()
    if edits:
        blocks["edits"] = edits
    return blocks, "\n".join(outside)


def parse_analysis_reply(raw: str, cut_off: bool = False) -> dict[str, Any]:
    """Read the JSON part and the plain-text blocks around it.

    With ``cut_off`` the reply hit its length limit, so a block that runs to the end is dropped.
    """
    text = re.sub(r"<think>.*?</think>", "", raw or "", flags=re.DOTALL | re.IGNORECASE)
    blocks, outside = _split_reply(text.replace("\r\n", "\n"), cut_off)
    if "{" not in outside and "edits" in blocks:
        return blocks  # the reply to a request for edits only
    return {**extract_json_object(outside), **blocks}


def build_edit_prompt(sources: dict[str, str], issue_text: str, plan: Any, problems: list[str]) -> str:
    """A second, narrower request for the code change alone."""
    code = "".join(f"===== {path} =====\n{content}\n===== end of {path} =====\n" for path, content in sources.items())
    steps = "\n".join(f"- {step}" for step in plan) if isinstance(plan, list) else str(plan or "")
    return (
        "Write the code change that fixes this GitHub issue.\n\n"
        f'ISSUE:\n"""\n{issue_text[:8000]}\n"""\n\nPLAN:\n{steps}\n\nSOURCE FILES:\n{code}\n'
        f"A first attempt could not be used: {' '.join(problems)[:600]}\n\n"
        "Reply with EDIT blocks only, with no JSON and no explanation, in exactly this form:\n"
        f"{_EDIT_FORMAT}"
    )


_EDIT_FORMAT = (
    "<<<EDIT path/of/file>>>\n"
    "<<<FIND>>>\n"
    "lines copied exactly from the source file, with their indentation, enough to be unique\n"
    "<<<REPLACE>>>\n"
    "the new lines\n"
    "<<<END EDIT>>>\n"
    "Use one EDIT block per place you change and change as little as possible. For a new file, leave FIND empty.\n"
)


def honest_pr_body(body: str, issue_number: int) -> str:
    """The model's What, Why and How, with testing left for the contributor to fill in."""
    text = re.sub(
        r"^#{1,4}[ \t]*(?:Testing|Tests|Checklist)\b.*?(?=^#{1,4}[ \t]|\Z)", "", body.replace("\r\n", "\n"),
        flags=re.DOTALL | re.MULTILINE | re.IGNORECASE,
    )
    text = re.sub(rf"^(?:Fixes|Closes|Resolves) #{issue_number}\b.*$", "", text, flags=re.MULTILINE | re.IGNORECASE)
    return (
        f"{text.strip()}\n\n## Testing\n- [ ] Ran the project's tests\n\n"
        f"## Checklist\n- [ ] Tests added/updated\n- [ ] Docs updated\n\nFixes #{issue_number}"
    )


def extract_json_object(raw: str) -> dict[str, Any]:
    import ast
    import json

    text = (raw or "").strip()
    if not text:
        raise ValueError("empty response")

    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE).strip()

    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL | re.IGNORECASE)
    if fence_match:
        text = fence_match.group(1).strip()

    candidates = [text]
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        candidates.append(text[start : end + 1])

    last_err: Exception | None = None
    for candidate in candidates:
        try:
            parsed = json.loads(candidate, strict=False)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError as exc:
            last_err = exc
            try:
                parsed = ast.literal_eval(candidate)
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                pass

    if last_err is not None:
        raise ValueError(f"{last_err} (preview: {text[:160]!r})") from last_err
    raise ValueError("Model response did not contain a valid JSON object")


def _invoke_llm_for_analysis(
    prompt: str,
    provider: str = "nvidia",
    model: str | None = None,
) -> dict[str, Any]:
    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

    from aegis_os.kernel.llm import get_llm

    try:
        llm = get_llm(provider=provider, model=model, role="CTO", max_tokens=16384, thinking=False)
    except Exception:
        llm = get_llm(provider=provider, model=model, max_tokens=16384, thinking=False)

    messages = [
        SystemMessage(
            content=(
                "You are PR Pilot, AegisOS's senior open-source maintainer assistant. "
                "Reply in exactly the requested format."
            )
        ),
        HumanMessage(content=prompt),
    ]

    content, cut_off = _ask(llm, messages)
    try:
        return _keep_if_no_change(parse_analysis_reply(content, cut_off), content)
    except ValueError as exc:
        logger.warning("Unreadable model reply, asking once more: %s", exc)
        messages += [
            AIMessage(content=content),
            HumanMessage(
                content=f"That reply could not be read ({str(exc)[:200]}). "
                "Send the whole answer again in exactly the requested format."
            ),
        ]
    content, cut_off = _ask(llm, messages)
    try:
        return _keep_if_no_change(parse_analysis_reply(content, cut_off), content)
    except ValueError as exc:
        logger.warning("Second model reply was unreadable too: %s", exc)
        raise ValueError("The model's reply could not be read. Please analyze the issue again.") from exc


def _keep_if_no_change(data: dict[str, Any], content: str) -> dict[str, Any]:
    if not data.get("edits") and not data.get("patch"):
        try:
            LAST_REPLY.parent.mkdir(parents=True, exist_ok=True)
            LAST_REPLY.write_text(content, encoding="utf-8")
            logger.warning("The model sent no code change. Its reply is in %s", LAST_REPLY)
        except OSError as exc:
            logger.debug("Could not save the model reply: %s", exc)
    return data


def _ask(llm: Any, messages: list[Any]) -> tuple[str, bool]:
    """The reply text, and whether it stopped because it reached the length limit."""
    if hasattr(llm, "complete"):
        result = llm.complete(messages)
        reply = getattr(result, "message", result)
    elif hasattr(llm, "invoke_chat"):
        reply = llm.invoke_chat(messages)
    else:
        reply = llm.invoke(messages)
    content = getattr(reply, "content", reply)

    if isinstance(content, list):
        content = "".join(
            part.get("text", "") if isinstance(part, dict) else str(part) for part in content
        )
    if not str(content or "").strip():
        raise ValueError(
            "The model sent back an empty answer. Analyze again, or paste only the part of the code that matters."
        )
    metadata = getattr(reply, "response_metadata", None) or {}
    return str(content), metadata.get("finish_reason") == "length"


def _analyze_with_code(
    caller: Any,
    prompt_for: Any,
    client: Any,
    repository: tuple[str, str, str],
    issue_text: str,
    provider: str,
    model: str | None,
) -> tuple[dict[str, Any], list[str], list[str]]:
    """Ask the model with the real files in front of it, and build the patch from its edits."""
    owner, repo, branch = repository

    def ask(prompt: str) -> dict[str, Any]:
        data = caller(prompt, provider=provider, model=model)
        if not isinstance(data, dict):
            raise ValueError("empty response")
        return data

    tree: list[str] = []
    if client is not None and hasattr(client, "list_files"):
        try:
            tree = client.list_files(owner, repo, branch)
        except Exception as exc:
            logger.warning("Could not list the files of %s/%s: %s", owner, repo, exc)

    names = _files_to_read(issue_text, tree)
    sources = read_sources(client, owner, repo, branch, tree, names) if tree else {}
    data = ask(prompt_for(sources))
    if not sources and tree:
        # The issue named no file, so read the ones the first answer points at and ask again.
        affected = data.get("affected")
        sources = read_sources(client, owner, repo, branch, tree, affected if isinstance(affected, list) else [])
        if sources:
            try:
                data = ask(prompt_for(sources))
            except Exception as exc:
                logger.warning("The second pass with source files failed: %s", exc)
                sources = {}
    if not sources:
        data.pop("edits", None)
        return data, [], tree

    def usable(value: Any) -> list[tuple[str, str, str]]:
        return [edit for edit in value if isinstance(edit, tuple)] if isinstance(value, list) else []

    edits = usable(data.pop("edits", []))
    # A name such as pipeline.py can fit several files, so read the one the model actually changed.
    unread = [path for path, find, _ in edits if find.strip() and path in tree and path not in sources]
    if unread:
        sources.update(read_sources(client, owner, repo, branch, tree, unread))
    patch, problems = apply_edits(sources, tree, edits)
    if problems:
        logger.warning("No usable change yet, asking for the edits alone: %s", "; ".join(problems))
        try:
            retry_edits = usable(ask(build_edit_prompt(sources, issue_text, data.get("plan"), problems)).get("edits"))
            retry_patch, retry_problems = apply_edits(sources, tree, retry_edits)
            if not retry_problems or (retry_edits and not edits):
                edits, patch, problems = retry_edits, retry_patch, retry_problems
        except Exception as exc:
            logger.warning("The request for the edits failed: %s", exc)
    if not problems:
        data["patch"] = patch
    else:
        data["patch"] = describe_edits(edits) if edits else ""
        risks = data.get("risks")
        note = (
            "The changes below could not be turned into a patch that applies. Make them by hand and check each one. "
            f"Why: {' '.join(problems[:2])}"
            if edits
            else "The model did not send a code change. Analyze the issue again."
        )
        data["risks"] = [note, *(risks if isinstance(risks, list) else [])]
    return data, list(sources), tree


def _files_to_read(issue_text: str, tree: list[str]) -> list[str]:
    """The files the issue names, plus the ones that usually go with them."""
    names = mentioned_paths(issue_text)
    if "pyproject.toml" in names:
        names.insert(0, "setup.py")
    if re.search(r"github actions|workflow", issue_text, re.IGNORECASE):
        workflows = [path for path in tree if path.startswith(".github/workflows/")]
        names += sorted(workflows, key=lambda path: not re.search(r"release|publish|test", path))[:1]
    return names


def analyze_pr_issue(
    issue_url: str,
    github_username: str | None = None,
    issue_text: str | None = None,
    provider: str = "nvidia",
    model: str | None = None,
    github_client: GitHubIntegration | None = None,
    llm_caller: Any | None = None,
) -> PRPilotResult:
    parsed = parse_github_issue_url(issue_url)
    if not parsed:
        raise ValueError(
            "Paste a full GitHub issue URL, e.g. https://github.com/owner/repo/issues/123"
        )
    owner, repo, issue_number = parsed
    me = sanitize_username(github_username)
    text = (issue_text or "").strip()
    fetched_from_github = False
    fetch_problem = ""
    default_branch = "main"
    gh = None
    issue: Any = None

    if not text:
        gh = github_client or GitHubIntegration()
        try:
            issue = gh.fetch_issue(issue_url)
            parts = [f"# {issue.title}", "", issue.body]
            if issue.comments:
                parts.extend(["", "## Comments", *issue.comments])
            candidate_text = "\n".join(parts).strip()
            # Treat as fetched only when GitHub returned real content, not fallback text.
            if not candidate_text.startswith(f"# Resolve issue #{issue_number} in {owner}/{repo}"):
                text = candidate_text
                fetched_from_github = True
                branch_name = gh.fetch_default_branch(owner, repo)
                if isinstance(branch_name, str) and is_safe_branch(branch_name):
                    default_branch = branch_name
            else:
                reason = getattr(gh, "last_fetch_error", "")
                fetch_problem = reason if isinstance(reason, str) else ""
        except Exception as exc:
            logger.warning("GitHub auto-fetch failed for %s: %s", issue_url, exc)
            fetch_problem = "The server could not read the issue from GitHub."

    ai_data: dict[str, Any] | None = None
    ai_error = ""
    files_read: list[str] = []
    tree: list[str] = []

    if not text:
        ai_error = " ".join(
            part for part in (fetch_problem, "Paste the issue text to get an analysis and patch.") if part
        )
    else:
        caller = llm_caller or _invoke_llm_for_analysis

        def prompt_for(sources: dict[str, str]) -> str:
            return build_analysis_prompt(owner, repo, issue_number, issue_url.strip(), text, sources)

        try:
            ai_data, files_read, tree = _analyze_with_code(
                caller,
                prompt_for,
                gh if fetched_from_github else None,
                (owner, repo, default_branch),
                text,
                provider,
                model,
            )
        except Exception as exc:
            ai_error = str(exc) or type(exc).__name__
            logger.warning("PR Pilot LLM analysis failed for %s: %s", issue_url, ai_error)

    a = ai_data or {}
    branch = slugify_branch(a.get("branch"), issue_number)
    commit = str(a.get("commit") or f"fix: resolve issue #{issue_number}").strip()
    pr_title = str(a.get("prTitle") or f"Fix: resolve issue #{issue_number}").strip()
    patch_text = str(a.get("patch") or "")
    notes = issue_warnings(issue, me) if fetched_from_github else []
    notes += unchecked_test_warnings(str(a.get("tests") or ""))
    notes += action_warnings(patch_text, gh if fetched_from_github else None)

    if a.get("prBody") and ("diff --git" in patch_text or "--- " in patch_text):
        pr_body = honest_pr_body(str(a["prBody"]), issue_number)
    else:
        # Without a patch the model's description would claim changes that do not exist.
        why = str(a.get("rootCause") or "").strip()
        pr_body = (
            f"## What\nAddresses #{issue_number}.\n\n"
            f"## Why\n{why}\n\n## How\n_Describe the change you made._\n\n## Testing\n- [ ] Ran the project's tests\n\n"
            f"## Checklist\n- [ ] Tests added/updated\n- [ ] Docs updated\n\nFixes #{issue_number}"
        )

    guide = build_pr_guide(owner, repo, issue_number, me, branch, commit, default_branch, contributing_path(tree))

    return PRPilotResult(
        owner=owner,
        repo=repo,
        issue_number=issue_number,
        issue_url=issue_url.strip(),
        github_username=me,
        analysis=ai_data,
        guide=guide,
        branch=branch,
        commit=commit,
        pr_title=pr_title,
        pr_body=pr_body,
        ai_error=ai_error,
        fetched_from_github=fetched_from_github,
        default_branch=default_branch,
        files_read=files_read,
        warnings=notes,
    )


def _keep_workspaces_setting() -> int:
    raw = os.getenv(KEEP_WORKSPACES_ENV, "").strip()
    try:
        return max(0, int(raw)) if raw else DEFAULT_KEEP_WORKSPACES
    except ValueError:
        return DEFAULT_KEEP_WORKSPACES


def prune_pr_pilot_workspaces(
    keep: int | None = None, finished: Path | None = None, now: float | None = None
) -> list[str]:
    """Delete oldest clones past the retention cap while sparing live in-flight ones."""
    from aegis_os.workspace.repo_manager import _reset_dir

    keep_count = _keep_workspaces_setting() if keep is None else max(0, keep)
    if not WORKSPACES_DIR.is_dir():
        return []
    clock = time.time() if now is None else now
    own = finished.resolve() if finished is not None else None

    clones: list[tuple[float, Path]] = []
    for path in WORKSPACES_DIR.glob(f"{WORKSPACE_PREFIX}*"):
        try:
            if path.is_dir() and not path.is_symlink():
                clones.append((path.stat().st_mtime, path))
        except OSError:
            continue
    clones.sort(key=lambda item: item[0], reverse=True)

    removed: list[str] = []
    for index, (modified, path) in enumerate(clones):
        if index < keep_count:
            continue
        if path.resolve() != own and clock - modified < IN_FLIGHT_GRACE_SECONDS:
            continue
        try:
            _reset_dir(path)
            path.rmdir()
        except OSError as exc:
            logger.warning("Could not remove old PR Pilot workspace %s: %s", path.name, exc)
            continue
        removed.append(path.name)
    return removed


def _patch_text(patch: str) -> str:
    """The patch ending in exactly one newline of its own kind.

    Its last line may be a blank context line, so spaces and CRLF endings must survive.
    """
    text = (patch or "").lstrip()
    if not text:
        return ""
    return re.sub(r"(\r?\n)(?:\r?\n)+\Z", r"\1", text) if text.endswith("\n") else f"{text}\n"


def execute_pr_pilot(
    issue_url: str,
    github_username: str = "",
    branch: str = "",
    commit_message: str = "",
    pr_title: str = "",
    pr_body: str = "",
    patch: str = "",
    tests: str = "",
    summary: str = "",
    root_cause: str = "",
    affected_files: list[str] | None = None,
) -> dict[str, Any]:
    import subprocess

    from langchain_core.messages import HumanMessage, SystemMessage

    from aegis_os.kernel.llm import get_llm
    from aegis_os.kernel.providers import ProviderRouter
    from aegis_os.workspace.repo_manager import _reset_dir

    parsed_issue = parse_github_issue_url(issue_url)
    if parsed_issue is None:
        raise ValueError("A valid GitHub issue or pull request URL is required.")
    owner, repo, issue_num = parsed_issue
    branch_name = branch.strip() or slugify_branch(pr_title or f"fix-issue-{issue_num}", issue_num)
    if not is_safe_branch(branch_name):
        raise ValueError("Branch names may use letters, digits, '.', '_', '-' and '/', and must start with a letter or digit.")
    github_username = (github_username or "").strip()
    if github_username and not _GITHUB_LOGIN_RE.match(github_username):
        raise ValueError("That is not a valid GitHub username.")
    ws = WORKSPACES_DIR / f"{WORKSPACE_PREFIX}{owner}-{repo}-{issue_num}"
    ws.parent.mkdir(parents=True, exist_ok=True)
    _reset_dir(ws)

    clone_url = f"https://github.com/{owner}/{repo}.git"
    subprocess.run(
        ["git", "-c", "core.longpaths=true", "clone", "--depth", "1", clone_url, str(ws)],
        check=True, capture_output=True, text=True, timeout=180,
    )
    head = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=ws, capture_output=True, text=True)
    base_branch = head.stdout.strip() if is_safe_branch(head.stdout.strip()) else "main"
    subprocess.run(["git", "checkout", "-B", branch_name], cwd=ws, check=True, capture_output=True, text=True)

    applied = False
    clean_patch = _patch_text(patch)
    if clean_patch and ("diff --git" in clean_patch or "--- " in clean_patch):
        proc = subprocess.run(
            ["git", "apply", "--whitespace=nowarn", "--recount"],  # all or nothing: no .rej files
            cwd=ws, input=clean_patch.encode("utf-8"), capture_output=True,  # bytes: text mode rewrites newlines
        )
        if proc.returncode == 0:
            applied = True

    if not applied:
        # Fallback: edit affected files in one LLM pass without a blind search loop.
        # File names come from the request (and from a language model), so never leave the clone.
        candidates = [f for f in (affected_files or []) if resolve_inside(ws, f) is not None]
        if candidates:
            llm = get_llm(role="DEV", max_tokens=8192)
            for rel in candidates[:3]:
                fp = resolve_inside(ws, rel)
                if fp is None:
                    continue
                content = fp.read_text(encoding="utf-8", errors="replace")
                if len(content) > 40000:
                    continue
                prompt = (
                    f"Update ONLY `{rel}` to fix GitHub issue #{issue_num}.\n"
                    f"Summary: {summary}\nRoot cause: {root_cause}\n"
                    f"Proposed patch reference:\n{clean_patch[:4000]}\n\n"
                    f"Return ONLY the complete updated file content inside a single ``` block, or NO_CHANGES if unchanged.\n\n"
                    f"Current `{rel}`:\n```\n{content}\n```"
                )
                messages = [
                    SystemMessage(content="You are a precise code editor. Output only the updated file inside ``` fences."),
                    HumanMessage(content=prompt),
                ]
                if isinstance(llm, ProviderRouter):
                    response = llm.complete(messages).message
                else:
                    response = llm.invoke(messages)
                raw = str(getattr(response, "content", "") or "")
                if "NO_CHANGES" not in raw and "```" in raw:
                    parts = raw.split("```")
                    if len(parts) >= 3:
                        body = parts[1]
                        if "\n" in body and not body.startswith("\n"):
                            body = body.split("\n", 1)[1]
                        else:
                            body = body.lstrip("\n")
                        if body.strip():
                            fp.write_text(body, encoding="utf-8")
                            applied = True

    status_proc = subprocess.run(["git", "status", "--porcelain"], cwd=ws, capture_output=True, text=True)
    changed = [line[3:].strip() for line in status_proc.stdout.splitlines() if line.strip()]

    tests_output = ""
    py_files = [f for f in changed if f.endswith(".py") and (ws / f).is_file()]
    if py_files:
        # Parse only. py_compile would leave __pycache__ files that "git add -A" then commits.
        check = "import sys\nfor f in sys.argv[1:]: compile(open(f, 'rb').read(), f, 'exec')"
        chk = subprocess.run([sys.executable, "-I", "-c", check, *py_files], cwd=ws, capture_output=True, text=True)
        tests_output += f"syntax check exit={chk.returncode}\n{chk.stdout}{chk.stderr}".strip() + "\n"

    if not changed:
        return {
            "status": "NO_CHANGES",
            "workspace_path": str(ws.resolve()),
            "branch": branch_name,
            "commit_sha": "",
            "changed_files": [],
            "tests_output": tests_output.strip(),
            "pr_url": None,
            "message": "Patch could not be auto-applied to the repository; workspace cloned for manual review.",
        }

    subprocess.run(["git", "config", "user.name", github_username or "AegisOS PR Pilot"], cwd=ws, capture_output=True)
    subprocess.run(["git", "config", "user.email", f"{github_username or 'aegis-bot'}@users.noreply.github.com"], cwd=ws, capture_output=True)
    subprocess.run(["git", "add", "-A"], cwd=ws, check=True, capture_output=True)
    msg = (commit_message or pr_title or f"Fix #{issue_num}").strip()
    if f"#{issue_num}" not in msg:
        msg = f"{msg}\n\nFixes #{issue_num}"
    subprocess.run(["git", "commit", "-m", msg], cwd=ws, check=True, capture_output=True, text=True)
    sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ws, capture_output=True, text=True).stdout.strip()

    pr_url = None
    publish_note = " No pull request was opened: it needs GITHUB_TOKEN on the server and your GitHub username."
    token = os.getenv("GITHUB_TOKEN", "").strip()
    if token and github_username:
        fork_remote = f"https://{token}@github.com/{github_username}/{repo}.git"
        # No `-u`: it would write this token-bearing URL into the clone's .git/config.
        push = subprocess.run(["git", "push", fork_remote, branch_name, "--force-with-lease"], cwd=ws, capture_output=True, text=True)
        if push.returncode == 0:
            try:
                from aegis_os.integrations.github import GitHubIntegration
                gh = GitHubIntegration(token=token)
                pr_url = gh.create_or_update_pr(
                    owner=owner,
                    repo=repo,
                    head_branch=f"{github_username}:{branch_name}",
                    base_branch=base_branch,
                    title=pr_title or f"Fix #{issue_num}",
                    body=pr_body or f"Fixes #{issue_num}",
                )
                publish_note = ""
            except Exception as exc:
                logger.warning("PR creation failed: %s", redact(str(exc), token))
                publish_note = " The branch was pushed, but GitHub did not open the pull request."
        else:
            reason = redact((push.stderr or "").strip(), token).splitlines()
            publish_note = f" Push to your fork failed{': ' + reason[-1] if reason else ''}."

    return {
        "status": "PR_OPENED" if pr_url else "COMMITTED_LOCAL",
        "workspace_path": str(ws.resolve()),
        "branch": branch_name,
        "commit_sha": sha,
        "changed_files": changed,
        "tests_output": tests_output.strip(),
        "pr_url": pr_url,
        "message": f"Committed {len(changed)} file(s) on branch {branch_name} ({sha}).{publish_note}",
    }
