"""Word (.docx) support.

Extraction groups paragraphs by formatting into classes and turns tables,
fields, pictures and other structures into blocks [#n] and objects {#n}.
Applying rebuilds word/document.xml from the original: paragraphs, table rows
and cells whose text did not change are copied from the original; only edited
or new ones are rebuilt from their class. Every other part of the package is
copied byte for byte.
"""
import collections
import copy
import difflib
import re
import zipfile

from lxml import etree

from ..errors import TextError, UnsupportedDocument
from ..i18n import t
from ..textformat import (
    SHADE_BY_LANG, absolute_marks, canon_cell, merge_segments, parse_inline,
    render_segments, row_line, split_cells, split_paras, take_shade,
)

WNS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = "{%s}" % WNS
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"

RPR_ORDER = [
    "rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "smallCaps", "strike",
    "dstrike", "outline", "shadow", "emboss", "imprint", "noProof", "snapToGrid",
    "vanish", "webHidden", "color", "spacing", "w", "kern", "position", "sz",
    "szCs", "highlight", "u", "effect", "bdr", "shd", "fitText", "vertAlign",
    "rtl", "cs", "em", "lang", "eastAsianLayout", "specVanish", "oMath",
]
TCPR_ORDER = ["cnfStyle", "tcW", "gridSpan", "hMerge", "vMerge", "tcBorders", "shd",
              "noWrap", "tcMar", "textDirection", "tcFitText", "vAlign", "hideMark"]
MARK_TAGS = ("b", "bCs", "i", "iCs", "vertAlign")
ATOM_RUN_CHILDREN = {
    "drawing": "image", "pict": "image", "object": "object",
    "footnoteReference": "note", "endnoteReference": "note",
    "sym": "symbol", "commentReference": "comment", "ruby": "ruby",
}
ATOM_ELEMENTS = {
    "hyperlink": "link", "fldSimple": "field", "oMath": "formula",
    "oMathPara": "formula", "sdt": "block", "ins": "change",
    "del": "change", "smartTag": "text", "customXml": "text",
}
LABELLED_KINDS = ("link", "text", "change")
IGNORED = {"proofErr", "permStart", "permEnd", "commentRangeStart",
           "commentRangeEnd", "lastRenderedPageBreak", "moveFromRangeStart",
           "moveFromRangeEnd", "moveToRangeStart", "moveToRangeEnd"}
JC_KEYS = {"center": "desc.center", "both": "desc.both", "right": "desc.right",
           "end": "desc.right", "left": "desc.left", "start": "desc.left"}


def ln(el):
    return etree.QName(el).localname if isinstance(el.tag, str) else ""


def wattr(el, name):
    return el.get(W + name) if el is not None else None


def is_on(el):
    if el is None:
        return False
    return wattr(el, "val") not in ("0", "false", "off", "none")


def strip_rsid(el):
    for e in el.iter():
        if not isinstance(e.tag, str):
            continue
        for a in list(e.attrib):
            if "rsid" in a.lower():
                del e.attrib[a]
    return el


def ser(el):
    return b"" if el is None else etree.tostring(el)


def insert_ordered(parent, el, order):
    """Insert el into parent at its place in the schema order, replacing any of its tag."""
    for old in parent.findall(el.tag):
        parent.remove(old)
    pos = order.index(ln(el))
    idx = len(parent)
    for k, ch in enumerate(parent):
        if ln(ch) in order and order.index(ln(ch)) > pos:
            idx = k
            break
    parent.insert(idx, el)


def cell_fill(tc):
    pr = tc.find(W + "tcPr")
    shd = pr.find(W + "shd") if pr is not None else None
    fill = wattr(shd, "fill")
    if fill is None or fill.lower() in ("auto", "ffffff"):
        fill = None
    return fill, shd


# ---------------------------------------------------------------- analysis

class Doc:
    """A parsed .docx: body items, paragraph classes, blocks and objects."""

    def __init__(self, path, lang="en"):
        self.path = path
        self.lang = lang
        try:
            with zipfile.ZipFile(path) as z:
                self.xml = z.read("word/document.xml")
                styles = z.read("word/styles.xml") if "word/styles.xml" in z.namelist() else None
        except (zipfile.BadZipFile, KeyError) as e:
            raise UnsupportedDocument(t("err.not_docx", lang, path=path)) from e
        self.root = etree.fromstring(self.xml)
        self.body = self.root.find(W + "body")
        self.style_names = {}
        if styles is not None:
            for st in etree.fromstring(styles).iter(W + "style"):
                nm = st.find(W + "name")
                self.style_names[wattr(st, "styleId")] = wattr(nm, "val") if nm is not None else ""
        self.atoms = {}          # id -> (kind, [elements], bookmark_end or None)
        self.blocks = {}         # id -> (kind, element)
        self.tables = {}         # block id -> editable table analysis
        self.classes = {}        # signature -> dict
        self.items = []          # ('p', sig, segs, element) | ('blk', id)
        self.final_sectpr = None
        self._next_atom = 1
        self._next_block = 1
        self._analyze()

    def _atom(self, kind, elems, bm_end=None):
        aid = self._next_atom
        self._next_atom += 1
        self.atoms[aid] = (kind, elems, bm_end)
        return aid

    def _block(self, kind, el):
        bid = self._next_block
        self._next_block += 1
        self.blocks[bid] = (kind, el)
        return bid

    @staticmethod
    def _run_flags(rpr):
        b = is_on(rpr.find(W + "b")) if rpr is not None else False
        i = is_on(rpr.find(W + "i")) if rpr is not None else False
        va = wattr(rpr.find(W + "vertAlign"), "val") if rpr is not None else None
        if va not in ("superscript", "subscript"):
            va = None
        return (b, i, va)

    def _para_segments(self, p):
        """Return (segments, [(rPr, nchars)] for the text runs)."""
        segs, runs = [], []
        bm_ends = {wattr(e, "id"): e for e in p.iter(W + "bookmarkEnd")}
        children = [c for c in p if ln(c) != "pPr"]
        k = 0
        while k < len(children):
            c = children[k]
            name = ln(c)
            if name == "r":
                fc = c.find(W + "fldChar")
                if fc is not None and wattr(fc, "fldCharType") == "begin":
                    depth, group = 0, []
                    while k < len(children):
                        g = children[k]
                        group.append(g)
                        for f in g.iter(W + "fldChar"):
                            ft = wattr(f, "fldCharType")
                            depth += 1 if ft == "begin" else -1 if ft == "end" else 0
                        if depth <= 0:
                            break
                        k += 1
                    segs.append(("a", self._atom("field", group), None))
                    k += 1
                    continue
                kinds = [ATOM_RUN_CHILDREN[ln(x)] for x in c if ln(x) in ATOM_RUN_CHILDREN]
                page_br = any(ln(x) == "br" and wattr(x, "type") in ("page", "column") for x in c)
                if kinds or page_br:
                    segs.append(("a", self._atom(kinds[0] if kinds else "pagebreak", [c]), None))
                else:
                    txt = []
                    for x in c:
                        n = ln(x)
                        if n == "t":
                            txt.append(x.text or "")
                        elif n == "tab":
                            txt.append("\t")
                        elif n in ("br", "cr"):
                            txt.append("\n")
                        elif n == "noBreakHyphen":
                            txt.append("‑")
                    text = "".join(txt)
                    if text:
                        rpr = c.find(W + "rPr")
                        segs.append(("t", text, self._run_flags(rpr)))
                        runs.append((rpr, len(text)))
            elif name == "bookmarkStart":
                if (wattr(c, "name") or "").startswith(("_Toc", "_Ref")):
                    segs.append(("a", self._atom("bookmark", [c], bm_ends.get(wattr(c, "id"))), None))
            elif name in ATOM_ELEMENTS:
                segs.append(("a", self._atom(ATOM_ELEMENTS[name], [c]), None))
            elif name in IGNORED or name == "bookmarkEnd":
                pass
            else:
                segs.append(("a", self._atom("object", [c]), None))
            k += 1
        return merge_segments(segs), runs

    def _signature(self, p, runs):
        ppr = p.find(W + "pPr")
        pn = copy.deepcopy(ppr) if ppr is not None else etree.Element(W + "pPr")
        for tag in ("sectPr", "rPr", "pPrChange"):
            for e in pn.findall(W + tag):
                pn.remove(e)
        strip_rsid(pn)
        if runs:
            weight = collections.Counter()
            by_ser = {}
            for rpr, n in runs:
                key = ser(strip_rsid(copy.deepcopy(rpr))) if rpr is not None else b""
                weight[key] += n
                by_ser.setdefault(key, rpr)
            base_rpr = by_ser[weight.most_common(1)[0][0]]
        else:
            base_rpr = ppr.find(W + "rPr") if ppr is not None else None
        flags = self._run_flags(base_rpr)
        rn = strip_rsid(copy.deepcopy(base_rpr)) if base_rpr is not None else None
        if rn is not None:
            for tag in MARK_TAGS + ("lang",):
                for e in rn.findall(W + tag):
                    rn.remove(e)
        sig = (ser(pn), ser(rn), flags[0], flags[1], not runs)
        return sig, ppr, base_rpr, (flags[0], flags[1], None)

    def _analyze(self):
        order = []
        for el in self.body:
            name = ln(el)
            if name == "sectPr":
                self.final_sectpr = el
                continue
            if name == "p":
                ppr = el.find(W + "pPr")
                sect = ppr.find(W + "sectPr") if ppr is not None else None
                segs, runs = self._para_segments(el)
                if sect is not None and not segs:
                    self.items.append(("blk", self._block("section", el)))
                    continue
                sig, proto_ppr, base_rpr, base = self._signature(el, runs)
                if sig not in self.classes:
                    self.classes[sig] = dict(ppr=proto_ppr, rpr=base_rpr, base=base,
                                             chars=0, count=0, example="")
                    order.append(sig)
                cl = self.classes[sig]
                cl["count"] += 1
                cl["chars"] += sum(n for _, n in runs)
                if not cl["example"]:
                    cl["example"] = "".join(s[1] for s in segs if s[0] == "t").strip()[:35]
                self.items.append(("p", sig, segs, el))
                if sect is not None:
                    self.items.append(("blk", self._block("section", sect)))
            elif name == "tbl":
                bid = self._block("table", el)
                if self._table_editable(el):
                    self.tables[bid] = self._analyze_table(el)
                self.items.append(("blk", bid))
            elif name == "sdt":
                self.items.append(("blk", self._block("block", el)))
            else:
                self.items.append(("blk", self._block("block", el)))
        self._name_classes(order)

    def _name_classes(self, order):
        text_classes = [s for s in order if not s[4]]
        default = max(text_classes or order, key=lambda s: self.classes[s]["chars"]) if order else None
        used, n = set(), 1
        for sig in order:
            cl = self.classes[sig]
            if sig == default:
                name = "corpo" if self.lang == "pt" else "body"
            else:
                sid = wattr(cl["ppr"].find(W + "pStyle"), "val") if cl["ppr"] is not None else None
                if sid:
                    base = re.sub(r"[^\w]", "", sid)
                    name, j = base, 2
                    while name in used:
                        name, j = f"{base}.{j}", j + 1
                else:
                    while f"p{n}" in used:
                        n += 1
                    name = f"p{n}"
            used.add(name)
            cl["name"] = name
        self.default = default
        self.by_name = {self.classes[s]["name"]: s for s in order}
        # the body class answers to its name in either language
        if default is not None:
            self.by_name.setdefault("corpo", default)
            self.by_name.setdefault("body", default)
        self.order = order

    # -- tables
    @staticmethod
    def _table_editable(tbl):
        rows = tbl.findall(W + "tr")
        for tr in rows:
            for c in tr:
                if ln(c) not in ("tc", "trPr", "tblPrEx"):
                    return False
            for tc in tr.findall(W + "tc"):
                if any(ln(c) not in ("tcPr", "p") for c in tc):
                    return False
                pr = tc.find(W + "tcPr")
                if pr is not None and (pr.find(W + "vMerge") is not None or pr.find(W + "hMerge") is not None):
                    return False
        return bool(rows)

    def _analyze_table(self, tbl):
        shade = SHADE_BY_LANG.get(self.lang, "{shade}")
        rows, marked_count, shd_el = [], collections.Counter(), {}
        for tr in tbl.findall(W + "tr"):
            cells = []
            for tc in tr.findall(W + "tc"):
                paras = []
                for p in tc.findall(W + "p"):
                    segs, runs = self._para_segments(p)
                    _, ppr, rpr, base = self._signature(p, runs)
                    paras.append(dict(el=p, segs=segs, ppr=ppr, rpr=rpr, base=base,
                                      text=render_segments(segs, base)))
                fill, shd = cell_fill(tc)
                cells.append(dict(el=tc, paras=paras, fill=fill, shd=shd))
            major = collections.Counter(c["fill"] for c in cells).most_common(1)[0][0]
            major_shd = next((c["shd"] for c in cells if c["fill"] == major), None)
            for c in cells:
                c["marked"] = c["fill"] != major
                if c["marked"] and c["fill"]:
                    marked_count[c["fill"]] += 1
                    shd_el.setdefault(c["fill"], c["shd"])
                body = "\\p".join(p["text"] for p in c["paras"])
                c["text"] = (shade + (" " + body if body else "")) if c["marked"] else body
            rows.append(dict(el=tr, cells=cells, major=major, major_shd=major_shd))
        if marked_count:
            accent = shd_el[marked_count.most_common(1)[0][0]]
        else:
            accent = etree.Element(W + "shd")
            accent.set(W + "val", "clear")
            accent.set(W + "color", "auto")
            accent.set(W + "fill", "D9D9D9")
        return dict(el=tbl, rows=rows, accent=accent)

    def table_lines(self, bid):
        return [row_line([c["text"] for c in r["cells"]]) for r in self.tables[bid]["rows"]]

    # -- descriptions
    def describe_class(self, sig):
        lang = self.lang
        cl = self.classes[sig]
        ppr, rpr = cl["ppr"], cl["rpr"]
        d = []

        def cm(v):
            return f"{int(v) / 567:.2f}".replace(".", ",") if lang == "pt" else f"{int(v) / 567:.2f}"

        if ppr is not None:
            st = ppr.find(W + "pStyle")
            if st is not None:
                d.append(t("desc.style", lang, self.style_names.get(wattr(st, "val")) or wattr(st, "val")))
            jc = wattr(ppr.find(W + "jc"), "val")
            if jc:
                d.append(t(JC_KEYS[jc], lang) if jc in JC_KEYS else jc)
            ind = ppr.find(W + "ind")
            if ind is not None:
                for a, key in (("firstLine", "desc.firstLine"), ("left", "desc.leftIndent"),
                               ("start", "desc.leftIndent"), ("hanging", "desc.hanging")):
                    v = wattr(ind, a)
                    if v and v.lstrip("-").isdigit() and v != "0":
                        d.append(t(key, lang, cm(v)))
            sp = ppr.find(W + "spacing")
            if sp is not None and (wattr(sp, "line") or "").isdigit():
                v = f"{int(wattr(sp, 'line')) / 240:g}"
                d.append(t("desc.line", lang, v.replace(".", ",") if lang == "pt" else v))
            if ppr.find(W + "numPr") is not None:
                d.append(t("desc.list", lang))
        if rpr is not None:
            f = rpr.find(W + "rFonts")
            if f is not None and wattr(f, "ascii"):
                d.append(wattr(f, "ascii"))
            sz = rpr.find(W + "sz")
            if sz is not None and (wattr(sz, "val") or "").isdigit():
                d.append(f"{int(wattr(sz, 'val')) / 2:g} pt")
        if cl["base"][0]:
            d.append(t("desc.bold", lang))
        if cl["base"][1]:
            d.append(t("desc.italic", lang))
        if rpr is not None and is_on(rpr.find(W + "caps")):
            d.append(t("desc.caps", lang))
        if not d:
            d.append(t("desc.default", lang))
        ex = f' — {t("desc.example", lang)} "{cl["example"]}"' if cl["example"] else f" — {t('desc.empty', lang)}"
        return ", ".join(d) + ex

    def describe_block(self, bid):
        lang = self.lang
        kind, el = self.blocks[bid]
        if kind == "table":
            if bid in self.tables:
                return t("kind.table", lang)
            rows = el.findall(W + "tr")
            cols = len(rows[0].findall(W + "tc")) if rows else 0
            first = "".join(el.itertext()).strip()[:30]
            return f'{t("kind.table", lang)} {len(rows)}x{cols}: "{first}…"'
        if kind == "block":
            instr = "".join(x.text or "" for x in el.iter(W + "instrText"))
            if "TOC" in instr or el.find(f".//{W}docPartGallery[@{W}val='Table of Contents']") is not None:
                return t("kind.toc", lang)
            return f'{t("kind.block", lang)}: "' + "".join(el.itertext()).strip()[:30] + '…"'
        return t("kind." + kind, lang)

    def atom_label(self, aid):
        kind, elems, _ = self.atoms[aid]
        name = t("kind." + kind, self.lang)
        if kind in LABELLED_KINDS:
            text = "".join("".join(e.itertext()) for e in elems).strip()[:25].replace("}", ")")
            return f'{{#{aid} {name}:"{text}"}}'
        return f"{{#{aid} {name}}}"

    def label_atoms(self, line):
        return re.sub(r"(?<!\\)\{#(\d+)\}", lambda m: self.atom_label(int(m.group(1))), line)

    def line_for(self, sig, segs):
        cl = self.classes[sig]
        txt = render_segments(segs, cl["base"])
        if sig == self.default and txt:
            return "\\[" + txt[1:] if txt.startswith("[") else txt
        return f"[{cl['name']}]" + (" " + txt if txt else "")


# ---------------------------------------------------------------- extraction

def extract_text(doc):
    lang = doc.lang
    legend = ["legend.header", "legend.marks", "legend.atoms", "legend.blocks", "legend.empty"]
    if doc.tables:
        legend += ["legend.table1", "legend.table2", "legend.table3", "legend.table4"]
    lines = ["% " + t(k, lang) for k in legend] + ["% " + t("legend.classes", lang)]
    for sig in doc.order:
        lines.append(f"%   {doc.classes[sig]['name']}: {doc.describe_class(sig)}")
    body = []
    for it in doc.items:
        if it[0] == "blk":
            body.append(f"[#{it[1]} {doc.describe_block(it[1])}]")
            if it[1] in doc.tables:
                body.extend(doc.label_atoms(row) for row in doc.table_lines(it[1]))
        else:
            body.append(doc.label_atoms(doc.line_for(it[1], it[2])))
    out, k = [], 0
    while k < len(body):          # [tag xN] for repeated empty paragraphs
        j = k
        while j < len(body) and body[j] == body[k]:
            j += 1
        n = j - k
        if n > 1 and re.fullmatch(r"\[[^\]#\s]+\]", body[k]):
            out.append(body[k][:-1] + f" x{n}]")
        else:
            out.extend(body[k:j])
        k = j
    return "\n".join(lines + ["%", ""] + out) + "\n"


# ---------------------------------------------------------------- parsing

def parse_text(text, doc):
    """Edited text -> [('p', sig, segs) | ('blk', id) | ('tbl', id, [(lineno, cells)])]."""
    lang = doc.lang
    out = []
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip("\r")
        if line.startswith("%") or not line.strip():
            continue
        if line.lstrip().startswith("|"):
            last = out[-1] if out else None
            if last is None or last[0] not in ("blk", "tbl") or last[1] not in doc.tables:
                raise TextError(t("err.row_outside", lang), lineno)
            if last[0] == "blk":
                out[-1] = last = ("tbl", last[1], [])
            last[2].append((lineno, split_cells(line)))
            continue
        m = re.match(r"^\[#(\d+)[^\]]*\]\s*$", line)
        if m:
            bid = int(m.group(1))
            if bid not in doc.blocks:
                raise TextError(t("err.block", lang, bid=bid), lineno)
            out.append(("blk", bid))
            continue
        m = re.match(r"^\[([^\]\s#]+)(?:\s+x(\d+))?\](?: (.*)|)$", line)
        if m:
            name, rep, rest = m.group(1), int(m.group(2) or 1), m.group(3) or ""
            if name not in doc.by_name:
                valid = ", ".join(doc.classes[s]["name"] for s in doc.order)
                raise TextError(t("err.class", lang, name=name, valid=valid), lineno)
            sig = doc.by_name[name]
        else:
            rep, rest, sig = 1, line, doc.default
        segs = absolute_marks(parse_inline(rest), doc.classes[sig]["base"])
        for s in segs:
            if s[0] == "a" and s[1] not in doc.atoms:
                raise TextError(t("err.atom", lang, aid=s[1]), lineno)
        out.extend(("p", sig, segs) for _ in range(rep))
    return out


# ---------------------------------------------------------------- building

def set_marks(rpr, flags):
    """Apply bold/italic/vertAlign. Keeps an explicit "off" (w:val=0) when the
    original had one, so the run does not inherit bold from a style."""
    had = {tag: rpr.find(W + tag) is not None for tag in MARK_TAGS}
    for tag in MARK_TAGS:
        for e in rpr.findall(W + tag):
            rpr.remove(e)
    for on, tags in ((flags[0], ("b", "bCs")), (flags[1], ("i", "iCs"))):
        for k, tag in enumerate(tags):
            if (on and (k == 0 or had[tag])) or (not on and had[tag]):
                e = etree.Element(W + tag)
                if not on:
                    e.set(W + "val", "0")
                insert_ordered(rpr, e, RPR_ORDER)
    if flags[2]:
        va = etree.Element(W + "vertAlign")
        va.set(W + "val", flags[2])
        insert_ordered(rpr, va, RPR_ORDER)


def build_para(doc, proto_ppr, proto_rpr, segs):
    p = etree.Element(W + "p")
    if proto_ppr is not None:
        ppr = copy.deepcopy(proto_ppr)
        for tag in ("sectPr", "pPrChange"):
            for e in ppr.findall(W + tag):
                ppr.remove(e)
        strip_rsid(ppr)
        p.append(ppr)
    ends = []
    for s in segs:
        if s[0] == "a":
            if s[1] not in doc.atoms:
                raise TextError(t("err.atom", doc.lang, aid=s[1]))
            _, elems, bm_end = doc.atoms[s[1]]
            for e in elems:
                p.append(copy.deepcopy(e))
            if bm_end is not None:
                ends.append(copy.deepcopy(bm_end))
            continue
        r = etree.SubElement(p, W + "r")
        rpr = strip_rsid(copy.deepcopy(proto_rpr)) if proto_rpr is not None else etree.Element(W + "rPr")
        rpr.tag = W + "rPr"
        set_marks(rpr, s[2])
        if len(rpr):
            r.append(rpr)
        for part in re.split(r"(\n|\t)", s[1]):
            if part == "\n":
                etree.SubElement(r, W + "br")
            elif part == "\t":
                etree.SubElement(r, W + "tab")
            elif part:
                te = etree.SubElement(r, W + "t")
                te.text = part
                te.set(XML_SPACE, "preserve")
    for e in ends:
        p.append(e)
    return p


def build_paragraph(doc, sig, segs):
    cl = doc.classes[sig]
    return build_para(doc, cl["ppr"], cl["rpr"], segs)


def set_shd(tc, shd):
    pr = tc.find(W + "tcPr")
    if pr is None:
        if shd is None:
            return
        pr = etree.Element(W + "tcPr")
        tc.insert(0, pr)
    for e in pr.findall(W + "shd"):
        pr.remove(e)
    if shd is not None:
        insert_ordered(pr, copy.deepcopy(shd), TCPR_ORDER)


def build_cell(doc, tinfo, row, tcell, text, record=None):
    marked, text = take_shade(text)
    tc = copy.deepcopy(tcell["el"])
    for p in tc.findall(W + "p"):
        tc.remove(p)
    if marked != tcell["marked"]:
        if marked:
            set_shd(tc, tinfo["accent"] if row["major"] is None else None)
        else:
            set_shd(tc, row["major_shd"])
    protos = tcell["paras"]
    wrote = []
    for k, ptxt in enumerate(split_paras(text)):
        proto = protos[min(k, len(protos) - 1)]
        if k < len(protos) and canon_cell(ptxt) == canon_cell(protos[k]["text"]):
            tc.append(copy.deepcopy(protos[k]["el"]))
            wrote.append(protos[k]["segs"])
            continue
        segs = absolute_marks(parse_inline(ptxt), proto["base"])
        tc.append(build_para(doc, proto["ppr"], proto["rpr"], segs))
        wrote.append(segs)
    if record is not None:
        record.append((cell_fill(tc)[0], wrote))
    return tc


def build_table(doc, bid, new_rows, stats, trace=None):
    tinfo = doc.tables[bid]
    rows = tinfo["rows"]
    orig_keys = [tuple(canon_cell(c["text"]) for c in r["cells"]) for r in rows]
    new_keys = [tuple(canon_cell(c) for c in cells) for _, cells in new_rows]
    tbl = copy.deepcopy(tinfo["el"])
    for tr in tbl.findall(W + "tr"):
        tbl.remove(tr)
    used = 0
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=orig_keys, b=new_keys, autojunk=False).get_opcodes():
        if op in ("equal", "replace"):
            used += min(i2 - i1, j2 - j1)
        for j in range(j1, j2):
            lineno, cells = new_rows[j]
            if op == "equal":
                kept = rows[i1 + j - j1]
                tbl.append(copy.deepcopy(kept["el"]))
                stats["table_rows_kept"] += 1
                if trace is not None:
                    trace.append([(c["fill"], [p["segs"] for p in c["paras"]]) for c in kept["cells"]])
                continue
            if op == "replace" and i1 + j - j1 < i2:
                ti = i1 + j - j1
            else:
                ti = i1 - 1 if i1 > 0 else min(i1, len(rows) - 1)
            row = rows[ti]
            if len(row["cells"]) != len(cells):
                alt = [r for r in rows if len(r["cells"]) == len(cells)]
                if not alt:
                    raise TextError(t("err.columns", doc.lang, bid=bid, cols=len(row["cells"]),
                                      cells=len(cells)), lineno)
                row = min(alt, key=lambda r: abs(rows.index(r) - ti))
            tr = copy.deepcopy(row["el"])
            for tc in tr.findall(W + "tc"):
                tr.remove(tc)
            record = []
            for tcell, text in zip(row["cells"], cells):
                if canon_cell(text) == canon_cell(tcell["text"]):
                    tr.append(copy.deepcopy(tcell["el"]))
                    record.append((tcell["fill"], [p["segs"] for p in tcell["paras"]]))
                else:
                    tr.append(build_cell(doc, tinfo, row, tcell, text, record))
            if trace is not None:
                trace.append(record)
            tbl.append(tr)
            stats["table_rows_rebuilt"] += 1
    stats["table_rows_removed"] += len(rows) - used
    return tbl


def apply_text(original, text, output, lang="en", trace=None):
    """Apply edited text to the original .docx and write the result to output.

    When ``trace`` is a list, one entry per body item is appended describing
    what was written (used by verify)."""
    doc = Doc(original, lang)
    items = parse_text(text, doc)

    pool = collections.defaultdict(collections.deque)
    for it in doc.items:
        if it[0] == "p":
            pool[(it[1], doc.line_for(it[1], it[2]))].append(it[3])

    stats = collections.Counter()
    new_children = []
    for it in items:
        if it[0] == "blk":
            kind, el = doc.blocks[it[1]]
            if kind == "section" and ln(el) == "sectPr":
                prev = new_children[-1] if new_children and ln(new_children[-1]) == "p" else None
                if prev is None:
                    prev = etree.Element(W + "p")
                    new_children.append(prev)
                ppr = prev.find(W + "pPr")
                if ppr is None:
                    ppr = etree.Element(W + "pPr")
                    prev.insert(0, ppr)
                chg = ppr.find(W + "pPrChange")
                if chg is not None:
                    chg.addprevious(copy.deepcopy(el))
                else:
                    ppr.append(copy.deepcopy(el))
            else:
                new_children.append(copy.deepcopy(el))
            if trace is not None:
                if it[1] in doc.tables:
                    trace.append(("tbl", [[(c["fill"], [p["segs"] for p in c["paras"]]) for c in r["cells"]]
                                          for r in doc.tables[it[1]]["rows"]]))
                else:
                    trace.append(("blk", kind))
            stats["blocks"] += 1
            continue
        if it[0] == "tbl":
            rows_trace = [] if trace is not None else None
            new_children.append(build_table(doc, it[1], it[2], stats, rows_trace))
            if trace is not None:
                trace.append(("tbl", rows_trace))
            stats["blocks"] += 1
            continue
        _, sig, segs = it
        key = (sig, doc.line_for(sig, segs))
        if pool[key]:
            p = copy.deepcopy(pool[key].popleft())
            ppr = p.find(W + "pPr")
            if ppr is not None:
                for e in ppr.findall(W + "sectPr"):
                    ppr.remove(e)
            stats["paragraphs_kept"] += 1
        else:
            p = build_paragraph(doc, sig, segs)
            stats["paragraphs_rebuilt"] += 1
        if trace is not None:
            trace.append(("p", sig[0], sig[1], segs))
        new_children.append(p)

    stats["paragraphs_removed"] = sum(len(q) for q in pool.values())
    body = doc.body
    for c in list(body):
        body.remove(c)
    for c in new_children:
        body.append(c)
    if doc.final_sectpr is not None:
        body.append(doc.final_sectpr)

    xml = etree.tostring(doc.root, xml_declaration=True, encoding="UTF-8", standalone=True)
    with zipfile.ZipFile(original) as zin, zipfile.ZipFile(output, "w") as zout:
        for info in zin.infolist():
            data = xml if info.filename == "word/document.xml" else zin.read(info.filename)
            zout.writestr(info, data)
    return dict(stats)
