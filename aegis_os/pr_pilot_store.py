"""Persistence for PR Pilot runs.

Every analyze and execute run is saved as one compact record. PostgreSQL is used when
``DATABASE_URL`` is set (production, e.g. Neon); otherwise a local SQLite file keeps development
zero-config. Cloned repositories are never stored here: they are temporary working copies that
``aegis_os.pr_pilot.prune_pr_pilot_workspaces`` keeps bounded on disk.

Saving is best-effort and happens in the background on a small dedicated thread pool. A database
outage is logged and never fails or slows a PR Pilot request or any other page.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import sqlite3
import threading
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlsplit

from aegis_os.pr_pilot import parse_github_issue_url

logger = logging.getLogger("aegis_os.pr_pilot_store")

DATABASE_URL_ENV = "DATABASE_URL"
SQLITE_PATH_ENV = "AEGIS_PR_PILOT_DB"
DEFAULT_SQLITE_PATH = Path(".aegis") / "pr_pilot.db"

TABLE = "pr_pilot_runs"
MAX_TEXT_CHARS = 100_000  # per string field; keeps a single run to a few hundred KB
CONNECT_TIMEOUT_SECONDS = 10
STATEMENT_TIMEOUT_MS = 15_000  # PostgreSQL gives up on a stuck statement instead of waiting forever
MAX_RECENT_LIMIT = 500

# Saves run on their own small thread pool so a slow or unreachable database can never use up the
# threads that serve other requests. When it falls behind, new saves are dropped, not queued forever.
SAVE_WORKERS = 2
MAX_PENDING_SAVES = 25

_COLUMNS = (
    "id",
    "kind",
    "issue_url",
    "owner",
    "repo",
    "issue_number",
    "github_username",
    "status",
    "branch",
    "commit_sha",
    "pr_url",
    "payload",
)

_POSTGRES_SCHEMA = (
    f"""
    CREATE TABLE IF NOT EXISTS {TABLE} (
        id              TEXT PRIMARY KEY,
        created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
        kind            TEXT NOT NULL,
        issue_url       TEXT NOT NULL,
        owner           TEXT NOT NULL,
        repo            TEXT NOT NULL,
        issue_number    INTEGER NOT NULL,
        github_username TEXT NOT NULL DEFAULT '',
        status          TEXT NOT NULL,
        branch          TEXT NOT NULL DEFAULT '',
        commit_sha      TEXT NOT NULL DEFAULT '',
        pr_url          TEXT,
        payload         JSONB NOT NULL
    )
    """,
    f"CREATE INDEX IF NOT EXISTS {TABLE}_created_idx ON {TABLE} (created_at DESC)",
    f"CREATE INDEX IF NOT EXISTS {TABLE}_issue_idx ON {TABLE} (owner, repo, issue_number)",
)

_SQLITE_SCHEMA = (
    f"""
    CREATE TABLE IF NOT EXISTS {TABLE} (
        id              TEXT PRIMARY KEY,
        created_at      TEXT NOT NULL,
        kind            TEXT NOT NULL,
        issue_url       TEXT NOT NULL,
        owner           TEXT NOT NULL,
        repo            TEXT NOT NULL,
        issue_number    INTEGER NOT NULL,
        github_username TEXT NOT NULL DEFAULT '',
        status          TEXT NOT NULL,
        branch          TEXT NOT NULL DEFAULT '',
        commit_sha      TEXT NOT NULL DEFAULT '',
        pr_url          TEXT,
        payload         TEXT NOT NULL
    )
    """,
    f"CREATE INDEX IF NOT EXISTS {TABLE}_created_idx ON {TABLE} (created_at DESC)",
    f"CREATE INDEX IF NOT EXISTS {TABLE}_issue_idx ON {TABLE} (owner, repo, issue_number)",
)


@dataclass(frozen=True)
class RunRecord:
    """One PR Pilot run: either an issue analysis or an execute (clone, patch, commit, PR)."""

    kind: str  # "analyze" | "execute"
    issue_url: str
    owner: str
    repo: str
    issue_number: int
    status: str
    payload: dict[str, Any]
    github_username: str = ""
    branch: str = ""
    commit_sha: str = ""
    pr_url: str | None = None

    @classmethod
    def from_analysis(cls, response: dict[str, Any]) -> RunRecord:
        """Build a record from the analyze response (``PRPilotAnalyzeResponse`` as a dict)."""
        return cls(
            kind="analyze",
            issue_url=response["issue_url"],
            owner=response["owner"],
            repo=response["repo"],
            issue_number=int(response["issue_number"]),
            status="ANALYZED" if response.get("analysis") else "GUIDE_ONLY",
            payload=response,
            github_username=response.get("github_username", ""),
            branch=response.get("branch", ""),
        )

    @classmethod
    def from_execution(
        cls, request: dict[str, Any], result: dict[str, Any] | None, error: str = ""
    ) -> RunRecord:
        """Build a record from an execute request and its result, or from the error that stopped it."""
        parsed = parse_github_issue_url(request["issue_url"])
        if parsed is None:
            raise ValueError(f"Not a GitHub issue or PR URL: {request['issue_url']!r}")
        owner, repo, issue_number = parsed
        outcome = result or {}
        return cls(
            kind="execute",
            issue_url=request["issue_url"],
            owner=owner,
            repo=repo,
            issue_number=issue_number,
            status=outcome.get("status", "FAILED"),
            payload={"request": request, "result": result, "error": error},
            github_username=request.get("github_username", ""),
            branch=outcome.get("branch", ""),
            commit_sha=outcome.get("commit_sha", ""),
            pr_url=outcome.get("pr_url"),
        )


class RunStore(Protocol):
    """Where PR Pilot runs are saved."""

    backend: str

    def describe(self) -> str:
        """Human-readable location, safe to log (never contains credentials)."""

    def record(self, run: RunRecord) -> str:
        """Save a run and return its id."""

    def recent(self, limit: int = 20) -> list[dict[str, Any]]:
        """Return the newest runs first."""


def _clean(value: Any) -> Any:
    """Make a value safe for both SQLite and PostgreSQL JSONB and cap oversized text."""
    if isinstance(value, str):
        text = value.replace("\x00", "").encode("utf-8", "replace").decode("utf-8")
        if len(text) > MAX_TEXT_CHARS:
            return f"{text[:MAX_TEXT_CHARS]}\n…[truncated {len(text) - MAX_TEXT_CHARS} chars]"
        return text
    if isinstance(value, dict):
        return {_clean(str(key)): _clean(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_clean(item) for item in value]
    return value


class _SqlRunStore:
    """Shared SQL logic; subclasses supply the connection, placeholders and schema."""

    backend = ""
    _placeholder = "?"
    _json_placeholder = "?"
    _explicit_timestamp = False
    _schema: tuple[str, ...] = ()

    def __init__(self) -> None:
        self._ready = False
        self._schema_lock = threading.Lock()

    def describe(self) -> str:
        raise NotImplementedError

    def _open(self) -> Any:
        raise NotImplementedError

    def _prepare(self, conn: Any) -> None:
        """Hook run on each new connection, inside its transaction."""

    @contextmanager
    def _connection(self) -> Iterator[Any]:
        """Short-lived connection: commit on success, roll back on error, always close.

        Opening one per call suits serverless Postgres that scales to zero (Neon) and the
        low write volume here; a dropped idle connection can never be reused by mistake.
        """
        conn = self._open()
        try:
            self._prepare(conn)
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _ensure_schema(self) -> None:
        if self._ready:
            return
        with self._schema_lock:
            if self._ready:
                return
            with self._connection() as conn:
                for statement in self._schema:
                    conn.execute(statement)
            self._ready = True

    def record(self, run: RunRecord) -> str:
        self._ensure_schema()
        run_id = uuid.uuid4().hex
        values: list[Any] = [
            run_id,
            run.kind,
            _clean(run.issue_url),
            _clean(run.owner),
            _clean(run.repo),
            run.issue_number,
            _clean(run.github_username),
            _clean(run.status),
            _clean(run.branch),
            _clean(run.commit_sha),
            _clean(run.pr_url),
            json.dumps(_clean(run.payload), ensure_ascii=False, default=str),
        ]
        columns = list(_COLUMNS)
        marks = [self._placeholder] * len(columns)
        marks[columns.index("payload")] = self._json_placeholder
        if self._explicit_timestamp:
            columns.append("created_at")
            marks.append(self._placeholder)
            values.append(datetime.now(UTC).isoformat())
        sql = f"INSERT INTO {TABLE} ({', '.join(columns)}) VALUES ({', '.join(marks)})"
        with self._connection() as conn:
            conn.execute(sql, values)
        return run_id

    def recent(self, limit: int = 20) -> list[dict[str, Any]]:
        self._ensure_schema()
        bounded = max(1, min(int(limit), MAX_RECENT_LIMIT))
        sql = (
            f"SELECT {', '.join(_COLUMNS)}, created_at FROM {TABLE} "
            f"ORDER BY created_at DESC, id LIMIT {self._placeholder}"
        )
        with self._connection() as conn:
            rows = conn.execute(sql, [bounded]).fetchall()
        return [self._to_dict(row) for row in rows]

    @staticmethod
    def _to_dict(row: Any) -> dict[str, Any]:
        item = dict(row)
        if isinstance(item["payload"], str):
            item["payload"] = json.loads(item["payload"])
        created = item["created_at"]
        item["created_at"] = created.isoformat() if isinstance(created, datetime) else created
        return item


class SqliteRunStore(_SqlRunStore):
    """Local file database. The default when ``DATABASE_URL`` is not set."""

    backend = "sqlite"
    _explicit_timestamp = True
    _schema = _SQLITE_SCHEMA

    def __init__(self, path: Path | str) -> None:
        super().__init__()
        self.path = Path(path)

    def describe(self) -> str:
        return f"SQLite file {self.path}"

    def _open(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=CONNECT_TIMEOUT_SECONDS)
        conn.row_factory = sqlite3.Row
        return conn


class PostgresRunStore(_SqlRunStore):
    """PostgreSQL (Neon, Render, Supabase, self-hosted) through psycopg 3."""

    backend = "postgresql"
    _placeholder = "%s"
    _json_placeholder = "%s::jsonb"
    _schema = _POSTGRES_SCHEMA

    def __init__(self, url: str) -> None:
        super().__init__()
        try:
            import psycopg  # noqa: F401
        except ImportError as exc:
            raise RuntimeError(
                f"{DATABASE_URL_ENV} points to PostgreSQL but psycopg is not installed. "
                'Run: pip install "psycopg[binary]"'
            ) from exc
        self._url = url

    def describe(self) -> str:
        parts = urlsplit(self._url)
        port = f":{parts.port}" if parts.port else ""
        return f"PostgreSQL {parts.hostname}{port}/{parts.path.lstrip('/')}"

    def _prepare(self, conn: Any) -> None:
        # SET LOCAL lasts for this transaction only, so it also works through Neon's pooled
        # (PgBouncer transaction-mode) connection string, which rejects startup "options".
        conn.execute(f"SET LOCAL statement_timeout = {int(STATEMENT_TIMEOUT_MS)}")

    def _open(self) -> Any:
        import psycopg
        from psycopg.rows import dict_row

        return psycopg.connect(
            self._url, connect_timeout=CONNECT_TIMEOUT_SECONDS, row_factory=dict_row
        )


def _sqlite_path_from_url(url: str) -> str:
    """``sqlite:///relative.db`` is relative, ``sqlite:////absolute/path.db`` is absolute."""
    prefix = "sqlite:///"
    path = url[len(prefix) :] if url.lower().startswith(prefix) else ""
    if not path:
        raise ValueError(f"{DATABASE_URL_ENV} sqlite URL needs a file path, e.g. sqlite:///runs.db")
    return path


def build_run_store() -> RunStore:
    """Pick the backend from the environment: PostgreSQL, a sqlite:/// URL, or the default file."""
    url = os.getenv(DATABASE_URL_ENV, "").strip()
    if not url:
        return SqliteRunStore(os.getenv(SQLITE_PATH_ENV) or DEFAULT_SQLITE_PATH)
    scheme = urlsplit(url).scheme.lower()
    if scheme in {"postgres", "postgresql"}:
        return PostgresRunStore(url)
    if scheme == "sqlite":
        return SqliteRunStore(_sqlite_path_from_url(url))
    raise ValueError(
        f"Unsupported {DATABASE_URL_ENV} scheme '{scheme}'. Use postgresql://... or sqlite:///file.db"
    )


_store: RunStore | None = None
_store_lock = threading.Lock()


def get_run_store() -> RunStore:
    """Return the process-wide store, creating it on first use."""
    global _store
    with _store_lock:
        if _store is None:
            _store = build_run_store()
            logger.info("PR Pilot run history: %s", _store.describe())
        return _store


def reset_run_store() -> None:
    """Forget the cached store so the next use re-reads the environment (tests, config reload)."""
    global _store
    with _store_lock:
        _store = None


def _save(build: Callable[[], RunRecord]) -> None:
    try:
        get_run_store().record(build())
    except Exception as exc:  # history is best-effort: never fail the user's request
        logger.warning("PR Pilot run was not saved (%s): %s", type(exc).__name__, exc)


def save_analysis(response: dict[str, Any]) -> None:
    """Save an analyze response."""
    _save(lambda: RunRecord.from_analysis(response))


def save_execution(
    request: dict[str, Any], result: dict[str, Any] | None, error: str = ""
) -> None:
    """Save an execute request with its result, or with the error that stopped it."""
    _save(lambda: RunRecord.from_execution(request, result, error))


class _SaveQueue:
    """A tiny fixed-size worker pool that never blocks the code that hands it work.

    It is deliberately separate from the web server's own thread pool: if the database hangs,
    only these few daemon threads wait on it. Everything beyond ``max_pending`` is dropped with a
    warning, so memory and threads stay bounded however long the outage lasts.
    """

    def __init__(self, workers: int, max_pending: int) -> None:
        self._workers = workers
        self._max_pending = max_pending
        self._jobs: queue.SimpleQueue[Callable[[], None]] = queue.SimpleQueue()
        self._cond = threading.Condition()
        self._outstanding = 0  # queued + running
        self._started = False

    def submit(self, job: Callable[[], None]) -> bool:
        """Queue ``job`` and return at once. Returns False (job dropped) when too many are waiting."""
        with self._cond:
            if self._outstanding >= self._max_pending:
                return False
            self._outstanding += 1
            if not self._started:
                self._started = True
                for index in range(self._workers):
                    threading.Thread(
                        target=self._work, name=f"pr-pilot-save-{index}", daemon=True
                    ).start()
        self._jobs.put(job)
        return True

    def wait(self, timeout: float) -> bool:
        """Wait up to ``timeout`` seconds for queued saves to finish (tests, graceful shutdown)."""
        with self._cond:
            return self._cond.wait_for(lambda: self._outstanding == 0, timeout)

    def _work(self) -> None:
        while True:
            job = self._jobs.get()
            try:
                job()
            except Exception:  # the jobs already catch everything; this keeps the worker alive
                logger.exception("PR Pilot save worker error")
            finally:
                with self._cond:
                    self._outstanding -= 1
                    if self._outstanding == 0:
                        self._cond.notify_all()


_save_queue = _SaveQueue(SAVE_WORKERS, MAX_PENDING_SAVES)


def _enqueue(job: Callable[[], None]) -> None:
    if not _save_queue.submit(job):
        logger.warning(
            "PR Pilot run was not saved: %d saves are already waiting on the database", MAX_PENDING_SAVES
        )


def submit_analysis_save(response: dict[str, Any]) -> None:
    """Save an analyze response in the background. Returns immediately and never raises."""
    _enqueue(lambda: save_analysis(response))


def submit_execution_save(
    request: dict[str, Any], result: dict[str, Any] | None, error: str = ""
) -> None:
    """Save an execute request in the background. Returns immediately and never raises."""
    _enqueue(lambda: save_execution(request, result, error))


def wait_for_pending_saves(timeout: float = 5.0) -> bool:
    """Wait for background saves to finish; True when none are left."""
    return _save_queue.wait(timeout)
