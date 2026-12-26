from __future__ import annotations

import base64
import subprocess

import pytest

from aegis_os import pr_pilot
from aegis_os.integrations.github import GitHubIntegration, GitHubIssue
from aegis_os.pr_pilot_source import apply_edits, match_paths, mentioned_paths

BOT = 'import json\nimport os\n\n\ndef save(entries):\n    with open("log.json", "w") as f:\n        json.dump(entries, f)\n'
FIND = '    with open("log.json", "w") as f:\n        json.dump(entries, f)\n'
NEW = '    with open("log.tmp", "w") as f:\n        json.dump(entries, f)\n    os.replace("log.tmp", "log.json")\n'


def _git_apply(tmp_path, files: dict[str, str], patch: str) -> None:
    git = ["git", "-c", "core.autocrlf=false"]
    subprocess.run([*git, "init", "-q"], cwd=tmp_path, check=True)
    for name, content in files.items():
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content.encode())
    subprocess.run([*git, "apply", "-"], cwd=tmp_path, input=patch.encode(), check=True)


def test_names_in_an_issue_are_matched_to_repository_paths():
    tree = ["bot.py", "app/services/server.py", "a/util.py", "b/util.py", ".github/workflows/ci.yml"]

    names = mentioned_paths("See README.md and `services/server.py`, then bot.py. Also util.py")

    assert names[-1] == "README.md"
    assert match_paths(tree, names) == ["app/services/server.py", "bot.py"]
    assert match_paths(tree, ["bot.py (guess)", ".github/workflows/ci.yml"]) == ["bot.py", ".github/workflows/ci.yml"]
    assert match_paths(tree, ["https://github.com/o/r/blob/main/bot.py"]) == ["bot.py"]


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_the_patch_applies_with_git(tmp_path, newline):
    original = BOT.replace("\n", newline)

    patch, problems = apply_edits({"bot.py": original}, ["bot.py"], [("bot.py", FIND, NEW)])

    assert problems == []
    _git_apply(tmp_path, {"bot.py": original}, patch)
    assert (tmp_path / "bot.py").read_bytes().decode() == original.replace(
        FIND.replace("\n", newline), NEW.replace("\n", newline)
    )


def test_new_files_and_files_without_a_final_newline(tmp_path):
    original = "A = 1\nB = 2"

    patch, problems = apply_edits(
        {"c.py": original}, ["c.py"], [("c.py", "B = 2\n", "B = 3\n"), ("tests/test_c.py", "", "def test_c():\n    pass\n")]
    )

    assert problems == []
    _git_apply(tmp_path, {"c.py": original}, patch)
    assert (tmp_path / "c.py").read_text() == "A = 1\nB = 3"
    assert (tmp_path / "tests/test_c.py").read_text() == "def test_c():\n    pass\n"


@pytest.mark.parametrize(
    "edit",
    [
        ("bot.py", "not in the file\n", "x\n"),
        ("bot.py", FIND, "    with (:\n"),
        ("../outside.py", "", "x = 1\n"),
        ("other.py", "a\n", "b\n"),
        ("bot.py", "", "x = 1\n"),
    ],
)
def test_bad_edits_are_reported(edit):
    _, problems = apply_edits({"bot.py": BOT}, ["bot.py", "other.py"], [edit])

    assert problems


def test_edit_blocks_are_read_from_the_reply():
    reply = (
        '{"summary": "ok"}\n<<<EDIT bot.py>>>\n<<<FIND>>>\n' + FIND + "<<<REPLACE>>>\n" + NEW + "<<<END EDIT>>>\n"
        "<<<TESTS>>>\nassert True\n</TESTS>\n<<<PR_BODY>>>\nFixes #1\n<<<END PR_BODY>>>\n"
    )

    data = pr_pilot.parse_analysis_reply(reply)

    assert data["edits"] == [("bot.py", FIND, NEW)]
    assert data["tests"] == "assert True"
    assert data["prBody"] == "Fixes #1"


class _Issue:
    def __init__(self, body: str) -> None:
        self.title, self.body, self.comments = "Gap log is lost", body, []


class _GitHub:
    def __init__(self, body: str) -> None:
        self.body = body
        self.read: list[str] = []

    def fetch_issue(self, url):
        return _Issue(self.body)

    def fetch_default_branch(self, owner, repo):
        return "main"

    def list_files(self, owner, repo, branch):
        return ["bot.py", "README.md"]

    def read_file(self, owner, repo, path, branch):
        self.read.append(path)
        return BOT


def _analyze(body: str, *replies: dict):
    prompts: list[str] = []
    queue = list(replies)

    def caller(prompt, **_):
        prompts.append(prompt)
        return dict(queue.pop(0))

    client = _GitHub(body)
    result = pr_pilot.analyze_pr_issue("https://github.com/o/r/issues/1", github_client=client, llm_caller=caller)
    return result, prompts, client


def test_a_file_named_in_the_issue_is_sent_to_the_model():
    result, prompts, client = _analyze("The bug is in bot.py", {"summary": "ok", "edits": [("bot.py", FIND, NEW)]})

    assert len(prompts) == 1
    assert "===== bot.py =====" in prompts[0]
    assert client.read == ["bot.py"]
    assert result.files_read == ["bot.py"]
    assert result.analysis["patch"].startswith("diff --git a/bot.py b/bot.py")
    assert "edits" not in result.analysis


def test_files_named_by_the_model_are_read_in_a_second_pass():
    result, prompts, _ = _analyze(
        "The log is lost.",
        {"summary": "guess", "affected": ["bot.py (guess)"]},
        {"summary": "read", "edits": [("bot.py", FIND, NEW)]},
    )

    assert len(prompts) == 2
    assert "===== bot.py =====" not in prompts[0]
    assert result.analysis["summary"] == "read"
    assert result.files_read == ["bot.py"]


def test_edits_that_do_not_match_are_asked_for_again_then_shown_as_text():
    bad = {"summary": "ok", "edits": [("bot.py", "nothing like this\n", "x\n")]}

    result, prompts, _ = _analyze("See bot.py", bad, bad)

    assert len(prompts) == 2
    assert "A first attempt could not be used" in prompts[1]
    assert result.analysis["patch"].startswith("In bot.py, find:")
    assert "could not be turned into a patch" in result.analysis["risks"][0]


def test_github_files_are_listed_and_decoded(monkeypatch):
    client = GitHubIntegration(token="test")
    asked: list[str] = []
    replies = [
        {"tree": [{"path": "a", "type": "tree"}, {"path": "a/b c.py", "type": "blob"}]},
        {"encoding": "base64", "content": base64.b64encode(b"x = 1\n").decode()},
    ]
    monkeypatch.setattr(client, "_api_request", lambda method, endpoint: asked.append(endpoint) or replies.pop(0))

    assert client.list_files("o", "r", "release/1") == ["a/b c.py"]
    assert client.read_file("o", "r", "a/b c.py", "release/1") == "x = 1\n"
    assert asked == [
        "/repos/o/r/git/trees/release%2F1?recursive=1",
        "/repos/o/r/contents/a/b%20c.py?ref=release%2F1",
    ]


@pytest.mark.parametrize(
    "block",
    [
        "<<<EDIT bot.py>>>\n<<<FIND>>>\n{f}<<<END FIND>>>\n<<<REPLACE>>>\n{r}<<<END REPLACE>>>\n<<<END EDIT>>>",
        "<<<EDIT: bot.py>>>\n```python\n<<<FIND>>>\n{f}<<<REPLACE>>>\n{r}<<<END EDIT>>>\n```",
        "<<<EDIT>>>\nbot.py\n<<<SEARCH>>>\n{f}<<<REPLACE>>>\n{r}<<<END>>>",
        "<<<EDIT path='bot.py'>>>\n<<<FIND>>>\n```python\n{f}```\n<<<REPLACE>>>\n```python\n{r}```\n</EDIT>",
        "<<<<<<< SEARCH bot.py\n{f}=======\n{r}>>>>>>> REPLACE",
    ],
)
def test_edits_are_read_however_the_model_marks_them(block):
    reply = '{"summary": "ok"}\n' + block.format(f=FIND, r=NEW) + "\n"

    data = pr_pilot.parse_analysis_reply(reply)

    assert data["edits"] == [("bot.py", FIND, NEW)]


def test_an_edit_without_a_path_goes_to_the_only_file_read():
    patch, problems = apply_edits({"bot.py": BOT}, ["bot.py"], [("", FIND, NEW)])

    assert problems == []
    assert "b/bot.py" in patch


def test_a_missing_change_is_requested_on_its_own():
    result, prompts, _ = _analyze(
        "See bot.py",
        {"summary": "ok", "plan": ["Write a temp file"], "prBody": "## What\nI changed it."},
        {"edits": [("bot.py", FIND, NEW)]},
    )

    assert len(prompts) == 2
    assert "EDIT blocks only" in prompts[1]
    assert "- Write a temp file" in prompts[1]
    assert result.analysis["summary"] == "ok"
    assert result.analysis["patch"].startswith("diff --git")


def test_the_pull_request_never_claims_changes_or_tests_that_do_not_exist():
    claims = {"summary": "ok", "prBody": "## What\nCapped the report.\n\n## Testing\nAll tests passed."}

    result, _, _ = _analyze("See bot.py", claims, {})

    assert result.analysis["patch"] == ""
    assert "did not send a code change" in result.analysis["risks"][0]
    assert "Capped" not in result.pr_body
    assert "passed" not in result.pr_body


def test_testing_claims_are_replaced_with_an_unchecked_list():
    body = "## What\nAtomic write.\n\n## Testing\n- Tested it\n\n## Checklist\n- [x] Tests passing\n\nFixes #1"

    cleaned = pr_pilot.honest_pr_body(body, 1)

    assert "Atomic write." in cleaned
    assert "Tested it" not in cleaned
    assert "[x]" not in cleaned
    assert cleaned.count("Fixes #1") == 1


def test_an_edit_without_a_path_goes_to_the_file_that_holds_its_lines():
    sources = {"a.md": "# A\r\n\r\nold line\r\n", "b.md": "# B\r\n\r\nother\r\n"}

    patch, problems = apply_edits(sources, list(sources), [("", "old line\n", "new line\n"), ("path: b.md", "other\n", "more\n")])

    assert problems == []
    assert "+++ b/a.md" in patch and "+++ b/b.md" in patch


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_a_missing_import_is_added(tmp_path, newline):
    sources = {
        "pkg/use.py": "from pkg.rules import Filter\n\n\ndef build():\n    return Filter([])\n".replace("\n", newline),
        "pkg/rules.py": "DEFAULTS = ()\n\n\nclass Filter:\n    pass\n".replace("\n", newline),
    }

    patch, problems = apply_edits(sources, list(sources), [("pkg/use.py", "Filter([])\n", "Filter(DEFAULTS)\n")])

    assert problems == []
    _git_apply(tmp_path, sources, patch)
    assert "from pkg.rules import Filter, DEFAULTS" in (tmp_path / "pkg/use.py").read_text()


def test_a_name_that_cannot_be_imported_is_reported():
    patch, problems = apply_edits({"a.py": "x = 1\n"}, ["a.py"], [("a.py", "x = 1\n", "x = missing\n")])

    assert problems == ["After the edit, a.py uses missing but never imports or defines it."]


def test_a_missing_standard_library_import_is_added(tmp_path):
    original = '"""Doc."""\nimport json\n\n\ndef save(path):\n    json.dumps(path)\n'

    patch, problems = apply_edits({"s.py": original}, ["s.py"], [("s.py", "json.dumps(path)", "os.replace(path, path)")])

    assert problems == []
    _git_apply(tmp_path, {"s.py": original}, patch)
    assert (tmp_path / "s.py").read_text().startswith('"""Doc."""\nimport os\nimport json\n')


def test_a_file_the_model_edits_is_read_even_if_the_issue_name_was_ambiguous():
    files = {"a/bot.py": BOT, "b/bot.py": "x = 1\n", "util.py": "y = 2\n"}

    class Client(GitHubIntegration):
        def fetch_issue(self, url):
            return GitHubIssue(owner="o", repo="r", number=1, title="t", body="See bot.py and util.py", html_url=url)

        def fetch_default_branch(self, owner, repo):
            return "main"

        def list_files(self, owner, repo, branch):
            return list(files)

        def read_file(self, owner, repo, path, branch):
            return files[path]

    def model(prompt, provider="nvidia", model=None):
        return {"summary": "s", "edits": [("a/bot.py", FIND, NEW)]}

    result = pr_pilot.analyze_pr_issue("https://github.com/o/r/issues/1", github_client=Client(), llm_caller=model)

    assert result.analysis["patch"].startswith("diff --git a/a/bot.py")
    assert result.files_read == ["util.py", "a/bot.py"]


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_the_patch_still_applies_after_run_the_fix_tidies_it(tmp_path, newline):
    original = "a — é\nb\nc\n\n".replace("\n", newline)
    patch, problems = apply_edits({"doc.md": original}, ["doc.md"], [("doc.md", "b\n", "B\n")])

    assert problems == []
    _git_apply(tmp_path, {"doc.md": original}, pr_pilot._patch_text(patch + "\n\n"))
    assert (tmp_path / "doc.md").read_bytes().decode() == original.replace("b", "B")
