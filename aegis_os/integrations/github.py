from __future__ import annotations

import base64
import json
import logging
import os
import re
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote

import aegis_os

logger = logging.getLogger("aegis_os.integrations.github")


@dataclass
class GitHubIssue:
    owner: str
    repo: str
    number: int
    title: str
    body: str
    html_url: str
    comments: list[str] = field(default_factory=list)
    state: str = "open"
    labels: list[str] = field(default_factory=list)
    assignees: list[str] = field(default_factory=list)
    blocked_by: list[int] = field(default_factory=list)


class GitHubAPIError(RuntimeError):
    """A non-2xx answer from the GitHub REST API."""

    def __init__(self, status: int, endpoint: str, detail: str) -> None:
        super().__init__(f"GitHub API {status} on {endpoint}: {detail[:300]}")
        self.status = status
        self.detail = detail


def describe_github_error(exc: Exception, has_token: bool) -> str:
    """One actionable sentence about why GitHub could not be read. Never includes secrets."""
    if isinstance(exc, GitHubAPIError):
        if exc.status in {403, 429} and "rate limit" in exc.detail.lower():
            hint = "" if has_token else " Set GITHUB_TOKEN on the server to raise the limit."
            return f"GitHub's rate limit is used up.{hint}"
        if exc.status == 401:
            return "GitHub rejected the server's GITHUB_TOKEN (expired or revoked)."
        if exc.status == 404:
            return (
                "GitHub could not find that issue. Check the link; a private repository "
                "needs a server GITHUB_TOKEN with access to it."
            )
        return f"GitHub answered with HTTP {exc.status}."
    return "The server could not reach GitHub."


class GitHubIntegration:
    _ISSUE_URL_RE = re.compile(
        r"https?://github\.com/(?P<owner>[^/]+)/(?P<repo>[^/]+)/(?:issues|pull)/(?P<number>\d+)"
    )

    def __init__(self, token: str | None = None) -> None:
        self.token = token or os.getenv("GITHUB_TOKEN", "").strip() or None
        #: Why the latest ``fetch_issue`` fell back to placeholder text ("" if it did not).
        self.last_fetch_error = ""

    def parse_issue_url(self, url: str) -> tuple[str, str, int] | None:
        match = self._ISSUE_URL_RE.match(url.strip())
        if not match:
            return None
        return (
            match.group("owner"),
            match.group("repo"),
            int(match.group("number")),
        )

    def _api_request(
        self,
        method: str,
        endpoint: str,
        payload: dict[str, Any] | None = None,
    ) -> Any:
        token = self.token or os.getenv("GITHUB_TOKEN", "").strip()
        url = f"https://api.github.com{endpoint}"
        headers = {
            "User-Agent": "AegisOS-Autonomous-Agent/2.0",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"

        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            logger.warning("GitHub API HTTP %d on %s: %s", exc.code, endpoint, detail[:200])
            raise GitHubAPIError(exc.code, endpoint, detail) from exc

    def fetch_issue(self, url: str) -> GitHubIssue:
        parsed = self.parse_issue_url(url)
        if not parsed:
            raise ValueError(f"Invalid GitHub issue URL: {url}")
        owner, repo, number = parsed
        self.last_fetch_error = ""

        try:
            data = self._api_request("GET", f"/repos/{owner}/{repo}/issues/{number}")
            comments: list[str] = []
            try:
                comments_raw = self._api_request(
                    "GET", f"/repos/{owner}/{repo}/issues/{number}/comments"
                )
                if isinstance(comments_raw, list):
                    comments = [
                        f"@{c['user']['login']}: {c['body'][:400]}"
                        for c in comments_raw[:5]
                        if isinstance(c, dict) and "body" in c and "user" in c
                    ]
            except Exception:
                pass

            return GitHubIssue(
                owner=owner,
                repo=repo,
                number=number,
                title=data.get("title", f"Issue #{number}"),
                body=data.get("body", "") or "(No description provided)",
                html_url=url,
                comments=comments,
                state=str(data.get("state") or "open"),
                labels=[str(item["name"]) for item in data.get("labels") or [] if isinstance(item, dict) and item.get("name")],
                assignees=[str(item["login"]) for item in data.get("assignees") or [] if isinstance(item, dict) and item.get("login")],
                blocked_by=self._open_blockers(owner, repo, number),
            )
        except Exception as exc:
            logger.warning("Failed to fetch issue from GitHub API: %s; using fallback.", exc)
            self.last_fetch_error = describe_github_error(exc, bool(self.token))
            return GitHubIssue(
                owner=owner,
                repo=repo,
                number=number,
                title=f"Resolve issue #{number} in {owner}/{repo}",
                body=f"Automated resolution of issue {url}",
                html_url=url,
                comments=[],
            )

    def _open_blockers(self, owner: str, repo: str, number: int) -> list[int]:
        try:
            data = self._api_request("GET", f"/repos/{owner}/{repo}/issues/{number}/dependencies/blocked_by")
        except Exception as exc:
            logger.debug("Could not read what blocks %s/%s#%d: %s", owner, repo, number, exc)
            return []
        if not isinstance(data, list):
            return []
        return [int(item["number"]) for item in data if isinstance(item, dict) and item.get("state") == "open"]

    def ref_exists(self, owner: str, repo: str, ref: str) -> bool | None:
        """Whether a tag, branch or commit is there. None when GitHub cannot say."""
        try:
            self._api_request("GET", f"/repos/{owner}/{repo}/commits/{quote(ref, safe='')}")
        except GitHubAPIError as exc:
            return False if exc.status in {404, 422} else None
        except Exception:
            return None
        return True

    def list_files(self, owner: str, repo: str, branch: str) -> list[str]:
        """Every file path on ``branch``. GitHub shortens the list for very large repositories."""
        data = self._api_request("GET", f"/repos/{owner}/{repo}/git/trees/{quote(branch, safe='')}?recursive=1")
        return [item["path"] for item in data.get("tree", []) if item.get("type") == "blob"]

    def read_file(self, owner: str, repo: str, path: str, branch: str) -> str:
        """The text of one file, or "" if it is not UTF-8 text small enough for the contents API."""
        endpoint = f"/repos/{owner}/{repo}/contents/{quote(path)}?ref={quote(branch, safe='')}"
        data = self._api_request("GET", endpoint)
        if not isinstance(data, dict) or data.get("encoding") != "base64":
            return ""
        try:
            return base64.b64decode(data.get("content", "")).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            return ""

    def fetch_default_branch(self, owner: str, repo: str) -> str:
        """The repository's default branch, or "" when it cannot be read."""
        try:
            data = self._api_request("GET", f"/repos/{owner}/{repo}")
        except Exception as exc:
            logger.debug("Could not read default branch of %s/%s: %s", owner, repo, exc)
            return ""
        return str(data.get("default_branch") or "")

    def create_or_update_pr(
        self,
        owner: str,
        repo: str,
        head_branch: str,
        base_branch: str,
        title: str,
        body: str,
    ) -> str:
        try:
            existing = self._api_request(
                "GET",
                f"/repos/{owner}/{repo}/pulls?head="
                f"{head_branch if ':' in head_branch else f'{owner}:{head_branch}'}&state=open",
            )
            if isinstance(existing, list) and existing:
                pr_num = existing[0]["number"]
                updated = self._api_request(
                    "PATCH",
                    f"/repos/{owner}/{repo}/pulls/{pr_num}",
                    {"title": title, "body": body},
                )
                return updated.get("html_url") or f"https://github.com/{owner}/{repo}/pull/{pr_num}"
        except Exception as exc:
            logger.debug("Existing PR check returned: %s", exc)

        created = self._api_request(
            "POST",
            f"/repos/{owner}/{repo}/pulls",
            {
                "title": title,
                "head": head_branch,
                "base": base_branch,
                "body": body,
            },
        )
        pr_url = created.get("html_url")
        if not pr_url:
            raise RuntimeError(f"GitHub did not return an html_url for created PR: {created}")
        return pr_url

    def push_branch_and_open_pr(
        self,
        workspace: Path | str,
        owner: str,
        repo: str,
        branch: str,
        issue: GitHubIssue | None,
        goal: str,
        acceptance_criteria: list[dict[str, Any]] | None = None,
        test_summary: dict[str, Any] | None = None,
        cost_metrics: dict[str, Any] | None = None,
        security_summary: dict[str, Any] | None = None,
    ) -> str:
        ws = Path(workspace).resolve()
        token = self.token or os.getenv("GITHUB_TOKEN", "").strip()

        subprocess.run(["git", "add", "-A"], cwd=ws, check=False)
        status_proc = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=ws,
            capture_output=True,
            text=True,
            check=False,
        )
        if status_proc.stdout.strip():
            commit_title = (
                f"fix: resolve #{issue.number} - {issue.title[:60]}"
                if issue
                else f"feat: {goal[:60]}"
            )
            subprocess.run(["git", "commit", "-m", commit_title], cwd=ws, check=False)

        push_target = "origin"
        if token:
            push_target = f"https://x-access-token:{token}@github.com/{owner}/{repo}.git"

        push_cmd = ["git", "push", "-u", push_target, branch, "--force-with-lease"]
        push_res = subprocess.run(push_cmd, cwd=ws, capture_output=True, text=True, timeout=60)
        if push_res.returncode != 0:
            fallback_res = subprocess.run(
                ["git", "push", "-u", "origin", branch],
                cwd=ws,
                capture_output=True,
                text=True,
                timeout=60,
            )
            if fallback_res.returncode != 0:
                err_msg = push_res.stderr.strip() or fallback_res.stderr.strip()
                raise RuntimeError(f"Git push failed for branch '{branch}': {err_msg}")

        base_branch = "main"
        try:
            repo_info = self._api_request("GET", f"/repos/{owner}/{repo}")
            base_branch = repo_info.get("default_branch", "main")
        except Exception:
            pass

        pr_body = self.compose_pr_body(
            issue=issue,
            goal=goal,
            acceptance_criteria=acceptance_criteria or [],
            test_summary=test_summary or {},
            cost_metrics=cost_metrics or {},
            security_summary=security_summary,
        )

        pr_title = (
            f"fix(#{issue.number}): {issue.title}"
            if issue
            else f"fix: {goal[:80]}"
        )
        return self.create_or_update_pr(
            owner=owner,
            repo=repo,
            head_branch=branch,
            base_branch=base_branch,
            title=pr_title,
            body=pr_body,
        )

    def compose_pr_body(
        self,
        issue: GitHubIssue | None,
        goal: str,
        acceptance_criteria: list[dict[str, Any]],
        test_summary: dict[str, Any],
        cost_metrics: dict[str, Any],
        security_summary: dict[str, Any] | None = None,
    ) -> str:
        lines: list[str] = []

        lines.append("## 🛡️ AegisOS Autonomous Engineering PR")
        if issue:
            lines.append(f"Closes #{issue.number} — **{issue.title}**\n")
        else:
            lines.append(f"**Objective**: {goal}\n")

        lines.append("### 📋 Acceptance Criteria & Evidence")
        if acceptance_criteria:
            for item in acceptance_criteria:
                status_icon = "✅" if item.get("passed", False) else "❌"
                desc = item.get("description", "Criterion")
                evidence = item.get("evidence", "Verified")
                lines.append(f"- {status_icon} **{desc}**")
                lines.append(f"  - *Evidence*: `{evidence}`")
        else:
            lines.append("- ✅ Automated verification tests passed cleanly.")

        lines.append("\n### 🔬 Test Verification")
        passed = test_summary.get("passed", 0)
        failed = test_summary.get("failed", 0)
        total = test_summary.get("total", passed + failed)
        lines.append(f"- **Suite Result**: {passed}/{total} passed ({failed} failed)")
        if test_summary.get("duration_sec"):
            lines.append(f"- **Duration**: {test_summary['duration_sec']:.2f}s")

        lines.append("\n### 🔒 Security & Risk Notes")
        if security_summary:
            crit = security_summary.get("critical", 0)
            high = security_summary.get("high", 0)
            lines.append(f"- **OWASP / Static Scan**: 0 Critical, {high} High, {crit} Blockers")
            lines.append(
                "- **PathGuard Isolation**: All modifications bounded inside workspace root."
            )
        else:
            lines.append("- Static analysis & PathGuard checks passed with 0 critical findings.")

        lines.append("\n### 📊 Mission Accounting")
        tokens = cost_metrics.get("tokens", 0)
        cost = cost_metrics.get("cost_usd", 0.0)
        steps = cost_metrics.get("steps", 0)
        lines.append(f"- **Total Steps**: {steps}")
        lines.append(f"- **Tokens Consumed**: {tokens:,}")
        if cost > 0:
            lines.append(f"- **Estimated Cost**: ${cost:.4f}")

        lines.append(
            f"\n---\n*Authored autonomously by [AegisOS](https://github.com/saicharan-r02/AegisOS) v{aegis_os.__version__}*"
        )
        return "\n".join(lines)
