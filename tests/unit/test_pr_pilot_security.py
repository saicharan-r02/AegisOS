"""Access control and input safety for the PR Pilot execute pipeline."""

from __future__ import annotations

import io
import urllib.error
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from aegis_os import api, pr_pilot
from aegis_os.api import app, init_app
from aegis_os.integrations.github import GitHubAPIError, GitHubIntegration, describe_github_error

ISSUE_URL = "https://github.com/octo/demo/issues/7"


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("AEGIS_API_TOKEN", "AEGIS_PR_PILOT_TOKEN", "GITHUB_TOKEN"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def executed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Replace the real pipeline and record whether it was reached."""
    calls: list[dict[str, Any]] = []

    def fake(**kwargs: Any) -> dict[str, Any]:
        calls.append(kwargs)
        return {"status": "COMMITTED_LOCAL", "workspace_path": str(tmp_path / "ws"), "branch": "b"}

    monkeypatch.setattr(api, "_execute_and_prune", fake)
    monkeypatch.setattr(api, "submit_execution_save", lambda *a, **k: None)
    init_app(tmp_path / "security.db")
    return calls


def _execute(client: TestClient, headers: dict[str, str] | None = None) -> int:
    return client.post("/api/pr-pilot/execute", json={"issue_url": ISSUE_URL}, headers=headers or {}).status_code


def test_execute_is_refused_for_remote_callers_by_default(executed: list) -> None:
    remote = TestClient(app, base_url="https://pilot.example.com", client=("203.0.113.9", 5000))

    assert _execute(remote) == 403
    assert executed == []
    assert remote.get("/api/pr-pilot/config").json()["execute"] == "disabled"


def test_execute_is_allowed_from_this_machine(executed: list) -> None:
    local = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 5000))

    assert _execute(local) == 200
    assert len(executed) == 1


@pytest.mark.parametrize(
    ("base_url", "headers"),
    [
        ("http://127.0.0.1:8000", {"X-Forwarded-For": "203.0.113.9"}),  # behind a proxy
        ("http://attacker.example:8000", {}),  # DNS rebinding
    ],
)
def test_loopback_address_alone_is_not_enough(executed: list, base_url: str, headers: dict) -> None:
    client = TestClient(app, base_url=base_url, client=("127.0.0.1", 5000))

    assert _execute(client, headers) == 403
    assert executed == []


def test_execute_token_is_required_and_checked(executed: list, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AEGIS_PR_PILOT_TOKEN", "s3cret-token")
    remote = TestClient(app, base_url="https://pilot.example.com", client=("203.0.113.9", 5000))

    assert _execute(remote) == 401
    assert _execute(remote, {"X-Aegis-Token": "wrong"}) == 401
    assert executed == []
    assert _execute(remote, {"X-Aegis-Token": "s3cret-token"}) == 200
    assert remote.get("/api/pr-pilot/config").json()["execute"] == "token"


def test_config_reports_booleans_and_never_values(executed: list, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_do_not_leak")

    response = TestClient(app).get("/api/pr-pilot/config")

    assert response.json()["github_token_configured"] is True
    assert "ghp_do_not_leak" not in response.text


def test_healthz_needs_no_token(executed: list, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AEGIS_API_TOKEN", "t")
    client = TestClient(app)

    assert client.get("/healthz").status_code == 200
    assert client.get("/api/pr-pilot/config").status_code == 401


@pytest.mark.parametrize("branch", ["--upload-pack=x", "-f", "a..b", "a b", "x.lock", "/x", "x/"])
def test_unsafe_branch_names_are_rejected(branch: str) -> None:
    assert not pr_pilot.is_safe_branch(branch)
    with pytest.raises(ValueError, match="Branch names"):
        pr_pilot.execute_pr_pilot(ISSUE_URL, branch=branch)


@pytest.mark.parametrize("username", ["a/b", "../x", "me@evil.com", "x" * 41])
def test_invalid_github_usernames_are_rejected(username: str) -> None:
    with pytest.raises(ValueError, match="username"):
        pr_pilot.execute_pr_pilot(ISSUE_URL, github_username=username)


def test_affected_files_cannot_escape_the_clone(tmp_path: Path) -> None:
    clone = tmp_path / "clone"
    (clone / ".git").mkdir(parents=True)
    (clone / ".git" / "config").write_text("[core]")
    (clone / "app.py").write_text("x = 1")
    secret = tmp_path / ".env"
    secret.write_text("KEY=value")

    assert pr_pilot.resolve_inside(clone, "app.py") == (clone / "app.py").resolve()
    for name in ("../.env", str(secret), ".git/config", "missing.py"):
        assert pr_pilot.resolve_inside(clone, name) is None


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (403, "API rate limit exceeded", "rate limit"),
        (401, "Bad credentials", "rejected"),
        (404, "Not Found", "could not find"),
    ],
)
def test_github_failures_are_explained(
    monkeypatch: pytest.MonkeyPatch, status: int, body: str, expected: str
) -> None:
    def fail(*_: Any, **__: Any) -> None:
        raise urllib.error.HTTPError("u", status, "err", {}, io.BytesIO(body.encode()))  # type: ignore[arg-type]

    monkeypatch.setattr("urllib.request.urlopen", fail)

    result = pr_pilot.analyze_pr_issue(ISSUE_URL, github_client=GitHubIntegration(), llm_caller=lambda *a, **k: {})

    assert expected in result.ai_error
    assert "Paste the issue text" in result.ai_error
    assert result.analysis is None


def test_network_failure_is_explained() -> None:
    assert "could not reach" in describe_github_error(OSError("boom"), has_token=False)
    assert "raise the limit" not in describe_github_error(GitHubAPIError(403, "/x", "rate limit"), has_token=True)


def test_guide_follows_the_repository_default_branch() -> None:
    steps = pr_pilot.build_pr_guide("o", "r", 1, "me", "fix-x", "fix: x", "develop")
    commands = "\n".join(step.command for step in steps)

    assert "upstream/develop" in commands
    assert "compare/develop...me:fix-x" in commands
    assert "upstream/main" not in commands


def _analyze(client: TestClient) -> int:
    return client.post("/api/pr-pilot/analyze", json={"issue_url": ISSUE_URL}).status_code


@pytest.fixture
def analyzed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Count model calls without making any."""
    calls: list[dict[str, Any]] = []

    def fake(**kwargs: Any) -> dict[str, Any]:
        calls.append(kwargs)
        raise ValueError("stop after the call")

    monkeypatch.setattr(api, "analyze_pr_issue", fake)
    init_app(tmp_path / "limit.db")
    return calls


def test_analyze_is_rate_limited_per_client(analyzed: list, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AEGIS_PR_PILOT_ANALYZE_PER_MINUTE", "2")
    first = TestClient(app, client=("203.0.113.1", 5000))
    second = TestClient(app, client=("203.0.113.2", 5000))

    assert [_analyze(first) == 429 for _ in range(3)] == [False, False, True]
    assert _analyze(second) != 429
    assert len(analyzed) == 3


def test_analyze_limit_can_be_turned_off(analyzed: list, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AEGIS_PR_PILOT_ANALYZE_PER_MINUTE", "0")
    client = TestClient(app, client=("203.0.113.1", 5000))

    assert all(_analyze(client) != 429 for _ in range(30))
    assert len(analyzed) == 30
