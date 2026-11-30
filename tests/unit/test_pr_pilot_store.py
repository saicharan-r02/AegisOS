"""PR Pilot run history (PostgreSQL / SQLite), best-effort saving, and clone cleanup."""

from __future__ import annotations

import importlib
import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from aegis_os import api, pr_pilot, pr_pilot_store
from aegis_os.api import app, init_app
from aegis_os.pr_pilot_store import (
    MAX_TEXT_CHARS,
    TABLE,
    PostgresRunStore,
    RunRecord,
    SqliteRunStore,
    build_run_store,
    save_analysis,
    save_execution,
)

# the package re-exports a function called ``main``, so the module is loaded by name
cli_main = importlib.import_module("aegis_os.cli.main")

ISSUE_URL = "https://github.com/octo/demo/issues/7"
TEST_OWNER = "pytest-owner"
POSTGRES_URL = os.getenv("TEST_DATABASE_URL", "")
requires_postgres = pytest.mark.skipif(
    not POSTGRES_URL, reason="set TEST_DATABASE_URL to run against a real PostgreSQL"
)


def _run(**overrides: Any) -> RunRecord:
    fields: dict[str, Any] = {
        "kind": "analyze",
        "issue_url": ISSUE_URL,
        "owner": TEST_OWNER,
        "repo": "demo",
        "issue_number": 7,
        "status": "ANALYZED",
        "payload": {"summary": "parser crashes", "plan": ["guard", "test"]},
    }
    fields.update(overrides)
    return RunRecord(**fields)


def _analysis_response(analysis: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "owner": "octo",
        "repo": "demo",
        "issue_number": 7,
        "issue_url": ISSUE_URL,
        "github_username": "octocat",
        "analysis": analysis,
        "guide": [],
        "branch": "fix-empty-input",
        "commit": "fix(parser): handle empty input",
        "pr_title": "Fix: handle empty input",
        "pr_body": "Fixes #7",
        "ai_error": "",
        "fetched_from_github": False,
    }


class _Analysis:
    def __init__(self, data: dict[str, Any]) -> None:
        self._data = data

    def to_dict(self) -> dict[str, Any]:
        return self._data


class _BrokenStore:
    backend = "broken"

    def describe(self) -> str:
        return "broken"

    def record(self, run: RunRecord) -> str:
        raise ConnectionError("database is down")

    def recent(self, limit: int = 20) -> list[dict[str, Any]]:
        raise ConnectionError("database is down")


class _HungStore:
    """A database that accepts the connection and then never answers (until released)."""

    backend = "hung"

    def __init__(self) -> None:
        self.release = threading.Event()
        self.calls = 0
        self._lock = threading.Lock()

    def describe(self) -> str:
        return "hung"

    def _hang(self) -> None:
        with self._lock:
            self.calls += 1
        self.release.wait(15)

    def record(self, run: RunRecord) -> str:
        self._hang()
        return "never-saved"

    def recent(self, limit: int = 20) -> list[dict[str, Any]]:
        self._hang()
        return []


@pytest.fixture(autouse=True)
def _isolated_store(monkeypatch: pytest.MonkeyPatch) -> None:
    """Never touch a developer's real DATABASE_URL or .aegis folder from these tests."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("AEGIS_PR_PILOT_DB", raising=False)
    monkeypatch.delenv("AEGIS_PR_PILOT_KEEP_WORKSPACES", raising=False)
    pr_pilot_store.reset_run_store()
    yield
    pr_pilot_store.reset_run_store()


@pytest.fixture
def sqlite_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SqliteRunStore:
    store = SqliteRunStore(tmp_path / "runs.db")
    monkeypatch.setattr(pr_pilot_store, "_store", store)
    return store


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    init_app(tmp_path / "api.db")
    return TestClient(app)


def _saved() -> None:
    """Saves run in the background; wait for them before looking at the database."""
    assert pr_pilot_store.wait_for_pending_saves(10)


# --- SQLite backend ------------------------------------------------------------------------------


def test_sqlite_returns_newest_runs_first_and_round_trips_payload(tmp_path: Path) -> None:
    store = SqliteRunStore(tmp_path / "runs.db")

    first = store.record(_run(status="ANALYZED"))
    second = store.record(_run(kind="execute", status="PR_OPENED", pr_url="https://x/pr/1"))
    rows = store.recent(10)

    assert [row["id"] for row in rows] == [second, first]
    assert rows[0]["pr_url"] == "https://x/pr/1"
    assert rows[1]["payload"] == {"summary": "parser crashes", "plan": ["guard", "test"]}
    assert rows[0]["created_at"] >= rows[1]["created_at"]


def test_sqlite_creates_missing_parent_folders(tmp_path: Path) -> None:
    store = SqliteRunStore(tmp_path / "deep" / "er" / "runs.db")

    store.record(_run())

    assert (tmp_path / "deep" / "er" / "runs.db").is_file()


def test_recent_limit_is_clamped(tmp_path: Path) -> None:
    store = SqliteRunStore(tmp_path / "runs.db")
    for _ in range(3):
        store.record(_run())

    assert len(store.recent(0)) == 1
    assert len(store.recent(2)) == 2
    assert len(store.recent(10_000)) == 3


def test_text_is_cleaned_and_oversized_fields_are_truncated(tmp_path: Path) -> None:
    store = SqliteRunStore(tmp_path / "runs.db")
    payload = {"log": "a\x00b" + "x" * (MAX_TEXT_CHARS + 50), "bad": "ok \ud800 end", "n": [1, None]}

    store.record(_run(payload=payload))
    stored = store.recent(1)[0]["payload"]

    assert "\x00" not in stored["log"]
    assert stored["log"].startswith("ab")
    assert stored["log"].endswith("…[truncated 52 chars]")
    assert stored["bad"] == "ok ? end"
    assert stored["n"] == [1, None]


# --- backend selection ---------------------------------------------------------------------------


def test_default_backend_is_a_local_sqlite_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("AEGIS_PR_PILOT_DB", str(tmp_path / "custom.db"))

    store = build_run_store()

    assert isinstance(store, SqliteRunStore)
    assert store.path == tmp_path / "custom.db"


@pytest.mark.parametrize("scheme", ["postgresql", "postgres"])
def test_postgres_urls_select_postgres_and_never_leak_the_password(
    monkeypatch: pytest.MonkeyPatch, scheme: str
) -> None:
    monkeypatch.setenv(
        "DATABASE_URL", f"{scheme}://neondb_owner:s3cret@ep-cool-1.neon.tech/neondb?sslmode=require"
    )

    store = build_run_store()

    assert isinstance(store, PostgresRunStore)
    assert store.describe() == "PostgreSQL ep-cool-1.neon.tech/neondb"
    assert "s3cret" not in store.describe()


def test_sqlite_url_supports_relative_and_absolute_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "sqlite:///runs.db")
    relative = build_run_store()
    monkeypatch.setenv("DATABASE_URL", "sqlite:////var/data/runs.db")
    absolute = build_run_store()

    assert isinstance(relative, SqliteRunStore) and relative.path == Path("runs.db")
    assert isinstance(absolute, SqliteRunStore) and absolute.path == Path("/var/data/runs.db")


def test_unsupported_scheme_is_rejected_without_echoing_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", "mysql://root:hunter2@db.example.com/app")

    with pytest.raises(ValueError) as excinfo:
        build_run_store()

    assert "mysql" in str(excinfo.value)
    assert "hunter2" not in str(excinfo.value)


def test_postgres_without_the_driver_gives_an_actionable_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "psycopg", None)  # makes `import psycopg` fail

    with pytest.raises(RuntimeError, match="psycopg"):
        PostgresRunStore("postgresql://u:p@host/db")


# --- record builders -----------------------------------------------------------------------------


def test_analysis_record_marks_runs_without_ai_output_as_guide_only() -> None:
    with_ai = RunRecord.from_analysis(_analysis_response({"summary": "x"}))
    without_ai = RunRecord.from_analysis(_analysis_response(None))

    assert (with_ai.status, without_ai.status) == ("ANALYZED", "GUIDE_ONLY")
    assert (with_ai.owner, with_ai.repo, with_ai.issue_number) == ("octo", "demo", 7)
    assert with_ai.branch == "fix-empty-input"


def test_execution_record_keeps_request_result_and_outcome_columns() -> None:
    request = {"issue_url": ISSUE_URL, "github_username": "octocat", "patch": "--- a/x\n+++ b/x\n"}
    result = {"status": "PR_OPENED", "branch": "fix", "commit_sha": "abc1234", "pr_url": "https://pr"}

    run = RunRecord.from_execution(request, result)

    assert (run.kind, run.status, run.commit_sha, run.pr_url) == ("execute", "PR_OPENED", "abc1234", "https://pr")
    assert run.payload["request"]["patch"].startswith("--- a/x")
    assert (run.owner, run.repo, run.issue_number) == ("octo", "demo", 7)


def test_execution_record_rejects_a_url_that_is_not_a_github_issue(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with pytest.raises(ValueError, match="Not a GitHub issue or PR URL"):
        RunRecord.from_execution({"issue_url": "https://example.com/nope"}, None)

    with caplog.at_level(logging.WARNING, logger="aegis_os.pr_pilot_store"):
        save_execution({"issue_url": "https://example.com/nope"}, None)  # best-effort: no raise
    assert "PR Pilot run was not saved (ValueError)" in caplog.text


def test_failed_execution_record_keeps_the_error() -> None:
    run = RunRecord.from_execution({"issue_url": ISSUE_URL}, None, error="git clone failed")

    assert run.status == "FAILED"
    assert run.payload["error"] == "git clone failed"


# --- best-effort saving --------------------------------------------------------------------------


def test_saving_never_raises_when_the_database_is_down(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(pr_pilot_store, "_store", _BrokenStore())

    with caplog.at_level(logging.WARNING, logger="aegis_os.pr_pilot_store"):
        save_analysis(_analysis_response({"summary": "x"}))
        save_execution({"issue_url": ISSUE_URL}, {"status": "NO_CHANGES"})

    assert caplog.text.count("PR Pilot run was not saved (ConnectionError): database is down") == 2


def test_saving_survives_a_bad_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "mysql://root:pw@db/app")

    save_analysis(_analysis_response({"summary": "x"}))  # must not raise


# --- a slow or hung database can never slow the app ----------------------------------------------


@pytest.fixture
def hung_store(monkeypatch: pytest.MonkeyPatch) -> Any:
    """A hung database plus a small private save queue, so tests cannot leak into each other."""
    store = _HungStore()
    save_queue = pr_pilot_store._SaveQueue(workers=2, max_pending=5)
    monkeypatch.setattr(pr_pilot_store, "_store", store)
    monkeypatch.setattr(pr_pilot_store, "_save_queue", save_queue)
    yield store
    store.release.set()
    assert save_queue.wait(10)


def test_a_hung_database_never_blocks_callers_and_the_backlog_is_capped(
    hung_store: _HungStore, caplog: pytest.LogCaptureFixture
) -> None:
    started = time.perf_counter()
    with caplog.at_level(logging.WARNING, logger="aegis_os.pr_pilot_store"):
        for _ in range(200):
            pr_pilot_store.submit_analysis_save(_analysis_response(None))
    elapsed = time.perf_counter() - started

    assert elapsed < 1.0  # 200 hand-offs while the database is hung
    assert caplog.text.count("saves are already waiting on the database") == 195  # 200 - 5 allowed
    deadline = time.monotonic() + 5
    while hung_store.calls < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
    time.sleep(0.2)
    assert hung_store.calls == 2  # only the two save workers ever wait on the database


def test_other_pages_stay_fast_while_the_database_hangs(
    client: TestClient, hung_store: _HungStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(api, "analyze_pr_issue", lambda **_: _Analysis(_analysis_response(None)))

    slowest = 0.0
    for _ in range(60):  # more runs than the web server has worker threads (40)
        started = time.perf_counter()
        assert client.post("/api/pr-pilot/analyze", json={"issue_url": ISSUE_URL}).status_code == 200
        slowest = max(slowest, time.perf_counter() - started)
    started = time.perf_counter()
    stats = client.get("/api/stats")
    stats_seconds = time.perf_counter() - started

    assert slowest < 1.0
    assert stats.status_code == 200
    assert stats_seconds < 1.0


def test_waiting_for_saves_gives_up_at_the_timeout_while_the_database_is_stuck() -> None:
    save_queue = pr_pilot_store._SaveQueue(workers=1, max_pending=5)
    release = threading.Event()
    save_queue.submit(lambda: release.wait(10))

    assert save_queue.wait(0.1) is False
    release.set()
    assert save_queue.wait(5) is True


def test_a_failing_save_job_does_not_kill_the_worker(caplog: pytest.LogCaptureFixture) -> None:
    save_queue = pr_pilot_store._SaveQueue(workers=1, max_pending=5)
    ran_next = threading.Event()

    with caplog.at_level(logging.ERROR, logger="aegis_os.pr_pilot_store"):
        save_queue.submit(lambda: 1 / 0)
        save_queue.submit(ran_next.set)
        assert save_queue.wait(5)

    assert ran_next.is_set()
    assert "PR Pilot save worker error" in caplog.text


def test_startup_banner_shows_where_runs_are_saved(
    sqlite_store: SqliteRunStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    lines: list[str] = []
    display = SimpleNamespace(console=SimpleNamespace(print=lines.append))
    monkeypatch.setattr(cli_main, "get_run_store", lambda: sqlite_store)

    cli_main._print_run_history_status(display)

    assert lines[0].startswith("[dim]Run history   : SQLite file ")


def test_startup_banner_reports_an_unreachable_database(monkeypatch: pytest.MonkeyPatch) -> None:
    lines: list[str] = []
    display = SimpleNamespace(console=SimpleNamespace(print=lines.append))
    monkeypatch.setattr(cli_main, "get_run_store", _BrokenStore)

    cli_main._print_run_history_status(display)

    assert "unavailable (ConnectionError: database is down)" in lines[0]
    assert "PR Pilot still works" in lines[0]


def test_server_start_does_not_wait_for_a_hung_database(
    hung_store: _HungStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    lines: list[str] = []
    display = SimpleNamespace(console=SimpleNamespace(print=lines.append))
    monkeypatch.setattr(cli_main, "RUN_HISTORY_CHECK_SECONDS", 0.2)

    started = time.perf_counter()
    cli_main._print_run_history_status(display)

    assert time.perf_counter() - started < 2.0
    assert "slow to answer" in lines[0]


# --- API hooks -----------------------------------------------------------------------------------


def test_analyze_endpoint_saves_the_run(
    client: TestClient, sqlite_store: SqliteRunStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(api, "analyze_pr_issue", lambda **_: _Analysis(_analysis_response({"summary": "x"})))

    response = client.post("/api/pr-pilot/analyze", json={"issue_url": ISSUE_URL})
    _saved()

    assert response.status_code == 200
    rows = sqlite_store.recent(10)
    assert len(rows) == 1
    assert (rows[0]["kind"], rows[0]["status"], rows[0]["issue_number"]) == ("analyze", "ANALYZED", 7)
    assert rows[0]["payload"]["analysis"] == {"summary": "x"}


def test_analyze_still_succeeds_when_the_database_is_down(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pr_pilot_store, "_store", _BrokenStore())
    monkeypatch.setattr(api, "analyze_pr_issue", lambda **_: _Analysis(_analysis_response(None)))

    response = client.post("/api/pr-pilot/analyze", json={"issue_url": ISSUE_URL})
    _saved()

    assert response.status_code == 200
    assert response.json()["branch"] == "fix-empty-input"


def test_rejected_analyze_request_is_not_saved(
    client: TestClient, sqlite_store: SqliteRunStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    def reject(**_: Any) -> None:
        raise ValueError("not a GitHub issue URL")

    monkeypatch.setattr(api, "analyze_pr_issue", reject)

    response = client.post("/api/pr-pilot/analyze", json={"issue_url": "nope"})
    _saved()

    assert response.status_code == 422
    assert sqlite_store.recent(10) == []


def _execute_result(workspace: Path) -> dict[str, Any]:
    return {
        "status": "COMMITTED_LOCAL",
        "workspace_path": str(workspace),
        "branch": "fix-empty-input",
        "commit_sha": "abc1234",
        "changed_files": ["src/parser.py"],
        "tests_output": "py_compile exit=0",
        "pr_url": None,
        "message": "Committed 1 file(s)",
    }


def test_execute_endpoint_saves_request_and_result(
    client: TestClient, sqlite_store: SqliteRunStore, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(api, "execute_pr_pilot", lambda **_: _execute_result(tmp_path / "ws"))
    monkeypatch.setattr(pr_pilot, "WORKSPACES_DIR", tmp_path / "workspaces")

    response = client.post(
        "/api/pr-pilot/execute", json={"issue_url": ISSUE_URL, "patch": "--- a/x\n+++ b/x\n"}
    )
    _saved()

    assert response.status_code == 200
    row = sqlite_store.recent(10)[0]
    assert (row["kind"], row["status"], row["commit_sha"]) == ("execute", "COMMITTED_LOCAL", "abc1234")
    assert row["payload"]["request"]["patch"] == "--- a/x\n+++ b/x\n"
    assert row["payload"]["result"]["changed_files"] == ["src/parser.py"]


def test_failed_execute_is_saved_with_its_error_and_still_returns_500(
    client: TestClient, sqlite_store: SqliteRunStore, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def explode(**_: Any) -> None:
        raise RuntimeError("git clone failed")

    monkeypatch.setattr(api, "execute_pr_pilot", explode)
    monkeypatch.setattr(pr_pilot, "WORKSPACES_DIR", tmp_path / "workspaces")

    response = client.post("/api/pr-pilot/execute", json={"issue_url": ISSUE_URL})
    _saved()

    assert response.status_code == 500
    assert response.json() == {"detail": "git clone failed"}
    row = sqlite_store.recent(10)[0]
    assert (row["status"], row["payload"]["error"]) == ("FAILED", "git clone failed")


def test_execute_with_invalid_input_is_a_400_and_not_saved(
    client: TestClient, sqlite_store: SqliteRunStore, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def reject(**_: Any) -> None:
        raise ValueError("not a GitHub issue URL")

    monkeypatch.setattr(api, "execute_pr_pilot", reject)
    monkeypatch.setattr(pr_pilot, "WORKSPACES_DIR", tmp_path / "workspaces")

    response = client.post("/api/pr-pilot/execute", json={"issue_url": "nope"})
    _saved()

    assert response.status_code == 400
    assert sqlite_store.recent(10) == []


def test_execute_reports_when_the_clone_was_removed_after_the_run(
    client: TestClient, sqlite_store: SqliteRunStore, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    workspaces = tmp_path / "workspaces"
    clone = workspaces / "pr-pilot-octo-demo-7"
    clone.mkdir(parents=True)
    (clone / "file.txt").write_text("repo contents")
    monkeypatch.setattr(pr_pilot, "WORKSPACES_DIR", workspaces)
    monkeypatch.setenv("AEGIS_PR_PILOT_KEEP_WORKSPACES", "0")
    monkeypatch.setattr(api, "execute_pr_pilot", lambda **_: _execute_result(clone))

    response = client.post("/api/pr-pilot/execute", json={"issue_url": ISSUE_URL})
    _saved()

    assert response.json()["workspace_path"] == "(removed after the run)"
    assert not clone.exists()
    assert sqlite_store.recent(1)[0]["payload"]["result"]["status"] == "COMMITTED_LOCAL"


# --- clone cleanup -------------------------------------------------------------------------------


@pytest.fixture
def workspaces(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "workspaces"
    root.mkdir()
    monkeypatch.setattr(pr_pilot, "WORKSPACES_DIR", root)
    return root


def _clone(root: Path, name: str, age_seconds: float, now: float) -> Path:
    path = root / name
    path.mkdir()
    (path / "README.md").write_text("cloned")
    stamp = now - age_seconds
    os.utime(path, (stamp, stamp))
    return path


HOUR = 3600.0


def test_prune_keeps_the_newest_clones_and_removes_older_ones(workspaces: Path) -> None:
    now = time.time()
    names = {f"pr-pilot-o-r-{i}": _clone(workspaces, f"pr-pilot-o-r-{i}", (i + 1) * HOUR, now) for i in range(5)}

    removed = pr_pilot.prune_pr_pilot_workspaces(keep=2, now=now)

    assert sorted(removed) == ["pr-pilot-o-r-2", "pr-pilot-o-r-3", "pr-pilot-o-r-4"]
    assert names["pr-pilot-o-r-0"].exists() and names["pr-pilot-o-r-1"].exists()
    assert not names["pr-pilot-o-r-4"].exists()


def test_prune_leaves_recent_clones_that_may_still_be_in_use(workspaces: Path) -> None:
    now = time.time()
    busy = _clone(workspaces, "pr-pilot-o-r-1", 60, now)
    old = _clone(workspaces, "pr-pilot-o-r-2", 2 * HOUR, now)

    removed = pr_pilot.prune_pr_pilot_workspaces(keep=0, now=now)

    assert removed == ["pr-pilot-o-r-2"]
    assert busy.exists() and not old.exists()


def test_prune_always_removes_the_callers_own_finished_clone_when_keep_is_zero(workspaces: Path) -> None:
    now = time.time()
    own = _clone(workspaces, "pr-pilot-o-r-1", 5, now)
    other_running = _clone(workspaces, "pr-pilot-o-r-2", 30, now)

    removed = pr_pilot.prune_pr_pilot_workspaces(keep=0, finished=own, now=now)

    assert removed == ["pr-pilot-o-r-1"]
    assert not own.exists() and other_running.exists()


def test_prune_only_touches_pr_pilot_clones(workspaces: Path, tmp_path: Path) -> None:
    now = time.time()
    mission = _clone(workspaces, "mission-1234", 9 * HOUR, now)
    (workspaces / "pr-pilot-note.txt").write_text("a file, not a clone")
    outside = tmp_path / "precious"
    outside.mkdir()
    (outside / "keep.txt").write_text("do not delete")
    link = workspaces / "pr-pilot-link"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        link = None  # symlinks are not available on this platform

    pr_pilot.prune_pr_pilot_workspaces(keep=0, now=now)

    assert mission.exists()
    assert (workspaces / "pr-pilot-note.txt").exists()
    assert (outside / "keep.txt").read_text() == "do not delete"
    if link is not None:
        assert link.is_symlink()


def test_prune_without_a_workspaces_folder_is_a_no_op(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pr_pilot, "WORKSPACES_DIR", tmp_path / "missing")

    assert pr_pilot.prune_pr_pilot_workspaces(keep=0) == []


@pytest.mark.parametrize(
    ("raw", "expected"), [("", 5), ("0", 0), ("12", 12), ("-3", 0), ("many", 5)]
)
def test_keep_setting_is_parsed_defensively(
    monkeypatch: pytest.MonkeyPatch, raw: str, expected: int
) -> None:
    monkeypatch.setenv("AEGIS_PR_PILOT_KEEP_WORKSPACES", raw)

    assert pr_pilot._keep_workspaces_setting() == expected


# --- the GitHub token must not be written into the clone -----------------------------------------


def test_push_does_not_set_an_upstream_that_would_store_the_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[list[str]] = []

    def fake_run(cmd: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        calls.append(list(cmd))
        if "clone" in cmd:
            Path(cmd[-1]).mkdir(parents=True, exist_ok=True)
        stdout = " M src/app.py\n" if "status" in cmd else "abc1234\n" if "rev-parse" in cmd else ""
        returncode = 1 if "push" in cmd else 0  # a failed push skips the real GitHub PR call
        return subprocess.CompletedProcess(cmd, returncode, stdout=stdout, stderr="")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_faketoken")

    result = pr_pilot.execute_pr_pilot(
        ISSUE_URL, github_username="octocat", patch="--- a/src/app.py\n+++ b/src/app.py\n"
    )

    push = next(cmd for cmd in calls if "push" in cmd)
    assert result["status"] == "COMMITTED_LOCAL"
    assert push[1] == "push"
    assert "-u" not in push and "--set-upstream" not in push
    assert any("ghp_faketoken@github.com/octocat/demo.git" in part for part in push)


# --- real PostgreSQL (runs only when TEST_DATABASE_URL is set) ------------------------------------


@pytest.fixture
def postgres_store() -> Any:
    store = PostgresRunStore(POSTGRES_URL)
    store._ensure_schema()
    yield store
    with store._connection() as conn:
        conn.execute(f"DELETE FROM {TABLE} WHERE owner = %s", [TEST_OWNER])


@requires_postgres
def test_postgres_round_trip_uses_jsonb_and_timestamptz(postgres_store: PostgresRunStore) -> None:
    run_id = postgres_store.record(_run(payload={"nested": {"files": ["a.py", "b.py"]}, "n": 3}))

    row = postgres_store.recent(1)[0]
    with postgres_store._connection() as conn:
        queried = conn.execute(
            f"SELECT payload->'nested'->'files'->>1 AS second, pg_typeof(payload)::text AS kind, "
            f"pg_typeof(created_at)::text AS stamp FROM {TABLE} WHERE id = %s",
            [run_id],
        ).fetchone()

    assert row["id"] == run_id and row["payload"]["n"] == 3
    assert queried == {"second": "b.py", "kind": "jsonb", "stamp": "timestamp with time zone"}


@requires_postgres
def test_postgres_accepts_text_that_jsonb_would_normally_reject(postgres_store: PostgresRunStore) -> None:
    postgres_store.record(_run(payload={"log": "before\x00after", "lone": "x\ud800y"}))

    stored = postgres_store.recent(1)[0]["payload"]

    assert stored == {"log": "beforeafter", "lone": "x?y"}


@requires_postgres
def test_postgres_orders_newest_first_and_schema_setup_is_repeatable(postgres_store: PostgresRunStore) -> None:
    first = postgres_store.record(_run(status="ANALYZED"))
    second = postgres_store.record(_run(kind="execute", status="PR_OPENED"))
    PostgresRunStore(POSTGRES_URL)._ensure_schema()  # a second process starting up

    mine = [row["id"] for row in postgres_store.recent(50) if row["owner"] == TEST_OWNER]

    assert mine[:2] == [second, first]


@requires_postgres
def test_postgres_selected_through_database_url_end_to_end(
    monkeypatch: pytest.MonkeyPatch, client: TestClient, postgres_store: PostgresRunStore
) -> None:
    monkeypatch.setenv("DATABASE_URL", POSTGRES_URL)
    monkeypatch.setattr(
        api, "analyze_pr_issue", lambda **_: _Analysis({**_analysis_response({"summary": "x"}), "owner": TEST_OWNER})
    )

    response = client.post("/api/pr-pilot/analyze", json={"issue_url": ISSUE_URL})
    _saved()

    assert response.status_code == 200
    saved = [row for row in postgres_store.recent(50) if row["owner"] == TEST_OWNER]
    assert saved and saved[0]["payload"]["analysis"] == {"summary": "x"}


@requires_postgres
def test_postgres_gives_up_on_a_stuck_statement(
    postgres_store: PostgresRunStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    import psycopg

    monkeypatch.setattr(pr_pilot_store, "STATEMENT_TIMEOUT_MS", 300)

    started = time.perf_counter()
    with pytest.raises(psycopg.errors.QueryCanceled):
        with postgres_store._connection() as conn:
            conn.execute("SELECT pg_sleep(10)")

    assert time.perf_counter() - started < 5


@requires_postgres
def test_postgres_statement_timeout_does_not_outlive_the_save(postgres_store: PostgresRunStore) -> None:
    postgres_store.record(_run())  # works through the timeout setup and commits

    with postgres_store._connection() as conn:
        # a fresh connection starts from the server default: SET LOCAL never leaks
        before_set = conn.execute("SHOW statement_timeout").fetchone()
    assert list(before_set.values())[0] == "15s"  # applied inside this connection's transaction
    with postgres_store._open() as raw:
        assert list(raw.execute("SHOW statement_timeout").fetchone().values())[0] != "15s"
