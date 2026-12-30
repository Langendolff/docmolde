"""Public Python API.

    import docmolde
    text = docmolde.extract("model.docx")
    ...                                   # an AI or a person edits text
    docmolde.apply("model.docx", text, "out.docx")
"""
import os
import re
import zipfile

from .formats import docx as _docx
from .i18n import default_lang


def _lang(lang):
    return lang or default_lang()


def _check_format(path):
    ext = os.path.splitext(str(path))[1].lower()
    if ext not in (".docx", ".docm", ".dotx", ".dotm"):
        from .errors import UnsupportedDocument
        from .i18n import t
        raise UnsupportedDocument(t("err.not_docx", _lang(None), path=path))


def extract(path, lang=None):
    """Return the docmolde text of a document."""
    _check_format(path)
    return _docx.extract_text(_docx.Doc(path, _lang(lang)))


def _track(track, author):
    if not track:
        return None
    return dict(author=author or "docmolde")


def apply(original, text, output, lang=None, track=False, author=None):
    """Apply edited text to ``original`` and write the result to ``output``.

    Returns counts of what was kept, rebuilt and removed. Raises
    ``docmolde.TextError`` (with ``.line``) when the text cannot be applied;
    nothing is written then. With ``track=True`` the edits are written as
    tracked changes by ``author`` (default "docmolde"), to review in Word.
    """
    _check_format(original)
    return _docx.apply_text(original, text, output, _lang(lang), track=_track(track, author))


def _canon_segs(segs):
    """Absolute formatting of a paragraph, with object numbers ignored."""
    return tuple(("a",) if sg[0] == "a" else ("t", sg[1], sg[2]) for sg in segs)


def _canon_table(rows):
    return tuple(tuple((fill, tuple(_canon_segs(p) for p in paras)) for fill, paras in row) for row in rows)


def _written(trace):
    out = []
    for it in trace:
        if it[0] == "p":
            out.append(("p", it[1], it[2], _canon_segs(it[3])))
        elif it[0] == "tbl":
            out.append(("tbl", _canon_table(it[1])))
        else:
            out.append(it)
    return out


def _found(doc):
    out = _written(_docx.trace_items(doc, doc.items))
    for part in doc.parts:
        out.append(("part", part["key"]))
        out += _written(_docx.trace_items(doc, part["items"]))
    return out


def _show(item):
    if item[0] == "p":
        return "".join(s[1] if s[0] == "t" else "{#}" for s in item[3])
    if item[0] == "part":
        return f"[@{item[1]}]"
    if item[0] == "tbl":
        return " / ".join("|".join("".join(s[1] for p in c[1] for s in p if s[0] == "t") for c in r)
                          for r in item[1])[:120]
    return f"[{item[1]}]"


def _compare(exp, got):
    diffs = []
    for i, (a, b) in enumerate(zip(exp, got)):
        if a != b:
            note = "  (formatting differs)" if _show(a) == _show(b) else ""
            diffs.append((i + 1, _show(a), _show(b) + note))
    if len(exp) != len(got):
        diffs.append((min(len(exp), len(got)) + 1, f"{len(exp)} items", f"{len(got)} items"))
    return diffs


def _verify_tracked(original, text, output, lang, track):
    """Apply with tracked changes and check that accepting them all gives what
    a plain apply writes, and that rejecting them all gives the original."""
    import tempfile

    from .formats import docx_track
    stats = _docx.apply_text(original, text, output, lang, track=track)
    with tempfile.TemporaryDirectory() as tmp:
        plain = os.path.join(tmp, "plain.docx")
        r = verify(original, text, plain, lang)
        diffs = [(i, "(plain) " + a, b) for i, a, b in r["differences"]]
        names = set(_docx.Doc(original, lang).files)
        for accept, base, label in ((True, plain, "accept all"), (False, original, "reject all")):
            want = docx_track.resolved_copy(base, os.path.join(tmp, f"want{accept}.docx"), accept, names)
            got = docx_track.resolved_copy(output, os.path.join(tmp, f"got{accept}.docx"), accept, names)
            diffs += [(i, f"({label}) " + a, b) for i, a, b in
                      _compare(_found(_docx.Doc(want, lang)), _found(_docx.Doc(got, lang)))]
    with zipfile.ZipFile(original) as zo, zipfile.ZipFile(output) as zn:
        changed = [n for n in zo.namelist()
                   if n != "word/document.xml" and n not in names
                   and (n not in zn.namelist() or zo.read(n) != zn.read(n))]
    return dict(ok=not diffs and not changed, stats=stats, differences=diffs, changed_parts=changed)


def verify(original, text, output, lang=None, track=False, author=None):
    """Apply ``text`` and check the result.

    Re-reads ``output`` and compares every paragraph (paragraph format, run
    format, and the bold/italic/sub/superscript of each piece of text), every
    table (text, formatting and shading of each cell) and every block with
    what applying the text wrote, and checks that every part of the package
    other than the main document, headers, footers and notes is unchanged.
    Returns a dict with ``ok``, ``stats``, ``differences`` and
    ``changed_parts``. With ``track=True`` the edits are written as tracked
    changes, and verify checks that accepting them all gives what a plain
    apply writes and that rejecting them all gives the original back.
    """
    lang = _lang(lang)
    _check_format(original)
    if track:
        return _verify_tracked(original, text, output, lang, _track(track, author))
    trace = []
    stats = _docx.apply_text(original, text, output, lang, trace=trace)
    exp = _written(trace)
    new_doc = _docx.Doc(output, lang)
    got = _found(new_doc)
    diffs = _compare(exp, got)
    with zipfile.ZipFile(original) as zo, zipfile.ZipFile(output) as zn:
        changed = [n for n in zo.namelist()
                   if n != "word/document.xml" and n not in new_doc.files
                   and (n not in zn.namelist() or zo.read(n) != zn.read(n))]
    return dict(ok=not diffs and not changed, stats=stats, differences=diffs, changed_parts=changed)


def _sections(text):
    """docmolde text -> {part name or None for the body: its lines}, legend left out."""
    out, cur = {None: []}, None
    for line in text.splitlines():
        if line.startswith("%"):
            continue
        m = _docx.PART_RE.match(line)
        if m:
            cur = m.group(1)
            out[cur] = []
        else:
            out[cur].append(line)
    return out


def removed_refs(original_text, text):
    """Numbers of the objects {#n} and blocks [#n] of original_text missing from
    text. A header, footer or note left out of text stays as it was, so its
    objects are not counted as removed."""
    def refs(lines):
        return set(re.findall(r"(?<!\\)[{\[]#(\d+)", "\n".join(lines)))
    before, after = _sections(original_text), _sections(text)
    gone = set()
    for name, lines in before.items():
        if name is None or name in after:
            gone |= refs(lines)
    kept = set().union(*(refs(lines) for lines in after.values()))
    return sorted(gone - kept, key=int)


def count_tokens(text):
    """Token count with tiktoken (cl100k) when installed, else an estimate.

    Returns (count, method). Counts are a guide for comparing sizes; each AI
    model has its own tokenizer.
    """
    try:
        import tiktoken
        return len(tiktoken.get_encoding("cl100k_base").encode(text)), "tiktoken cl100k"
    except Exception:
        return round(len(text) / 3.5), "estimate (chars / 3.5)"


def measure(path, lang=None):
    """Compare the size of the raw XML, the docmolde text and the bare text."""
    _check_format(path)
    doc = _docx.Doc(path, _lang(lang))
    xml = "".join(x.decode("utf-8") for x in [doc.xml] + [data for data, _ in doc.files.values()])
    sem = _docx.extract_text(doc)
    roots = [doc.body] + [part["container"] for part in doc.parts]
    plain = "\n".join("".join(x.text or "" for x in p.iter(_docx.W + "t"))
                      for root in roots for p in root.iter(_docx.W + "p"))
    xml_n, method = count_tokens(xml)
    return dict(
        method=method,
        xml=xml_n,
        docmolde=count_tokens(sem)[0],
        plain=count_tokens(plain)[0],
        classes=len(doc.classes),
        blocks=len(doc.blocks),
        objects=len(doc.atoms),
        tables=len(doc.tables),
        parts=len(doc.parts),
    )
