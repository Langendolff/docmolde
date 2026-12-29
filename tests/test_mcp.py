"""The MCP server: its tools as functions, and a real session over stdio."""
import json
import sys

import pytest

import docmolde
from docmolde import mcp_server as srv


def test_extract_and_replace(report, out):
    text = srv.extract(report, lang="en")
    assert "[center-bold] A SAMPLE REPORT FOR DOCMOLDE" in text
    r = srv.replace(report, [{"old": "A SAMPLE REPORT FOR DOCMOLDE", "new": "AN EDITED REPORT"}], out, lang="en")
    assert r["ok"] and r["stats"]["paragraphs_rebuilt"] == 1 and "removed_objects_and_blocks" not in r
    assert "[center-bold] AN EDITED REPORT" in docmolde.extract(out, lang="en")


def test_replace_needs_a_unique_snippet(report, out):
    with pytest.raises(ValueError, match="occurs 0 times"):
        srv.replace(report, [{"old": "no such text", "new": "x"}], out)
    with pytest.raises(ValueError, match="occurs [2-9]"):
        srv.replace(report, [{"old": "[empty", "new": "x"}], out, lang="en")
    with pytest.raises(ValueError, match="different file"):
        srv.replace(report, [{"old": "A SAMPLE", "new": "x"}], report)


def test_apply_reports_errors_and_removals(report, out):
    text = srv.extract(report, lang="en")
    with pytest.raises(ValueError, match=r"line \d+: .*NoSuchClass"):
        srv.apply(report, text.replace("[Heading1]", "[NoSuchClass]", 1), out, lang="en")
    r = srv.apply(report, text.replace("{#6 picture}", ""), out, lang="en")
    assert r["ok"] and r["removed_objects_and_blocks"] == ["#6"]


def test_measure(report):
    m = srv.measure(report)
    assert m["docmolde"] < m["xml"] and m["tables"] == 1


def test_stdio_session(report, out):
    pytest.importorskip("mcp", reason="the mcp package needs Python 3.11+")
    import anyio
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def session():
        params = StdioServerParameters(command=sys.executable, args=["-m", "docmolde", "mcp"])
        async with stdio_client(params) as (read, write), ClientSession(read, write) as s:
            init = await s.initialize()
            tools = {t.name: t for t in (await s.list_tools()).tools}
            text = await s.call_tool("extract", {"document": report, "lang": "en"})
            done = await s.call_tool("replace", {"document": report, "output": out, "lang": "en",
                                                 "replacements": [{"old": "[center] Sample City", "new": "[center] Other City"}]})
            bad = await s.call_tool("replace", {"document": report, "output": out,
                                                "replacements": [{"old": "nowhere", "new": "x"}]})
            return init, tools, text, done, bad

    init, tools, text, done, bad = anyio.run(session)
    assert init.server_info.name == "docmolde" and "docmolde" in (init.instructions or "")
    assert set(tools) == {"extract", "apply", "replace", "measure"}
    assert tools["extract"].annotations.read_only_hint is True
    assert "[center-bold] A SAMPLE REPORT FOR DOCMOLDE" in text.content[0].text
    assert json.loads(done.content[0].text)["ok"] is True
    assert "Other City" in docmolde.extract(out, lang="en")
    assert bad.is_error and "occurs 0 times" in bad.content[0].text


def test_stdio_reports_a_missing_file(tmp_path):
    pytest.importorskip("mcp", reason="the mcp package needs Python 3.11+")
    import anyio
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def session():
        params = StdioServerParameters(command=sys.executable, args=["-m", "docmolde", "mcp"])
        async with stdio_client(params) as (read, write), ClientSession(read, write) as s:
            await s.initialize()
            return await s.call_tool("extract", {"document": str(tmp_path / "missing.docx")})

    r = anyio.run(session)
    assert r.is_error and "missing.docx" in r.content[0].text
