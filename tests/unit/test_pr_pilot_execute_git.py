"""The execute pipeline against a real git repository (no network, no model)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from aegis_os import pr_pilot

ISSUE_URL = "https://github.com/octo/demo/issues/7"
PATCH = """diff --git a/app.py b/app.py
--- a/app.py
+++ b/app.py
@@ -1,2 +1,2 @@
 def greet(name):
-    return "Helo " + name
+    return "Hello " + name
"""


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def fake_github(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Redirect https://github.com/ clones to a local bare repository on branch "trunk"."""
    source = tmp_path / "source"
    source.mkdir()
    git(source, "init", "-q", "-b", "trunk")
    (source / "app.py").write_text('def greet(name):\n    return "Helo " + name\n')
    git(source, "add", "-A")
    git(source, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "init")
    bare = tmp_path / "hub" / "octo" / "demo.git"
    git(tmp_path, "clone", "-q", "--bare", str(source), str(bare))

    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", f"url.{(tmp_path / 'hub').as_uri()}/.insteadOf")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "https://github.com/")
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.setattr(pr_pilot, "WORKSPACES_DIR", tmp_path / "workspaces")
    return tmp_path


def test_commit_contains_only_the_patched_file(fake_github: Path) -> None:
    result = pr_pilot.execute_pr_pilot(ISSUE_URL, branch="fix-greeting", patch=PATCH, commit_message="fix: typo")

    clone = Path(result["workspace_path"])
    assert result["status"] == "COMMITTED_LOCAL"
    assert git(clone, "show", "--name-only", "--format=", "HEAD").split() == ["app.py"]
    assert git(clone, "status", "--porcelain") == ""
    assert "syntax check exit=0" in result["tests_output"]
    assert "Fixes #7" in git(clone, "log", "-1", "--format=%B")


def test_a_patch_that_does_not_apply_changes_nothing(fake_github: Path) -> None:
    result = pr_pilot.execute_pr_pilot(ISSUE_URL, patch=PATCH.replace("Helo", "Howdy"))

    assert result["status"] == "NO_CHANGES"
    assert list(Path(result["workspace_path"]).glob("*.rej")) == []


def test_syntax_errors_are_reported(fake_github: Path) -> None:
    result = pr_pilot.execute_pr_pilot(ISSUE_URL, patch=PATCH.replace('"Hello " + name', '"Hello " +'))

    assert "syntax check exit=1" in result["tests_output"]
    assert "SyntaxError" in result["tests_output"]
