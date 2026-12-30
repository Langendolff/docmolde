"""An MCP server, so AI assistants (Claude Code, Claude Desktop...) can edit
documents with docmolde: ``docmolde mcp``. Needs the optional ``mcp`` package
(``pip install 'docmolde[mcp]'``).

The tools are plain functions, usable without the server.
"""
import functools
import os

from . import api
from .errors import DocmoldeError, TextError

INSTRUCTIONS = """\
docmolde edits Word (.docx) documents through compact text, keeping their \
formatting. Workflow: call extract to read a document as docmolde text (the % \
lines at the top explain the format and list the paragraph classes). For a few \
changes, call replace with exact snippets of that text; to rewrite much of it, \
call apply with the whole edited text. Both write a new file and check it; the \
original is never changed. Keep [#n] and {#n} markers unless the user asks to \
move or delete what they stand for, and use only classes from the legend. \
Headers, footers and notes follow the body in sections [@name]; a section \
left out of the edited text stays unchanged."""


def _path(p):
    return os.path.abspath(os.path.expanduser(p))


def _check_output(document, output):
    if _path(document) == _path(output):
        raise ValueError("output must be a different file from the original document")


def _result(document, text, output, lang, track=False, author=None):
    try:
        r = api.verify(_path(document), text, _path(output), lang=lang, track=track, author=author)
    except TextError as e:
        where = f"line {e.line}: " if e.line else ""
        raise ValueError(f"the text does not apply: {where}{e.message}") from e
    original = api.extract(_path(document), lang=lang)
    out = dict(ok=r["ok"], output=_path(output), stats=r["stats"])
    removed = api.removed_refs(original, text)
    if removed:
        out["removed_objects_and_blocks"] = ["#" + n for n in removed]
    if r["differences"]:
        out["differences"] = [dict(item=i, expected=a, found=b) for i, a, b in r["differences"][:10]]
    return out


def extract(document: str, lang: str | None = None) -> str:
    """Read a .docx document as docmolde text: one line per paragraph, with
    its formatting class, objects {#n}, blocks [#n] and editable tables. The %
    lines at the top describe the format. lang: "pt" or "en" for the legend
    (default: the system language)."""
    try:
        return api.extract(_path(document), lang=lang)
    except DocmoldeError as e:
        raise ValueError(str(e)) from e


def apply(document: str, text: str, output: str, lang: str | None = None,
          track: bool = False, author: str | None = None) -> dict:
    """Apply a whole edited docmolde text onto the original document and write
    the result to output (a new .docx; the original is not changed). Checks
    the result and reports what was kept and rebuilt, and any objects or
    blocks the text removed. track=true writes the edits as tracked changes
    (by author, default "docmolde") for the user to review in Word."""
    _check_output(document, output)
    return _result(document, text, output, lang, track, author)


def replace(document: str, replacements: list[dict[str, str]], output: str,
            lang: str | None = None, track: bool = False, author: str | None = None) -> dict:
    """Edit a document by replacing snippets of its docmolde text, as extract
    returns it, and write the result to output (a new .docx). Each replacement
    is {"old": "...", "new": "..."}; "old" must occur exactly once in the text
    (include more of the line to make it unique). Cheaper than apply for a few
    changes, since the rest of the text is not sent again. track=true writes
    the edits as tracked changes (by author, default "docmolde")."""
    _check_output(document, output)
    text = api.extract(_path(document), lang=lang)
    for k, rep in enumerate(replacements, 1):
        old, new = rep.get("old"), rep.get("new")
        if not isinstance(old, str) or not isinstance(new, str) or not old:
            raise ValueError(f"replacement {k}: needs non-empty \"old\" and a \"new\" string")
        n = text.count(old)
        if n != 1:
            raise ValueError(f"replacement {k}: \"old\" occurs {n} times in the text; it must occur once")
        text = text.replace(old, new)
    return _result(document, text, output, lang, track, author)


def measure(document: str) -> dict:
    """Compare the size of the document's XML, its docmolde text and its plain
    text, in tokens, with counts of classes, blocks, objects and tables."""
    try:
        return api.measure(_path(document))
    except DocmoldeError as e:
        raise ValueError(str(e)) from e


def build_server():
    try:
        from mcp.server.mcpserver import MCPServer
        from mcp.server.mcpserver.exceptions import ToolError
        from mcp.types import ToolAnnotations
    except ImportError as e:
        import sys

        from .i18n import default_lang, t
        key = "mcp.python" if sys.version_info < (3, 11) else "mcp.missing_sdk"
        raise DocmoldeError(t(key, default_lang())) from e
    from . import __version__
    server = MCPServer("docmolde", version=__version__, instructions=INSTRUCTIONS)
    read = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
    write = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)

    def expected(fn):
        """Report docmolde's own errors to the model (other exceptions stay hidden)."""
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except (ValueError, DocmoldeError, FileNotFoundError) as e:
                raise ToolError(str(e)) from e
        return wrapper

    server.tool(annotations=read)(expected(extract))
    server.tool(annotations=read)(expected(measure))
    server.tool(annotations=write)(expected(replace))
    server.tool(annotations=write)(expected(apply))
    return server


def main():
    build_server().run("stdio")
