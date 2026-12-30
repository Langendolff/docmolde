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
    "footnoteRef": "notemark", "endnoteRef": "notemark", "ptab": "tab",
    "pgNum": "field", "separator": "object", "continuationSeparator": "object",
}
# run children that are text, or that docmolde may drop when it rebuilds a run;
# a run with any other child is kept whole, as an object
TEXT_RUN_CHILDREN = {"rPr", "t", "tab", "br", "cr", "noBreakHyphen", "softHyphen",
                     "lastRenderedPageBreak"}
RELS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
R_ID = "{%s}id" % RELS
PART_KINDS = ("header", "footer", "note", "endnote")
PART_NAMES = {"header": ("cabecalho", "header"), "footer": ("rodape", "footer"),
              "note": ("nota", "note"), "endnote": ("notafim", "endnote")}
ATOM_ELEMENTS = {
    "hyperlink": "link", "fldSimple": "field", "oMath": "formula",
    "oMathPara": "formula", "sdt": "block", "ins": "change",
    "del": "change", "smartTag": "text", "customXml": "text",
}
LABELLED_KINDS = ("link", "text", "change")
# The syntax of the text (class and part names, {shade}, object and block
# labels) is in English whatever the language; the legend, the class
# descriptions and the messages follow the language. Portuguese names are
# still accepted when text is applied.
SYNTAX = "en"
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
                names = set(z.namelist())
                self.xml = z.read("word/document.xml")
                styles = z.read("word/styles.xml") if "word/styles.xml" in names else None
                rels = z.read("word/_rels/document.xml.rels") if "word/_rels/document.xml.rels" in names else None
                self.root = etree.fromstring(self.xml)
                self.files = {}          # package name -> (original bytes, parsed root)
                self.parts = self._find_parts(z, names, rels)
        except (zipfile.BadZipFile, KeyError) as e:
            raise UnsupportedDocument(t("err.not_docx", lang, path=path)) from e
        self.body = self.root.find(W + "body")
        self.style_names = {}
        if styles is not None:
            for st in etree.fromstring(styles).iter(W + "style"):
                nm = st.find(W + "name")
                self.style_names[wattr(st, "styleId")] = wattr(nm, "val") if nm is not None else ""
        self.atoms = {}          # id -> (kind, [elements], bookmark_end or None)
        self.blocks = {}         # id -> (kind, element)
        self.owner = {}          # ("a" | "b", id) -> part key, or None for the body
        self.tables = {}         # block id -> editable table analysis
        self.classes = {}        # signature -> dict
        self.items = []          # ('p', sig, segs, element, runs) | ('blk', id)
        self.final_sectpr = None
        self._next_atom = 1
        self._next_block = 1
        self._part = None
        self._analyze()

    # -- other parts: headers, footers, footnotes and endnotes
    def _find_parts(self, z, names, rels):
        """The parts with editable text besides the body, in reading order."""
        if rels is None:
            return []
        targets = {}                   # relationship id -> (type, package name)
        for rel in etree.fromstring(rels):
            if rel.get("TargetMode") == "External":
                continue
            target = rel.get("Target") or ""
            name = target.lstrip("/") if target.startswith("/") else "word/" + target
            targets[rel.get("Id")] = (rel.get("Type", "").rsplit("/", 1)[-1], name)

        def load(name):
            if name not in self.files and name in names:
                data = z.read(name)
                self.files[name] = (data, etree.fromstring(data))
            return self.files.get(name, (None, None))[1]

        k = 1                          # names in English (SYNTAX)
        parts, seen, count = [], {}, collections.Counter()
        sects = [e for e in self.root.iter(W + "sectPr")]
        for si, sect in enumerate(sects, 1):
            for ref in sect:
                kind = ln(ref)[:-len("Reference")] if ln(ref) in ("headerReference", "footerReference") else None
                if kind is None or ref.get(R_ID) not in targets:
                    continue
                name = targets[ref.get(R_ID)][1]
                where = (si, wattr(ref, "type") or "default")
                if name in seen:
                    seen[name]["where"].append(where)
                    continue
                root = load(name)
                if root is None:
                    continue
                count[kind] += 1
                key = f"{PART_NAMES[kind][k]}{count[kind]}"
                part = dict(key=key, kind=kind, n=count[kind], file=name, root=root,
                            container=root, where=[where], items=[])
                seen[name] = part
                parts.append(part)
        for rtype, tag, kind in (("footnotes", "footnote", "note"), ("endnotes", "endnote", "endnote")):
            name = next((n for ty, n in targets.values() if ty == rtype), None)
            root = load(name) if name else None
            if root is None:
                continue
            for el in root.findall(W + tag):
                if wattr(el, "type") not in (None, "normal") or not (wattr(el, "id") or "").lstrip("-").isdigit():
                    continue
                parts.append(dict(key=f"{PART_NAMES[kind][k]}{wattr(el, 'id')}", kind=kind,
                                  n=int(wattr(el, "id")), file=name, root=root, container=el,
                                  where=[], items=[]))
        self.part_by_key = {}
        for part in parts:             # Portuguese names also work
            self.part_by_key[part["key"]] = part
            self.part_by_key[PART_NAMES[part["kind"]][1 - k] + str(part["n"])] = part
        return parts

    def part_label(self, part):
        """'[@note1]' or '[@header1 section 1, first page]'."""
        groups = {}
        for si, page in part["where"]:
            groups.setdefault(page, []).append(str(si))
        where = "; ".join(t("part.sections" if len(ns) > 1 else "part.section", SYNTAX,
                            n=", ".join(ns), page=t("part." + page, SYNTAX))
                          for page, ns in groups.items())
        return f"[@{part['key']}" + (f" {where}" if where else "") + "]"

    def where_name(self, key):
        return t("part.body", self.lang) if key is None else f"[@{key}]"

    def _atom(self, kind, elems, bm_end=None):
        aid = self._next_atom
        self._next_atom += 1
        self.atoms[aid] = (kind, elems, bm_end)
        self.owner[("a", aid)] = self._part
        return aid

    def _block(self, kind, el):
        bid = self._next_block
        self._next_block += 1
        self.blocks[bid] = (kind, el)
        self.owner[("b", bid)] = self._part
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
                kinds = [ATOM_RUN_CHILDREN.get(ln(x), "object") for x in c
                         if isinstance(x.tag, str) and ln(x) not in TEXT_RUN_CHILDREN]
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
                        runs.append((rpr, len(text), text))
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
            for rpr, n, _ in runs:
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
            if not len(rn) and not rn.attrib:
                rn = None              # only marks: the same as no run properties
        sig = (ser(pn), ser(rn), flags[0], flags[1], not runs)
        return sig, ppr, base_rpr, (flags[0], flags[1], None)

    def _analyze(self):
        order = []
        self._analyze_container(self.body, self.items, order, body=True)
        for part in self.parts:
            self._part = part["key"]
            self._analyze_container(part["container"], part["items"], order)
        self._part = None
        self._name_classes(order)

    def _analyze_container(self, container, items, order, body=False):
        for el in container:
            name = ln(el)
            if not name:
                continue
            if name == "sectPr" and body:
                self.final_sectpr = el
                continue
            if name == "p":
                ppr = el.find(W + "pPr")
                sect = ppr.find(W + "sectPr") if ppr is not None else None
                segs, runs = self._para_segments(el)
                if sect is not None and not segs:
                    items.append(("blk", self._block("section", el)))
                    continue
                sig, proto_ppr, base_rpr, base = self._signature(el, runs)
                if sig not in self.classes:
                    self.classes[sig] = dict(ppr=proto_ppr, rpr=base_rpr, base=base,
                                             chars=0, body_chars=0, count=0, example="")
                    order.append(sig)
                cl = self.classes[sig]
                cl["count"] += 1
                n = sum(n for _, n, _ in runs)
                cl["chars"] += n
                if body:
                    cl["body_chars"] += n
                if not cl["example"]:
                    cl["example"] = "".join(s[1] for s in segs if s[0] == "t").strip()[:35]
                items.append(("p", sig, segs, el, runs))
                if sect is not None:
                    items.append(("blk", self._block("section", sect)))
            elif name == "tbl":
                bid = self._block("table", el)
                if self._table_editable(el):
                    self.tables[bid] = self._analyze_table(el)
                items.append(("blk", bid))
            else:
                items.append(("blk", self._block("block", el)))

    # -- class names
    # Names come from the formatting, so they stay the same between extractions
    # as long as the formatting does: "centro-negrito", "justif-recuo", "10pt".
    NAME_TOKENS = {
        "center": ("centro", "center"), "both": ("justif", "just"), "right": ("direita", "right"),
        "end": ("direita", "right"), "left": ("esq", "left"), "start": ("esq", "left"),
        "indent": ("recuo", "indent"), "hanging": ("pendente", "hanging"), "margin": ("margem", "margin"),
        "list": ("lista", "list"), "bold": ("negrito", "bold"), "italic": ("italico", "italic"),
        "caps": ("maiusc", "caps"), "empty": ("vazio", "empty"), "normal": ("normal", "normal"),
        "body": ("corpo", "body"),
    }

    def _name_features(self, sig, lang):
        """(style id or None, primary tokens, secondary tokens) of a class, in lang."""
        k = 0 if lang == "pt" else 1
        tok = self.NAME_TOKENS
        cl = self.classes[sig]
        ppr, rpr = cl["ppr"], cl["rpr"]
        style = wattr(ppr.find(W + "pStyle"), "val") if ppr is not None else None
        prim, sec = [], []
        if ppr is not None:
            jc = wattr(ppr.find(W + "jc"), "val")
            if jc in tok:
                prim.append(tok[jc][k])
            ind = ppr.find(W + "ind")
            if ind is not None:
                for attr, key in (("firstLine", "indent"), ("hanging", "hanging"),
                                  ("left", "margin"), ("start", "margin")):
                    v = wattr(ind, attr) or ""
                    if v.isdigit() and int(v) > 0 and tok[key][k] not in prim:
                        prim.append(tok[key][k])
            if ppr.find(W + "numPr") is not None:
                prim.append(tok["list"][k])
            sp = ppr.find(W + "spacing")
            if sp is not None:
                line = wattr(sp, "line") or ""
                if line.isdigit():
                    v = f"{int(line) / 240:g}"
                    sec.append(("ent" + v.replace(".", ",")) if lang == "pt" else ("ls" + v))
                for attr, names in (("before", ("antes", "before")), ("after", ("depois", "after"))):
                    v = wattr(sp, attr) or ""
                    if v.isdigit() and int(v) > 0:
                        sec.append(f"{names[k]}{int(v) / 20:g}")
        if rpr is not None:
            sz = wattr(rpr.find(W + "sz"), "val") or ""
            if sz.isdigit():
                prim.append(f"{int(sz) / 2:g}pt")
        if cl["base"][0]:
            prim.append(tok["bold"][k])
        if cl["base"][1]:
            prim.append(tok["italic"][k])
        if rpr is not None and is_on(rpr.find(W + "caps")):
            prim.append(tok["caps"][k])
        if sig[4]:
            prim.append(tok["empty"][k])
        if rpr is not None:
            f = wattr(rpr.find(W + "rFonts"), "ascii")
            if f:
                sec.append(re.sub(r"\W", "", f))
        return (re.sub(r"[^\w]", "", style) if style else None), prim, sec

    def _names_in(self, order, default, lang):
        body = self.NAME_TOKENS["body"][0 if lang == "pt" else 1]
        normal = self.NAME_TOKENS["normal"][0 if lang == "pt" else 1]
        feats = {sig: self._name_features(sig, lang) for sig in order if sig != default}
        names = {sig: (st or "-".join(pr) or normal) for sig, (st, pr, _) in feats.items()}

        def clashes():
            count = collections.Counter(names.values())
            groups = collections.defaultdict(list)
            for sig, n in names.items():
                if count[n] > 1 or n == body:
                    groups[n].append(sig)
            return groups.values()

        for group in clashes():        # 1) styled classes: add their direct formatting
            for sig in group:
                st, pr, _ = feats[sig]
                if st and pr:
                    names[sig] = "-".join([st] + pr)
        for group in clashes():        # 2) add only the details that tell them apart
            common = set.intersection(*(set(feats[sig][2]) for sig in group))
            for sig in group:
                extra = [x for x in feats[sig][2] if x not in common]
                if extra:
                    names[sig] = "-".join([names[sig]] + extra)
        final, seen = {}, collections.Counter()
        if default is not None:
            final[default] = body
        count = collections.Counter(names.values())
        for sig in order:              # 3) last resort: number them in order
            if sig == default:
                continue
            n = names[sig]
            if count[n] > 1 or n == body:
                seen[n] += 1
                n = f"{n}-{seen[n]}"
            final[sig] = n
        return final

    def _name_classes(self, order):
        text_classes = [s for s in order if not s[4]]
        default = max(text_classes or order,
                      key=lambda s: (self.classes[s]["body_chars"], self.classes[s]["chars"])) if order else None
        names = {lang: self._names_in(order, default, lang) for lang in ("pt", "en")}
        cur, other = SYNTAX, "pt"
        for sig in order:
            self.classes[sig]["name"] = names[cur][sig]
        self.by_name = {names[cur][s]: s for s in order}
        for s in order:                # Portuguese names also work
            self.by_name.setdefault(names[other][s], s)
        legacy, n = set(), 1           # names used by docmolde 0.1 (order of appearance)
        for sig in order:
            if sig == default:
                continue
            sid = wattr(self.classes[sig]["ppr"].find(W + "pStyle"), "val") if self.classes[sig]["ppr"] is not None else None
            if sid:
                base = re.sub(r"[^\w]", "", sid)
                name, j = base, 2
                while name in legacy:
                    name, j = f"{base}.{j}", j + 1
            else:
                while f"p{n}" in legacy:
                    n += 1
                name = f"p{n}"
            legacy.add(name)
            self.by_name.setdefault(name, sig)
        if default is not None:
            self.by_name.setdefault("corpo", default)
            self.by_name.setdefault("body", default)
        self.default = default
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
        shade = SHADE_BY_LANG[SYNTAX]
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
            if sp is not None:
                for attr in ("before", "after"):
                    v = wattr(sp, attr) or ""
                    if v.isdigit() and int(v) > 0:
                        d.append(t("desc." + attr, lang, f"{int(v) / 20:g}"))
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
        lang = SYNTAX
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
        name = t("kind." + kind, SYNTAX)
        if kind == "note":
            ref = next((e for x in elems for e in x.iter(W + "footnoteReference", W + "endnoteReference")), None)
            if ref is not None:
                k = 1
                pk = "note" if ln(ref) == "footnoteReference" else "endnote"
                return f"{{#{aid} {name} @{PART_NAMES[pk][k]}{wattr(ref, 'id')}}}"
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
    if doc.parts:
        legend += ["legend.parts1", "legend.parts2"]
    lines = ["% " + t(k, lang) for k in legend] + ["% " + t("legend.classes", lang)]
    for sig in doc.order:
        lines.append(f"%   {doc.classes[sig]['name']}: {doc.describe_class(sig)}")
    out = render_items(doc, doc.items)
    for part in doc.parts:
        out += ["", doc.part_label(part)] + render_items(doc, part["items"])
    return "\n".join(lines + ["%", ""] + out) + "\n"


def render_items(doc, items):
    body = []
    for it in items:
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
    return out


# ---------------------------------------------------------------- parsing

PART_RE = re.compile(r"^\[@([^\]\s]+)(?:\s[^\]]*)?\]\s*$")


def parse_text(text, doc):
    """Edited text -> (body items, {part key: items}). Items are
    ('p', sig, segs) | ('blk', id) | ('tbl', id, [(lineno, cells)]).
    A part whose [@name] line is missing is left out: it stays as it was."""
    lang = doc.lang
    body, parts = [], {}
    out, cur = body, None
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip("\r")
        if line.startswith("%") or not line.strip():
            continue
        m = PART_RE.match(line)
        if m:
            part = doc.part_by_key.get(m.group(1))
            if part is None:
                valid = ", ".join(f"[@{p['key']}]" for p in doc.parts) or "-"
                raise TextError(t("err.part", lang, name=m.group(1), valid=valid), lineno)
            if part["key"] in parts:
                raise TextError(t("err.part_twice", lang, name=part["key"]), lineno)
            cur = part["key"]
            out = parts[cur] = []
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
            if doc.owner[("b", bid)] != cur:
                raise TextError(t("err.block_part", lang, bid=bid, home=doc.where_name(doc.owner[("b", bid)]),
                                  here=doc.where_name(cur)), lineno)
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
            if s[0] == "a":
                _check_atom(doc, s[1], cur, lineno)
        out.extend(("p", sig, segs) for _ in range(rep))
    for items, key in [(body, None)] + [(v, k) for k, v in parts.items()]:
        for it in items:               # objects inside edited table cells
            if it[0] == "tbl":
                for lineno, cells in it[2]:
                    for c in cells:
                        for m in re.finditer(r"(?<!\\)\{#(\d+)", c):
                            _check_atom(doc, int(m.group(1)), key, lineno)
    return body, parts


def _check_atom(doc, aid, part, lineno):
    if aid not in doc.atoms:
        raise TextError(t("err.atom", doc.lang, aid=aid), lineno)
    home = doc.owner[("a", aid)]
    if home != part:
        raise TextError(t("err.atom_part", doc.lang, aid=aid, home=doc.where_name(home),
                          here=doc.where_name(part)), lineno)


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


def build_para(doc, proto_ppr, proto_rpr, segs, char_rprs=None, log=None):
    """A new paragraph. With log (a list), appends what it holds, in order:
    ("c", char, rPr or None) for each character and ("a", atom id, [elements])
    for each object (used by tracked changes)."""
    p = etree.Element(W + "p")
    pos = 0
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
            copies = [copy.deepcopy(e) for e in elems]
            for e in copies:
                p.append(e)
            if bm_end is not None:
                ends.append(copy.deepcopy(bm_end))
            if log is not None:
                log.append(("a", s[1], copies))
            continue
        if char_rprs is None:
            r = _add_run(p, proto_rpr, s[1], s[2])
            if log is not None:
                log.extend(("c", ch, r.find(W + "rPr")) for ch in s[1])
        else:                          # formatting per character, from the original
            start = pos
            while pos < start + len(s[1]):
                end = pos + 1
                while end < start + len(s[1]) and char_rprs[end] is char_rprs[pos]:
                    end += 1
                r = _add_run(p, char_rprs[pos], s[1][pos - start:end - start], s[2])
                if log is not None:
                    log.extend(("c", ch, r.find(W + "rPr")) for ch in s[1][pos - start:end - start])
                pos = end
    for e in ends:
        p.append(e)
    return p


def _add_run(p, proto_rpr, text, flags):
    r = etree.SubElement(p, W + "r")
    rpr = strip_rsid(copy.deepcopy(proto_rpr)) if proto_rpr is not None else etree.Element(W + "rPr")
    rpr.tag = W + "rPr"
    set_marks(rpr, flags)
    if len(rpr):
        r.append(rpr)
    for part in re.split(r"(\n|\t)", text):
        if part == "\n":
            etree.SubElement(r, W + "br")
        elif part == "\t":
            etree.SubElement(r, W + "tab")
        elif part:
            te = etree.SubElement(r, W + "t")
            te.text = part
            te.set(XML_SPACE, "preserve")
    return r


def _rpr_key(rpr):
    """Run properties without marks, rsids and language: what a class compares."""
    if rpr is None:
        return b""
    rn = strip_rsid(copy.deepcopy(rpr))
    for tag in MARK_TAGS + ("lang",):
        for e in rn.findall(W + tag):
            rn.remove(e)
    return ser(rn)


TOKEN_RE = re.compile(r"\w+|\s+|[^\w\s]")


def char_formats(orig_runs, new_text, class_rpr):
    """The run properties for each character of new_text, carried over from the
    original paragraph's runs: unchanged words keep theirs, a replacement takes
    what it replaces, an insertion takes its neighbours' when they agree and the
    class's otherwise. None when the result would not keep the class's format
    as its most used one (the paragraph would change class)."""
    old_rprs = [rpr for rpr, n, _ in orig_runs for _ in range(n)]
    old_text = "".join(text for _, _, text in orig_runs)
    if not old_text or len({_rpr_key(r) for r in old_rprs}) < 2:
        return None                    # one format only: the class's is the same
    a = TOKEN_RE.findall(old_text)
    b = TOKEN_RE.findall(new_text)
    a_pos = [0]
    for tok in a:
        a_pos.append(a_pos[-1] + len(tok))
    b_pos = [0]
    for tok in b:
        b_pos.append(b_pos[-1] + len(tok))
    ops = []
    for op, a1, a2, b1, b2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        c = [op, a_pos[a1], a_pos[a2], b_pos[b1], b_pos[b2]]
        # a short match between two changes (" ", "de") is a coincidence, not kept text
        if (op == "equal" and ops and ops[-1][0] != "equal" and c[2] - c[1] < 4
                and a2 < len(a) and b2 < len(b)):
            ops[-1] = ["replace", ops[-1][1], c[2], ops[-1][3], c[4]]
            continue
        if op != "equal" and ops and ops[-1][0] != "equal":
            ops[-1] = ["replace", ops[-1][1], c[2], ops[-1][3], c[4]]
            continue
        ops.append(c)
    keys = {}
    def key(r):
        k = id(r)
        if k not in keys:
            keys[k] = _rpr_key(r)
        return keys[k]
    out = [None] * len(new_text)
    for op, a1, a2, b1, b2 in ops:
        if op == "equal":
            out[b1:b2] = old_rprs[a1:a2]
        elif b2 > b1:
            if a2 > a1:                # replaced: the most used format of what it replaces
                weight = collections.Counter(key(r) for r in old_rprs[a1:a2])
                top = weight.most_common(1)[0][0]
                pick = next(r for r in old_rprs[a1:a2] if key(r) == top)
            else:                      # inserted
                prev = old_rprs[a1 - 1] if a1 > 0 else None
                nxt = old_rprs[a1] if a1 < len(old_rprs) else None
                if prev is not None and (nxt is None or key(prev) == key(nxt)):
                    pick = prev
                elif prev is None and nxt is not None:
                    pick = nxt
                else:
                    pick = class_rpr
            out[b1:b2] = [pick] * (b2 - b1)
    weight = collections.Counter()
    for r in out:
        weight[key(r) if r is not None else _rpr_key(class_rpr)] += 1
    if weight and weight.most_common(1)[0][0] != _rpr_key(class_rpr):
        return None
    canon = {}                         # one object per format, so runs merge
    return [canon.setdefault(key(r), r) if r is not None else class_rpr for r in out]


def build_paragraph(doc, sig, segs, original=None, log=None):
    """A paragraph of class sig. With original (an item of doc.items: the
    paragraph this one is an edit of), unchanged words keep their run format."""
    cl = doc.classes[sig]
    if original is not None:
        new_text = "".join(s[1] for s in segs if s[0] == "t")
        rprs = char_formats(original[4], new_text, cl["rpr"])
        if rprs is not None:
            return build_para(doc, cl["ppr"], cl["rpr"], segs, rprs, log=log)
    return build_para(doc, cl["ppr"], cl["rpr"], segs, log=log)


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


def _spans(row):
    out = []
    for c in row["cells"]:
        gs = c["el"].find(f"{W}tcPr/{W}gridSpan")
        out.append(int(wattr(gs, "val")) if gs is not None and (wattr(gs, "val") or "").isdigit() else 1)
    return out


def _column_map(rows, new_rows, ncols):
    """When the edited rows have a different number of columns, work out where
    columns were added or removed. Returns src (one entry per new column: the
    old column it comes from, or None if new), or None if columns did not change."""
    plain = [i for i, r in enumerate(rows) if len(r["cells"]) == ncols and all(x == 1 for x in _spans(r))]
    if not plain or not new_rows:
        return None
    counts = collections.Counter(len(cells) for _, cells in new_rows)
    c_new = counts.most_common(1)[0][0]
    if c_new == ncols or c_new < 1:
        return None
    j = next(k for k, (_, cells) in enumerate(new_rows) if len(cells) == c_new)
    i = j if j in plain else plain[0]
    old = [canon_cell(c["text"]) for c in rows[i]["cells"]]
    new = [canon_cell(c) for c in new_rows[j][1]]
    src = []
    for op, a1, a2, b1, b2 in difflib.SequenceMatcher(a=old, b=new, autojunk=False).get_opcodes():
        if op == "equal":
            src += list(range(a1, a2))
        elif op == "replace":
            n = min(a2 - a1, b2 - b1)
            src += list(range(a1, a1 + n)) + [None] * (b2 - b1 - n)
        elif op == "insert":
            src += [None] * (b2 - b1)
    return src


def _blank_cell(tcell, row):
    """A copy of tcell with no text and the row's usual shading."""
    tc = copy.deepcopy(tcell["el"])
    paras = tc.findall(W + "p")
    for p in paras[1:]:
        tc.remove(p)
    for c in list(paras[0]):
        if ln(c) != "pPr":
            paras[0].remove(c)
    if tcell["marked"]:
        set_shd(tc, row["major_shd"])
    proto = dict(tcell["paras"][0], el=paras[0], segs=[], text="")
    return dict(el=tc, paras=[proto], fill=row["major"], shd=row["major_shd"], marked=False, text="")


def _remap_columns(tinfo, src):
    """A copy of the table analysis with columns added or removed as src says."""
    old_grid = [int(wattr(g, "w") or 0) for g in tinfo["el"].find(W + "tblGrid")]
    ncols = len(old_grid)
    rows = []
    for row in tinfo["rows"]:
        spans = _spans(row)
        plain = len(row["cells"]) == ncols and all(x == 1 for x in spans)
        new = dict(row)
        if plain:
            cells = []
            for j, k in enumerate(src):
                if k is not None:
                    cells.append(row["cells"][k])
                else:
                    near = next((src[x] for x in range(j - 1, -1, -1) if src[x] is not None),
                                next((x for x in src if x is not None), 0))
                    cells.append(_blank_cell(row["cells"][near], row))
            new["cells"] = cells
        else:
            owner, start = {}, 0           # old grid column -> cell index
            for ci, n in enumerate(spans):
                for g in range(start, start + n):
                    owner[g] = ci
                start += n
            span_new = collections.Counter()
            last = None
            for j, k in enumerate(src):
                ci = owner.get(k) if k is not None else last
                if ci is None:
                    ci = owner.get(next((x for x in src if x is not None), 0), 0)
                span_new[ci] += 1
                last = ci
            cells = []
            for ci, c in enumerate(row["cells"]):
                if span_new[ci] == 0:
                    continue
                c = dict(c, el=copy.deepcopy(c["el"]))
                pr = c["el"].find(W + "tcPr")
                if pr is None:
                    pr = etree.Element(W + "tcPr")
                    c["el"].insert(0, pr)
                for e in pr.findall(W + "gridSpan"):
                    pr.remove(e)
                if span_new[ci] > 1:
                    g = etree.Element(W + "gridSpan")
                    g.set(W + "val", str(span_new[ci]))
                    insert_ordered(pr, g, TCPR_ORDER)
                cells.append(c)
            new["cells"] = cells
        tr = copy.deepcopy(row["el"])
        for tc in tr.findall(W + "tc"):
            tr.remove(tc)
        for c in new["cells"]:
            tr.append(copy.deepcopy(c["el"]))
        new["el"] = tr
        rows.append(new)
    widths = []
    for j, k in enumerate(src):
        if k is not None:
            widths.append(old_grid[k])
        else:
            near = next((src[x] for x in range(j - 1, -1, -1) if src[x] is not None), 0)
            widths.append(old_grid[near] if old_grid else 0)
    total, new_total = sum(old_grid), sum(widths)
    if total and new_total:
        widths = [round(w * total / new_total) for w in widths]
        widths[-1] += total - sum(widths)
    return dict(tinfo, rows=rows, grid=widths)


def _apply_grid(tbl, widths):
    grid = tbl.find(W + "tblGrid")
    for g in list(grid):
        grid.remove(g)
    for w in widths:
        etree.SubElement(grid, W + "gridCol").set(W + "w", str(w))
    for tr in tbl.findall(W + "tr"):
        k = 0
        for tc in tr.findall(W + "tc"):
            gs = tc.find(f"{W}tcPr/{W}gridSpan")
            n = int(wattr(gs, "val")) if gs is not None else 1
            tcw = tc.find(f"{W}tcPr/{W}tcW")
            if tcw is not None and wattr(tcw, "type") in (None, "dxa"):
                tcw.set(W + "w", str(sum(widths[k:k + n])))
            k += n


def build_table(doc, bid, new_rows, stats, trace=None):
    tinfo = doc.tables[bid]
    ncols = len(tinfo["el"].find(W + "tblGrid"))
    src = _column_map(tinfo["rows"], new_rows, ncols)
    if src is not None:
        tinfo = _remap_columns(tinfo, src)
        stats["table_columns_changed"] += 1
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
            elif op == "replace":      # an extra row copies the row above it
                ti = i2 - 1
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
    if src is not None:
        _apply_grid(tbl, tinfo["grid"])
    return tbl


def _run_flags_of(rpr):
    return Doc._run_flags(rpr)


def _pair_score(old_segs, new_segs):
    """How alike two paragraphs' texts are (0 to 1)."""
    a = "".join(s[1] for s in old_segs if s[0] == "t")
    b = "".join(s[1] for s in new_segs if s[0] == "t")
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return sm.ratio() if sm.quick_ratio() >= 0.5 else 0.0


def _pair_edits(doc, orig_items, items, used, pending):
    """Find, for each rebuilt paragraph, the original paragraph it is an edit
    of: an unused paragraph of the same class, in the same stretch of the
    document, with similar text. Returns {index in items: item of doc.items}."""
    if not pending:
        return {}
    def key(it):
        if it[0] == "p":
            return ("p", it[1], doc.line_for(it[1], it[2]))
        return ("b", it[1])
    def plain(segs):
        return "".join(s[1] for s in segs if s[0] == "t")
    want = {j for _, _, _, j in pending}
    orig_keys = [key(it) for it in orig_items]
    new_keys = [key(it) for it in items]
    origin = {}
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=orig_keys, b=new_keys, autojunk=False).get_opcodes():
        if op != "replace":
            continue
        for j in range(j1, j2):
            if j not in want:
                continue
            sig, new = items[j][1], plain(items[j][2])
            best, score = None, 0.5
            for k in range(i1, i2):
                it = orig_items[k]
                if it[0] != "p" or k in used or it[1] != sig:
                    continue
                sm = difflib.SequenceMatcher(None, plain(it[2]), new, autojunk=False)
                if sm.quick_ratio() >= score and sm.ratio() >= score:
                    best, score = k, sm.ratio()
            if best is not None:
                used.add(best)
                origin[j] = orig_items[best]
    return origin


def trace_items(doc, items):
    """What verify expects for items copied unchanged from the original."""
    out = []
    for it in items:
        if it[0] == "p":
            out.append(("p", it[1][0], it[1][1], it[2]))
        elif it[1] in doc.tables:
            out.append(("tbl", [[(c["fill"], [p["segs"] for p in c["paras"]]) for c in r["cells"]]
                                for r in doc.tables[it[1]]["rows"]]))
        else:
            out.append(("blk", doc.blocks[it[1]][0]))
    return out


def place_block(doc, new_children, bid):
    """Append a copy of block bid; a section break goes into the paragraph before it."""
    kind, el = doc.blocks[bid]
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
        return None
    new = copy.deepcopy(el)
    new_children.append(new)
    return new


def rebuild(doc, orig_items, items, stats, trace=None):
    """The new children of a container (the body, a header, a note) from its
    edited items. Unchanged paragraphs are copied from orig_items."""
    pool = collections.defaultdict(collections.deque)
    for k, it in enumerate(orig_items):
        if it[0] == "p":
            pool[(it[1], doc.line_for(it[1], it[2]))].append(k)
    used = set()
    pending = []                       # (position in new_children, sig, segs, position in items)
    new_children = []
    for j, it in enumerate(items):
        if it[0] == "blk":
            place_block(doc, new_children, it[1])
            if trace is not None:
                trace.extend(trace_items(doc, [it]))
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
            k = pool[key].popleft()
            used.add(k)
            p = copy.deepcopy(orig_items[k][3])
            ppr = p.find(W + "pPr")
            if ppr is not None:
                for e in ppr.findall(W + "sectPr"):
                    ppr.remove(e)
            stats["paragraphs_kept"] += 1
        else:
            p = None
            pending.append((len(new_children), sig, segs, j))
            stats["paragraphs_rebuilt"] += 1
        if trace is not None:
            trace.append(("p", sig[0], sig[1], segs))
        new_children.append(p)

    stats["paragraphs_removed"] += sum(len(q) for q in pool.values())
    origin = _pair_edits(doc, orig_items, items, used, pending)
    for pos, sig, segs, j in pending:
        new_children[pos] = build_paragraph(doc, sig, segs, origin.get(j))
    return new_children


def _serialize(root, before):
    """root as bytes; the original bytes when nothing changed."""
    if etree.tostring(etree.fromstring(before), method="c14n") == etree.tostring(root, method="c14n"):
        return before
    m = re.match(rb"\s*<\?xml[^>]*\?>\s*", before)   # keep the XML declaration, as Word writes it
    return (m.group(0) if m else b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n') + etree.tostring(root)


def apply_text(original, text, output, lang="en", trace=None, track=None):
    """Apply edited text to the original .docx and write the result to output.

    When ``trace`` is a list, one entry per item is appended describing what
    was written (used by verify): the body's items, then for each other part
    ("part", key) and its items. With ``track`` (a dict with ``author`` and
    optionally ``date``), the changes are written as tracked changes."""
    doc = Doc(original, lang)
    body_items, part_items = parse_text(text, doc)
    stats = collections.Counter(paragraphs_removed=0)

    if track is not None:
        from . import docx_track
        tracker = docx_track.Tracker([doc.root] + [root for _, root in doc.files.values()],
                                     track.get("author"), track.get("date"))
        new_children, tracked_parts = docx_track.apply_tracked(doc, body_items, part_items, stats, tracker)
        trace = None
    else:
        new_children = rebuild(doc, doc.items, body_items, stats, trace)
    body = doc.body
    for c in list(body):
        body.remove(c)
    for c in new_children:
        body.append(c)
    if doc.final_sectpr is not None:
        body.append(doc.final_sectpr)

    for part in doc.parts:
        if trace is not None:
            trace.append(("part", part["key"]))
        if part["key"] not in part_items:
            if trace is not None:
                trace.extend(trace_items(doc, part["items"]))
            continue
        if track is not None:
            children = tracked_parts[part["key"]]
        else:
            children = rebuild(doc, part["items"], part_items[part["key"]], stats, trace)
        if not any(ln(c) in ("p", "tbl") for c in children):
            # a header, footer or note needs a paragraph: keep an empty one
            first = next((it[3] for it in part["items"] if it[0] == "p"), None)
            if first is not None:
                p = copy.deepcopy(first)
                for c in list(p):
                    if ln(c) != "pPr":
                        p.remove(c)
            else:
                p = etree.Element(W + "p", nsmap={"w": WNS})
            children.append(p)
            if trace is not None:
                sig = doc._signature(p, [])[0]
                trace.append(("p", sig[0], sig[1], []))
        container = part["container"]
        before = etree.tostring(container, method="c14n")
        for c in list(container):
            container.remove(c)
        for c in children:
            container.append(c)
        if etree.tostring(container, method="c14n") != before:
            stats["parts_edited"] += 1

    with zipfile.ZipFile(original) as zin:
        written = {"word/document.xml": _serialize(doc.root, zin.read("word/document.xml"))}
        for name, (data, root) in doc.files.items():
            written[name] = _serialize(root, data)
        with zipfile.ZipFile(output, "w") as zout:
            for info in zin.infolist():
                zout.writestr(info, written.get(info.filename) or zin.read(info.filename))
    return dict(stats)
