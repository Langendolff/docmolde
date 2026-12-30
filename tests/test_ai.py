"""docmolde ai, with a fake Claude client: no network, no credentials, no cost."""
from types import SimpleNamespace as NS

import pytest

import docmolde
from docmolde import ai
from docmolde.cli import main


class FakeStream:
    def __init__(self, message):
        self.message = message

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        for block in self.message.content:
            if block.type == "text":
                yield NS(type="content_block_delta", delta=NS(type="text_delta", text=block.text))

    def get_final_message(self):
        return self.message


class FakeClient:
    """Answers each request with the next of ``answers`` (a function of the
    document text, or a ready message)."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []
        self.beta = NS(messages=NS(stream=self.stream))

    def stream(self, **kwargs):
        self.calls.append(kwargs)
        doc = kwargs["messages"][0]["content"][0]["text"].removeprefix("<document>\n").removesuffix("</document>")
        answer = self.answers.pop(0)
        if callable(answer):
            answer = answer(doc)
        if isinstance(answer, str):
            answer = message(answer)
        return FakeStream(answer)


def message(text, stop="end_turn", category=None):
    return NS(content=[NS(type="thinking", thinking=""), NS(type="text", text=text)], stop_reason=stop,
              stop_details=NS(category=category) if category else None,
              usage=NS(input_tokens=100, output_tokens=50, cache_read_input_tokens=0,
                       cache_creation_input_tokens=0))


def retitle(doc):
    return doc.replace("A SAMPLE REPORT FOR DOCMOLDE", "A REPORT WRITTEN BY AN AI")


def test_edit_applies_the_answer(report, out):
    client = FakeClient(retitle)
    r = ai.edit(report, "Change the title", out, lang="en", client=client)
    assert r["verify"]["ok"] and r["attempts"] == 1 and r["removed"] == []
    assert "A REPORT WRITTEN BY AN AI" in docmolde.extract(out, lang="en")
    call = client.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["fallbacks"] == "default" and call["betas"] == ["server-side-fallback-2026-07-01"]
    assert "Change the title" in call["messages"][0]["content"][1]["text"]
    assert "output_config" not in call                       # model default effort


def test_errors_go_back_to_the_model(report, out):
    client = FakeClient(lambda doc: retitle(doc).replace("[Heading1]", "[NoSuchClass]", 1), retitle)
    r = ai.edit(report, "Change the title", out, lang="en", client=client, effort="high")
    assert r["attempts"] == 2 and r["verify"]["ok"]
    retry = client.calls[1]["messages"]
    assert retry[1]["role"] == "assistant" and retry[1]["content"][0].type == "thinking"  # sent back unchanged
    assert "NoSuchClass" in retry[2]["content"] and "line" in retry[2]["content"]
    assert client.calls[1]["output_config"] == {"effort": "high"}
    assert r["usage"]["input_tokens"] == 200


def test_gives_up_after_the_tries(report, out):
    bad = lambda doc: doc.replace("[Heading1]", "[NoSuchClass]", 1)
    with pytest.raises(ai.AIError, match="2"):
        ai.edit(report, "x", out, lang="en", client=FakeClient(bad, bad), tries=2)
    import os
    assert not os.path.exists(out)
    assert not [f for f in os.listdir(os.path.dirname(out)) if f.endswith(".docx") and f != "report.docx"]


def test_refusal_and_truncation_stop(report, out):
    with pytest.raises(ai.AIError, match="cyber"):
        ai.edit(report, "x", out, lang="en", client=FakeClient(message("", "refusal", "cyber")))
    with pytest.raises(ai.AIError, match="did not fit"):
        ai.edit(report, "x", out, lang="en", client=FakeClient(message("...", "max_tokens")))


def test_code_fences_and_removed_objects(report, out):
    def answer(doc):
        doc = doc.replace("{#6 picture}", "")
        return "```text\n" + doc + "```\n"
    r = ai.edit(report, "Remove the picture", out, lang="en", client=FakeClient(answer))
    assert r["removed"] == ["6"]


def test_never_overwrites_the_original(report):
    with pytest.raises(ai.AIError):
        ai.edit(report, "x", report, lang="en", client=FakeClient(retitle))


def test_cli(report, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(ai, "_client", lambda: FakeClient(retitle))
    code = main(["--lang", "pt", "ia", report, "Troque o título", "--diff"])
    printed = capsys.readouterr()
    assert code == 0
    assert "+[center-bold] A REPORT WRITTEN BY AN AI" in printed.out
    assert "-ia.docx" in printed.out and "tentativas: 1" in printed.out
    assert "Claude está editando (tentativa 1)" in printed.err


def test_diff_ignores_the_legend():
    assert ai.diff("% a\nx\n", "% b\nx\n") == ""


def test_track_marks_the_changes_by_claude(report, tmp_path):
    import zipfile
    out = str(tmp_path / "t.docx")
    r = ai.edit(report, "retitle", out, lang="en", client=FakeClient(retitle), track=True)
    assert r["verify"]["ok"]
    assert 'w:author="Claude"' in zipfile.ZipFile(out).read("word/document.xml").decode()
