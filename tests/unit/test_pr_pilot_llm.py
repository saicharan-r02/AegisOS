from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage

from aegis_os import pr_pilot
from aegis_os.kernel import llm as llm_module


class _Reply:
    def __init__(self, content: str) -> None:
        self.content = content

    def invoke(self, messages):
        return AIMessage(content=self.content, response_metadata={"finish_reason": "length"})


def test_analysis_asks_for_no_thinking(monkeypatch):
    seen = {}

    def fake_get_llm(**kwargs):
        seen.update(kwargs)
        return _Reply('{"summary": "ok"}')

    monkeypatch.setattr(llm_module, "get_llm", fake_get_llm)

    assert pr_pilot._invoke_llm_for_analysis("prompt") == {"summary": "ok"}
    assert seen["thinking"] is False


def test_empty_answer_gives_a_readable_error(monkeypatch):
    monkeypatch.setattr(llm_module, "get_llm", lambda **kwargs: _Reply(""))

    with pytest.raises(ValueError, match="empty answer"):
        pr_pilot._invoke_llm_for_analysis("prompt")


@pytest.mark.parametrize(
    ("thinking", "expected"),
    [
        (True, {"force_nonempty_content": True}),
        (False, {"force_nonempty_content": True, "enable_thinking": False}),
    ],
)
def test_thinking_switch_reaches_the_request(monkeypatch, thinking, expected):
    monkeypatch.setenv("NVIDIA_API_KEY", "test-key")

    model = llm_module.get_llm(
        model="nvidia/nemotron-3-ultra-550b-a55b", max_tokens=16, thinking=thinking
    )

    assert model.extra_body == {"chat_template_kwargs": expected}


GOOD = """{"summary": "ok", "prTitle": "Fix it"}
<<<PATCH>>>
--- a/x.py
+++ b/x.py
@@ -1 +1 @@
-print("a")
+print("b \\ {not json}")
<<<END PATCH>>>
<<<TESTS>>>
```python
def test_x():
    assert {"a": 1}
```
<<<END TESTS>>>
<<<PR_BODY>>>
## What
Says "hello".
<<<END PR_BODY>>>
"""


def test_code_blocks_need_no_escaping():
    data = pr_pilot.parse_analysis_reply(GOOD)

    assert data["summary"] == "ok"
    assert data["patch"].splitlines()[-1] == '+print("b \\ {not json}")'
    assert data["tests"].startswith("def test_x():")
    assert data["prBody"] == '## What\nSays "hello".'


def test_a_cut_off_block_is_dropped():
    data = pr_pilot.parse_analysis_reply('{"summary": "ok"}\n<<<PATCH>>>\n--- a/x.py\n+{half', cut_off=True)

    assert data == {"summary": "ok"}


class _Replies:
    def __init__(self, *contents: str) -> None:
        self.contents = list(contents)
        self.calls = 0

    def invoke(self, messages):
        self.calls += 1
        return AIMessage(content=self.contents.pop(0))


def test_an_unreadable_reply_is_asked_for_again(monkeypatch):
    model = _Replies('{"summary": "say "hi", then"}', '{"summary": "ok"}')
    monkeypatch.setattr(llm_module, "get_llm", lambda **kwargs: model)

    assert pr_pilot._invoke_llm_for_analysis("prompt") == {"summary": "ok"}
    assert model.calls == 2


def test_two_unreadable_replies_give_a_readable_error(monkeypatch):
    model = _Replies("nonsense {", "nonsense {")
    monkeypatch.setattr(llm_module, "get_llm", lambda **kwargs: model)

    with pytest.raises(ValueError, match="could not be read"):
        pr_pilot._invoke_llm_for_analysis("prompt")
    assert model.calls == 2
