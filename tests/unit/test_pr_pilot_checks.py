from __future__ import annotations

from aegis_os import pr_pilot
from aegis_os.integrations.github import GitHubAPIError, GitHubIntegration, GitHubIssue
from aegis_os.pr_pilot_checks import (
    action_warnings,
    contributing_path,
    issue_warnings,
    unchecked_test_warnings,
)


def _issue(**extra):
    return GitHubIssue(owner="o", repo="r", number=1, title="t", body="b", html_url="u", **extra)


def test_an_issue_that_is_taken_or_blocked_is_flagged():
    found = issue_warnings(_issue(assignees=["sam"], labels=["Maintainer task", "bug"], blocked_by=[7]), "me")

    assert len(found) == 3
    assert "sam" in found[0] and "Maintainer task" in found[1] and "#7" in found[2]
    assert issue_warnings(_issue(assignees=["Me"]), "me") == []


def test_a_test_that_cannot_fail_is_flagged():
    assert "no assertions" in unchecked_test_warnings("print('leaked')\n")[0]
    assert "no test_ function" in unchecked_test_warnings("assert 1 == 2\n")[0]
    assert unchecked_test_warnings("def test_x():\n    assert f() == 1\n") == []
    assert unchecked_test_warnings("it('works', () => { expect(1).toBe(1) })") == []
    assert unchecked_test_warnings("") == []


def test_an_action_that_does_not_exist_is_flagged():
    class Client:
        def ref_exists(self, owner, repo, ref):
            return repo == "checkout"

    patch = "diff --git a/w.yml b/w.yml\n+      - uses: actions/checkout@v4\n+        uses: pypa/gh-action-publish@v2.0.2\n"

    found = action_warnings(patch, Client())

    assert len(found) == 1 and "pypa/gh-action-publish@v2.0.2" in found[0]


def test_the_github_client_reads_labels_blockers_and_refs(monkeypatch):
    def request(self, method, endpoint, payload=None):
        if endpoint.endswith("/issues/5"):
            return {"title": "T", "body": "B", "state": "open", "labels": [{"name": "Maintainer task"}], "assignees": []}
        if endpoint.endswith("blocked_by"):
            return [{"number": 3, "state": "open"}, {"number": 4, "state": "closed"}]
        if "/commits/" in endpoint:
            raise GitHubAPIError(404, endpoint, "Not Found")
        return []

    monkeypatch.setattr(GitHubIntegration, "_api_request", request)
    client = GitHubIntegration()

    issue = client.fetch_issue("https://github.com/o/r/issues/5")

    assert issue.labels == ["Maintainer task"] and issue.blocked_by == [3]
    assert client.ref_exists("o", "r", "v1") is False


def test_the_checklist_points_at_the_guide_the_repository_has():
    assert contributing_path(["docs/CONTRIBUTING.md"]) == "docs/CONTRIBUTING.md"
    assert contributing_path(["README.md"]) == ""
    assert contributing_path([]) is None
    first = pr_pilot.build_pr_guide("o", "r", 1, "me", "b", "c", contributing="")[0]
    assert "no contributing guide" in first.description and "CONTRIBUTING.md" not in first.command


def test_warnings_reach_the_result():
    class Client(GitHubIntegration):
        def fetch_issue(self, url):
            return _issue(labels=["Maintainer task"])

        def fetch_default_branch(self, owner, repo):
            return "main"

        def list_files(self, owner, repo, branch):
            return ["app.py"]

    def model(prompt, provider="nvidia", model=None):
        return {"summary": "s", "rootCause": "why", "tests": "print(1)\n"}

    result = pr_pilot.analyze_pr_issue(
        "https://github.com/o/r/issues/1", github_client=Client(), llm_caller=model
    )

    assert any("Maintainer task" in note for note in result.warnings)
    assert any("no assertions" in note for note in result.warnings)
    assert "## Why\nwhy" in result.pr_body
