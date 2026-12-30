"""Edit a document from a request in plain language, with Claude.

Needs the optional ``anthropic`` package (``pip install 'docmolde[ai]'``) and
Claude API credentials: ``ant auth login``, or ``ANTHROPIC_API_KEY``.
"""
import difflib
import os
import re
import tempfile

from . import api
from .errors import DocmoldeError, TextError
from .i18n import t

MODEL = "claude-opus-5-5"
MAX_TOKENS = 64000
FALLBACK_BETA = "server-side-fallback-2026-07-01"

SYSTEM = """\
You edit Word documents through the docmolde text format. The user gives you \
the whole document as docmolde text and a request; you return the whole \
document with the request carried out.

The format is described in the % lines at the top of the document. In short:
- One line per paragraph. A [name] tag at the start is the paragraph's class \
(its formatting); a line without a tag is a body paragraph. Use only classes \
listed in the legend, and pick the one whose description fits.
- **bold**, *italic*, ^superscript^, ~subscript~ and \\n are relative to the class.
- {#n ...} is an object (picture, note, field, link, bookmark) and [#n ...] \
a block (table of contents, section break, table). Keep them where they \
belong. You may move or delete them only if the request asks for it; never \
invent new numbers.
- After the body, a line [@name ...] starts a header, footer or note \
(header1, footer1, note1...); the lines up to the next [@...] are its text. \
Keep every [@...] line, and keep objects and blocks in their own part.
- Lines starting with | after [#n table] are table rows. Every row has the \
same number of cells; \\p separates paragraphs inside a cell and {shade} \
shades a cell.

Rules:
- Return the WHOLE document, from the first line to the last, and nothing \
else: no explanations and no code fences. The % legend lines may be left out.
- Change only what the request asks for. Copy every other line exactly as it is.
- Write new text in the language of the document."""


class AIError(DocmoldeError):
    """The model could not produce a document that applies."""


def _client():
    try:
        import anthropic
    except ImportError as e:
        raise AIError(t("ai.missing_sdk", api._lang(None))) from e
    try:
        return anthropic.Anthropic()
    except anthropic.AnthropicError as e:
        raise AIError(t("ai.no_credentials", api._lang(None))) from e


def _strip_fences(text):
    m = re.match(r"\s*```[\w-]*\n(.*?)\n```\s*$", text, re.S)
    return m.group(1) if m else text


def _ask(client, messages, model, effort, progress):
    kwargs = dict(
        model=model,
        max_tokens=MAX_TOKENS,
        system=SYSTEM,
        messages=messages,
        cache_control={"type": "ephemeral"},   # retries reuse the document
        betas=[FALLBACK_BETA],
        fallbacks="default",
    )
    if effort:
        kwargs["output_config"] = {"effort": effort}
    try:
        import anthropic
    except ImportError:                # a test client without the SDK installed
        anthropic = None
    try:
        return _stream(client, kwargs, progress)
    except Exception as e:
        no_auth = isinstance(e, TypeError) and "authentication" in str(e)   # SDK: nothing configured
        if no_auth or (anthropic is not None and isinstance(e, anthropic.AuthenticationError)):
            raise AIError(t("ai.no_credentials", api._lang(None))) from e
        if anthropic is not None and isinstance(e, anthropic.APIError):
            raise AIError(f"Claude API: {e}") from e
        raise


def _stream(client, kwargs, progress):
    with client.beta.messages.stream(**kwargs) as stream:
        written = 0
        for event in stream:
            if progress and event.type == "content_block_delta" and event.delta.type == "text_delta":
                written += len(event.delta.text)
                progress("writing", written)
        return stream.get_final_message()


def edit(path, request, output, *, lang=None, model=MODEL, effort=None, tries=3,
         client=None, progress=None, track=False, author=None):
    """Ask Claude to carry out ``request`` on the document at ``path``, and
    write the result to ``output``.

    The model gets the docmolde text and returns it edited. If the text does
    not apply, the error goes back to the model, up to ``tries`` times.
    With ``track=True`` the edits are written as tracked changes, by
    ``author`` (default "Claude"). Returns a dict with ``stats`` and
    ``verify`` (as ``docmolde.verify``), ``text`` (the applied text),
    ``original_text``, ``removed`` (numbers of objects and blocks the model
    deleted), ``attempts`` and ``usage``.
    """
    lang = api._lang(lang)
    if os.path.abspath(output) == os.path.abspath(path):
        raise AIError(t("ai.same_file", lang))
    original_text = api.extract(path, lang=lang)
    client = client or _client()
    messages = [{"role": "user", "content": [
        {"type": "text", "text": f"<document>\n{original_text}</document>"},
        {"type": "text", "text": f"<request>\n{request}\n</request>"},
    ]}]
    usage = dict(input_tokens=0, output_tokens=0, cache_read_input_tokens=0, cache_creation_input_tokens=0)
    out_dir = os.path.dirname(os.path.abspath(output))
    last_error = None
    for attempt in range(1, tries + 1):
        if progress:
            progress("attempt", attempt)
        msg = _ask(client, messages, model, effort, progress)
        for k in usage:
            usage[k] += getattr(msg.usage, k, 0) or 0
        if msg.stop_reason == "refusal":
            cat = getattr(getattr(msg, "stop_details", None), "category", None)
            raise AIError(t("ai.refused", lang, category=cat or "-"))
        if msg.stop_reason == "max_tokens":
            raise AIError(t("ai.too_long", lang))
        answer = _strip_fences("".join(b.text for b in msg.content if b.type == "text"))
        fd, tmp = tempfile.mkstemp(suffix=".docx", dir=out_dir)
        os.close(fd)
        try:
            result = api.verify(path, answer, tmp, lang=lang, track=track, author=author or "Claude")
        except TextError as e:
            os.unlink(tmp)
            last_error = e
            error = t("err.line", "en", line=e.line, msg=e.message) if e.line else e.message
            messages += [
                {"role": "assistant", "content": msg.content},
                {"role": "user", "content": t("ai.retry", "en", error=error)},
            ]
            continue
        os.replace(tmp, output)
        return dict(stats=result["stats"], verify=result, text=answer, original_text=original_text,
                    removed=api.removed_refs(original_text, answer),
                    attempts=attempt, usage=usage)
    raise AIError(t("ai.gave_up", lang, tries=tries, error=last_error))


def diff(before, after, name="document"):
    """A unified diff of two docmolde texts, legend lines left out."""
    strip = lambda s: [line for line in s.splitlines() if not line.startswith("%")]
    return "\n".join(difflib.unified_diff(strip(before), strip(after), f"{name} (before)",
                                          f"{name} (after)", lineterm="", n=1))
