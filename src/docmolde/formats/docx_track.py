"""Apply edits to a .docx as tracked changes (Word's "Track Changes").

What the text adds is marked as inserted (w:ins), what it removes is kept and
marked as deleted (w:del), and an edited paragraph is compared word by word
with its original, so only the words that changed are marked. Accepting every
change gives what a plain apply writes; rejecting every change gives the
original back (``resolve`` does both, for verify).
"""
import copy
import datetime
import difflib

from lxml import etree

from .docx import (
    TOKEN_RE, W, _column_map, _pair_score, _rpr_key, _run_flags_of, build_cell,
    build_paragraph, build_table, canon_cell, ln, place_block, ser, strip_rsid,
)
from ..textformat import take_shade

PPR_TAIL = ("sectPr", "pPrChange")   # what comes after w:rPr in w:pPr
CHANGE_WRAPPERS = ("ins", "del", "moveFrom", "moveTo")


class Tracker:
    """Author, date and revision ids for the changes of one apply."""

    def __init__(self, roots, author="docmolde", date=None):
        self.author = author or "docmolde"
        self.date = date or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        top = 0
        for root in roots:
            for el in root.iter():
                v = el.get(W + "id") if isinstance(el.tag, str) else None
                if v and v.lstrip("-").isdigit():
                    top = max(top, int(v))
        self.next_id = top + 1

    def el(self, tag):
        e = etree.Element(W + tag)
        e.set(W + "id", str(self.next_id))
        e.set(W + "author", self.author)
        e.set(W + "date", self.date)
        self.next_id += 1
        return e


# ---------------------------------------------------------------- marking

def _inside_change(el, stop):
    p = el.getparent()
    while p is not None and p is not stop:
        if ln(p) in CHANGE_WRAPPERS:
            return True
        p = p.getparent()
    return False


def _to_deleted_text(r):
    for t in r.iter(W + "t"):
        t.tag = W + "delText"
    for t in r.iter(W + "instrText"):
        t.tag = W + "delInstrText"


def _wrap_runs(root, kind, tracker):
    """Wrap every run under root (or root itself) in w:ins or w:del."""
    runs = [root] if ln(root) == "r" else [r for r in root.iter(W + "r") if not _inside_change(r, root)]
    for r in runs:
        if r.getparent() is not None and ln(r.getparent()) in CHANGE_WRAPPERS:
            continue
        wrapper = tracker.el(kind)
        if r.getparent() is not None:
            r.addprevious(wrapper)
        wrapper.append(r)
        if kind == "del":
            _to_deleted_text(r)
    return runs


def _mark_paragraph_mark(p, kind, tracker):
    ppr = p.find(W + "pPr")
    if ppr is None:
        ppr = etree.Element(W + "pPr")
        p.insert(0, ppr)
    rpr = ppr.find(W + "rPr")
    if rpr is None:
        rpr = etree.Element(W + "rPr")
        tail = next((c for c in ppr if ln(c) in PPR_TAIL), None)
        if tail is not None:
            tail.addprevious(rpr)
        else:
            ppr.append(rpr)
    rpr.insert(0, tracker.el(kind))


def mark(el, kind, tracker):
    """Mark a whole paragraph, table or block as inserted or deleted, in place."""
    paras = [el] if ln(el) == "p" else list(el.iter(W + "p"))
    for p in paras:
        for c in list(p):
            if ln(c) == "pPr":
                continue
            if ln(c) == "r" or (ln(c) not in CHANGE_WRAPPERS and c.find(f".//{W}r") is not None):
                _wrap_runs(c, kind, tracker)
        _mark_paragraph_mark(p, kind, tracker)
    for tr in el.iter(W + "tr"):
        trpr = tr.find(W + "trPr")
        if trpr is None:
            trpr = etree.Element(W + "trPr")
            tblprex = tr.find(W + "tblPrEx")
            if tblprex is not None:
                tblprex.addnext(trpr)
            else:
                tr.insert(0, trpr)
        trpr.append(tracker.el(kind))
    return el


def _wrapped(elements, kind, tracker):
    """Copies of an object's elements, marked as inserted or deleted."""
    out = []
    for e in elements:
        e = copy.deepcopy(e)
        if ln(e) == "r":
            w = tracker.el(kind)
            w.append(e)
            if kind == "del":
                _to_deleted_text(e)
            out.append(w)
        else:
            if ln(e) not in CHANGE_WRAPPERS:
                _wrap_runs(e, kind, tracker)
            out.append(e)
    return out


# ---------------------------------------------------------------- an edited paragraph

def _units_of_original(doc, item):
    """The original paragraph as ("c", char, rPr) and ("a", atom id, elements)."""
    chars = [(ch, rpr) for rpr, _, text in item[4] for ch in text]
    units, k = [], 0
    for s in item[2]:
        if s[0] == "a":
            units.append(("a", s[1], doc.atoms[s[1]][1]))
        else:
            for _ in s[1]:
                units.append(("c", chars[k][0], chars[k][1]))
                k += 1
    return units


def _tokens(units):
    """Units grouped into words, spaces and punctuation; an object is a token."""
    out, k = [], 0
    while k < len(units):
        if units[k][0] == "a":
            out.append(("\x00%d" % units[k][1], [k]))
            k += 1
            continue
        j = k
        while j < len(units) and units[j][0] == "c":
            j += 1
        text = "".join(u[1] for u in units[k:j])
        pos = k
        for tok in TOKEN_RE.findall(text):
            out.append((tok, list(range(pos, pos + len(tok)))))
            pos += len(tok)
        k = j
    return out


def _same_format(a, b):
    return _rpr_key(a) == _rpr_key(b) and _run_flags_of(a) == _run_flags_of(b)


def _add_text_run(parent, rpr, text, deleted=False):
    r = etree.SubElement(parent, W + "r")
    if rpr is not None:
        r.append(strip_rsid(copy.deepcopy(rpr)))
    buf = []

    def flush():
        if buf:
            t = etree.SubElement(r, W + ("delText" if deleted else "t"))
            t.text = "".join(buf)
            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            buf.clear()
    for ch in text:
        if ch == "\t":
            flush()
            etree.SubElement(r, W + "tab")
        elif ch == "\n":
            flush()
            etree.SubElement(r, W + "br")
        else:
            buf.append(ch)
    flush()
    return r


def _emit_chars(p, chars, tracker, kind=None, old=None):
    """Runs for chars [(char, rPr)], grouped by format; inside w:ins/w:del for
    kind. old: the original rPr of each char, for w:rPrChange."""
    parent = p
    if kind and chars:                 # one revision for the whole stretch
        parent = tracker.el(kind)
        p.append(parent)
    k = 0
    while k < len(chars):
        j = k + 1
        while (j < len(chars) and chars[j][1] is chars[k][1]
               and (old is None or old[j] is old[k])):
            j += 1
        text = "".join(c for c, _ in chars[k:j])
        r = _add_text_run(parent, chars[k][1], text, deleted=kind == "del")
        if old is not None and old[k] is not None and chars[k][1] is not None and old[k] is not chars[k][1]:
            rpr = r.find(W + "rPr")
            chg = tracker.el("rPrChange")
            prev = strip_rsid(copy.deepcopy(old[k]))
            for e in prev.findall(W + "rPrChange"):
                prev.remove(e)
            chg.append(prev)
            rpr.append(chg)
        elif old is not None and (old[k] is None) != (chars[k][1] is None):
            r_pr = r.find(W + "rPr")
            if r_pr is None:
                r_pr = etree.Element(W + "rPr")
                r.insert(0, r_pr)
            chg = tracker.el("rPrChange")
            prev = copy.deepcopy(old[k]) if old[k] is not None else etree.Element(W + "rPr")
            chg.append(prev)
            r_pr.append(chg)
        k = j


def tracked_edit(doc, original, sig, segs, tracker):
    """The edited paragraph with its differences from original marked."""
    log = []
    new_p = build_paragraph(doc, sig, segs, original, log=log)
    old_units = _units_of_original(doc, original)
    a, b = _tokens(old_units), _tokens(log)
    p = etree.Element(W + "p")
    if new_p.find(W + "pPr") is not None:
        p.append(new_p.find(W + "pPr"))
    ends = [e for e in new_p if ln(e) == "bookmarkEnd"]
    for op, a1, a2, b1, b2 in difflib.SequenceMatcher(
            a=[t for t, _ in a], b=[t for t, _ in b], autojunk=False).get_opcodes():
        old_ix = [i for _, ix in a[a1:a2] for i in ix]
        new_ix = [i for _, ix in b[b1:b2] for i in ix]
        if op == "equal":
            run, olds = [], []
            for i, j in zip(old_ix, new_ix):
                if log[j][0] == "a":
                    if run:
                        _emit_chars(p, run, tracker, old=olds)
                        run, olds = [], []
                    for e in log[j][2]:
                        p.append(e)
                    continue
                orpr, nrpr = old_units[i][2], log[j][2]
                keep = orpr if _same_format(orpr, nrpr) else nrpr
                run.append((log[j][1], keep))
                olds.append(keep if keep is orpr else orpr)
            if run:
                _emit_chars(p, run, tracker, old=olds)
            continue
        if old_ix:                     # deleted: the original's text and objects
            run = []
            for i in old_ix:
                u = old_units[i]
                if u[0] == "a":
                    _emit_chars(p, run, tracker, "del")
                    run = []
                    for e in _wrapped(u[2], "del", tracker):
                        p.append(e)
                else:
                    run.append((u[1], u[2]))
            _emit_chars(p, run, tracker, "del")
        if new_ix:                     # inserted
            run = []
            for j in new_ix:
                u = log[j]
                if u[0] == "a":
                    _emit_chars(p, run, tracker, "ins")
                    run = []
                    for e in _wrapped(u[2], "ins", tracker):
                        p.append(e)
                else:
                    run.append((u[1], u[2]))
            _emit_chars(p, run, tracker, "ins")
    for e in ends:
        p.append(e)
    return p


# ---------------------------------------------------------------- tables

def tracked_table(doc, bid, new_rows, stats, tracker):
    tinfo = doc.tables[bid]
    ncols = len(tinfo["el"].find(W + "tblGrid"))
    if _column_map(tinfo["rows"], new_rows, ncols) is not None:
        # columns changed: Word cannot track that; the old table is deleted
        # and the new one inserted
        new = build_table(doc, bid, new_rows, stats)
        return [mark(copy.deepcopy(tinfo["el"]), "del", tracker), mark(new, "ins", tracker)]
    rows = tinfo["rows"]
    orig_keys = [tuple(canon_cell(c["text"]) for c in r["cells"]) for r in rows]
    new_keys = [tuple(canon_cell(c) for c in cells) for _, cells in new_rows]
    tbl = copy.deepcopy(tinfo["el"])
    for tr in tbl.findall(W + "tr"):
        tbl.remove(tr)
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=orig_keys, b=new_keys, autojunk=False).get_opcodes():
        if op == "equal":
            for i in range(i1, i2):
                tbl.append(copy.deepcopy(rows[i]["el"]))
                stats["table_rows_kept"] += 1
            continue
        n = min(i2 - i1, j2 - j1) if op == "replace" else 0
        for x in range(n):             # edited rows: changed cells only
            row, (lineno, cells) = rows[i1 + x], new_rows[j1 + x]
            if len(row["cells"]) != len(cells):
                tbl.append(mark(copy.deepcopy(row["el"]), "del", tracker))
                tbl.append(mark(_new_row(doc, tinfo, bid, rows, i1 + x, lineno, cells), "ins", tracker))
                continue
            tr = copy.deepcopy(row["el"])
            for tc in tr.findall(W + "tc"):
                tr.remove(tc)
            for tcell, text in zip(row["cells"], cells):
                if canon_cell(text) == canon_cell(tcell["text"]):
                    tr.append(copy.deepcopy(tcell["el"]))
                else:
                    tr.append(_tracked_cell(doc, tinfo, row, tcell, text, tracker))
            tbl.append(tr)
            stats["table_rows_rebuilt"] += 1
        for i in range(i1 + n, i2):    # deleted rows
            tbl.append(mark(copy.deepcopy(rows[i]["el"]), "del", tracker))
            stats["table_rows_removed"] += 1
        for j in range(j1 + n, j2):    # new rows
            lineno, cells = new_rows[j]
            near = i1 + n - 1 if i1 + n > 0 else 0
            tbl.append(mark(_new_row(doc, tinfo, bid, rows, min(near, len(rows) - 1), lineno, cells),
                            "ins", tracker))
            stats["table_rows_rebuilt"] += 1
    return [tbl]


def _new_row(doc, tinfo, bid, rows, ti, lineno, cells):
    from ..errors import TextError
    from ..i18n import t
    row = rows[ti]
    if len(row["cells"]) != len(cells):
        alt = [r for r in rows if len(r["cells"]) == len(cells)]
        if not alt:
            raise TextError(t("err.columns", doc.lang, bid=bid, cols=len(row["cells"]), cells=len(cells)), lineno)
        row = min(alt, key=lambda r: abs(rows.index(r) - ti))
    tr = copy.deepcopy(row["el"])
    for tc in tr.findall(W + "tc"):
        tr.remove(tc)
    for tcell, text in zip(row["cells"], cells):
        tr.append(build_cell(doc, tinfo, row, tcell, text))
    return tr


def _tracked_cell(doc, tinfo, row, tcell, text, tracker):
    """The original cell with its paragraphs deleted and the new ones inserted."""
    new = build_cell(doc, tinfo, row, tcell, text)
    tc = copy.deepcopy(tcell["el"])
    if canon_cell(take_shade(text)[1]) != canon_cell(take_shade(tcell["text"])[1]):
        for p in tc.findall(W + "p"):
            mark(p, "del", tracker)
        for p in new.findall(W + "p"):
            tc.append(mark(p, "ins", tracker))      # otherwise only the shading changed
    old_pr, new_pr = tc.find(W + "tcPr"), new.find(W + "tcPr")
    if ser(old_pr) != ser(new_pr) and new_pr is not None:
        new_pr = copy.deepcopy(new_pr)
        chg = tracker.el("tcPrChange")
        prev = copy.deepcopy(old_pr) if old_pr is not None else etree.Element(W + "tcPr")
        for e in prev.findall(W + "tcPrChange"):
            prev.remove(e)
        chg.append(prev)
        new_pr.append(chg)
        if old_pr is not None:
            tc.replace(old_pr, new_pr)
        else:
            tc.insert(0, new_pr)
    return tc


# ---------------------------------------------------------------- a container

def rebuild_tracked(doc, orig_items, items, stats, tracker):
    """Like docx.rebuild, with the differences marked. Paragraphs are matched
    in order: a moved paragraph is deleted where it was and inserted where it
    goes, so rejecting every change gives the original order back."""
    def key(it):
        if it[0] == "p":
            return ("p", it[1], doc.line_for(it[1], it[2]))
        return ("b", it[1])

    out = []

    def deleted(it):
        if it[0] == "p":
            p = copy.deepcopy(it[3])
            ppr = p.find(W + "pPr")
            if ppr is not None:
                for e in ppr.findall(W + "sectPr"):
                    ppr.remove(e)
            out.append(mark(p, "del", tracker))
            stats["paragraphs_removed"] += 1
        else:
            kind, el = doc.blocks[it[1]]
            if kind != "section":      # a section break is not tracked
                out.append(mark(copy.deepcopy(el), "del", tracker))

    def inserted(it):
        if it[0] == "p":
            out.append(mark(build_paragraph(doc, it[1], it[2]), "ins", tracker))
            stats["paragraphs_rebuilt"] += 1
        elif it[0] == "tbl":
            out.append(mark(build_table(doc, it[1], it[2], stats), "ins", tracker))
        else:
            new = place_block(doc, out, it[1])
            if new is not None:
                mark(new, "ins", tracker)

    orig_keys = [key(it) for it in orig_items]
    new_keys = [key(it) for it in items]
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=orig_keys, b=new_keys, autojunk=False).get_opcodes():
        if op == "equal":
            for x in range(i2 - i1):
                it, new = orig_items[i1 + x], items[j1 + x]
                if new[0] == "p":
                    p = copy.deepcopy(it[3])
                    ppr = p.find(W + "pPr")
                    if ppr is not None:
                        for e in ppr.findall(W + "sectPr"):
                            ppr.remove(e)
                    out.append(p)
                    stats["paragraphs_kept"] += 1
                elif new[0] == "tbl":
                    out.extend(tracked_table(doc, new[1], new[2], stats, tracker))
                else:
                    place_block(doc, out, new[1])
            continue
        # pair each new paragraph with the original it edits, in order
        last, used = i1 - 1, set()
        for j in range(j1, j2):
            new = items[j]
            best = None
            if new[0] == "p":
                score = 0.5
                for k in range(last + 1, i2):
                    it = orig_items[k]
                    if it[0] == "p" and it[1] == new[1]:
                        s = _pair_score(it[2], new[2])
                        if s >= score:
                            best, score = k, s
            elif new[0] in ("tbl", "blk"):
                best = next((k for k in range(last + 1, i2) if orig_items[k][0] == "blk"
                             and orig_items[k][1] == new[1]), None)
            if best is None:
                inserted(new)
                continue
            for k in range(last + 1, best):
                deleted(orig_items[k])
            used.add(best)
            last = best
            if new[0] == "p":
                out.append(tracked_edit(doc, orig_items[best], new[1], new[2], tracker))
                stats["paragraphs_rebuilt"] += 1
            elif new[0] == "tbl":
                out.extend(tracked_table(doc, new[1], new[2], stats, tracker))
            else:
                place_block(doc, out, new[1])
        for k in range(last + 1, i2):
            deleted(orig_items[k])
    return out


# ---------------------------------------------------------------- accept / reject

PROPERTY_CHANGES = ("rPrChange", "pPrChange", "tcPrChange", "trPrChange", "tblPrChange",
                    "sectPrChange", "tblGridChange", "numberingChange")


def resolve(root, accept=True):
    """Accept (or reject) every tracked change under root, in place. Bookmarks
    are removed too, since they are not tracked."""
    keep, drop = (("ins", "moveTo"), ("del", "moveFrom")) if accept else (("del", "moveFrom"), ("ins", "moveTo"))
    for tr in list(root.iter(W + "tr")):
        trpr = tr.find(W + "trPr")
        if trpr is not None:
            if any(ln(c) in drop for c in trpr):
                tr.getparent().remove(tr)
                continue
            for c in list(trpr):
                if ln(c) in keep:
                    trpr.remove(c)
    for p in list(root.iter(W + "p")):
        rpr = p.find(f"{W}pPr/{W}rPr")
        if rpr is None:
            continue
        if any(ln(c) in drop for c in rpr):
            if p.getparent() is not None:
                p.getparent().remove(p)
            continue
        for c in list(rpr):
            if ln(c) in keep:
                rpr.remove(c)
    for tag in drop:
        for el in list(root.iter(W + tag)):
            if el.getparent() is not None and ln(el.getparent()) != "rPr":
                el.getparent().remove(el)
    for tag in keep:
        for el in list(root.iter(W + tag)):
            parent = el.getparent()
            if parent is None or ln(parent) == "rPr":
                continue
            for c in list(el):
                el.addprevious(c)
            parent.remove(el)
    if not accept:
        for t in root.iter(W + "delText"):
            t.tag = W + "t"
        for t in root.iter(W + "delInstrText"):
            t.tag = W + "instrText"
    for tag in PROPERTY_CHANGES:
        for chg in list(root.iter(W + tag)):
            parent = chg.getparent()
            if parent is None:
                continue
            if accept:
                parent.remove(chg)
                continue
            inner = chg[0] if len(chg) else None
            kept = [c for c in parent if ln(c) in ("rPr", "sectPr")] if ln(parent) == "pPr" else []
            for c in list(parent):
                parent.remove(c)
            if inner is not None:
                for c in list(inner):
                    parent.append(c)
            for c in kept:
                parent.append(c)
    for tag in ("bookmarkStart", "bookmarkEnd"):
        for el in list(root.iter(W + tag)):
            el.getparent().remove(el)
    for tbl in list(root.iter(W + "tbl")):     # a table whose rows were all removed
        if tbl.find(W + "tr") is None and tbl.getparent() is not None:
            tbl.getparent().remove(tbl)
    for tag in ("hyperlink", "fldSimple", "smartTag"):   # a link whose text was removed
        for el in list(root.iter(W + tag)):
            if el.find(f".//{W}r") is None and el.getparent() is not None:
                el.getparent().remove(el)
    return root


def apply_tracked(doc, body_items, part_items, stats, tracker):
    """New children for the body and each edited part."""
    body = rebuild_tracked(doc, doc.items, body_items, stats, tracker)
    parts = {key: rebuild_tracked(doc, next(p for p in doc.parts if p["key"] == key)["items"], items,
                                  stats, tracker)
             for key, items in part_items.items()}
    return body, parts


def resolved_copy(path, output, accept, part_names):
    """Copy path to output with every tracked change accepted or rejected in
    the main document and in part_names."""
    import zipfile
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(output, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename == "word/document.xml" or info.filename in part_names:
                data = etree.tostring(resolve(etree.fromstring(data), accept))
            zout.writestr(info, data)
    return output

