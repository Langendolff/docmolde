"""The docmolde text format, independent of any file format.

A paragraph's content is a list of segments:
  ("t", text, (bold, italic, vert_align))  - a run of text
  ("a", atom_id, None)                     - an object kept from the original

Marks are written relative to the paragraph class: in a bold class, **x**
means "not bold".
"""
import re

SPECIAL = "\\*^~{|"
SHADE_TOKENS = ("{fundo}", "{shade}")
SHADE_BY_LANG = {"pt": "{fundo}", "en": "{shade}"}
ATOM_RE = re.compile(r"\{#(\d+)[^}]*\}")


def esc(text):
    out = []
    for ch in text:
        if ch in SPECIAL:
            out.append("\\" + ch)
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\t":
            out.append("\\t")
        else:
            out.append(ch)
    return "".join(out)


def merge_segments(segs):
    merged = []
    for sg in segs:
        if merged and sg[0] == "t" and merged[-1][0] == "t" and merged[-1][2] == sg[2]:
            merged[-1] = ("t", merged[-1][1] + sg[1], sg[2])
        else:
            merged.append(sg)
    return merged


def render_segments(segs, base):
    """Segments -> text. ``base`` is the class's (bold, italic, None)."""
    out = []
    cur = (False, False, None)
    for s in segs:
        if s[0] == "a":
            out.append("{#%d}" % s[1])
            continue
        b, i, va = s[2]
        want = (b != base[0], i != base[1], va)
        if want[1] != cur[1] and cur[1]:
            out.append("*")
        if want[0] != cur[0]:
            out.append("**")
        if want[1] != cur[1] and not cur[1]:
            out.append("*")
        if want[2] != cur[2]:
            if cur[2]:
                out.append("^" if cur[2] == "superscript" else "~")
            if want[2]:
                out.append("^" if want[2] == "superscript" else "~")
        cur = want
        out.append(esc(s[1]))
    if cur[2]:
        out.append("^" if cur[2] == "superscript" else "~")
    if cur[1]:
        out.append("*")
    if cur[0]:
        out.append("**")
    return "".join(out)


def parse_inline(s):
    """Text -> segments with marks relative to the class (inverse of render_segments)."""
    segs, buf = [], []
    b = i = False
    va = None

    def flush():
        if buf:
            segs.append(("t", "".join(buf), (b, i, va)))
            buf.clear()

    k = 0
    while k < len(s):
        c = s[k]
        if c == "\\" and k + 1 < len(s):
            n = s[k + 1]
            buf.append({"n": "\n", "t": "\t"}.get(n, n))
            k += 2
        elif s.startswith("**", k):
            flush(); b = not b; k += 2
        elif c == "*":
            flush(); i = not i; k += 1
        elif c == "^":
            flush(); va = None if va == "superscript" else "superscript"; k += 1
        elif c == "~":
            flush(); va = None if va == "subscript" else "subscript"; k += 1
        elif c == "{" and (m := ATOM_RE.match(s, k)):
            flush(); segs.append(("a", int(m.group(1)), None)); k = m.end()
        else:
            buf.append(c); k += 1
    flush()
    return merge_segments(segs)


def absolute_marks(rel_segs, base):
    """Relative marks (as written) -> absolute marks, given the class base."""
    return [("t", s[1], (s[2][0] ^ base[0], s[2][1] ^ base[1], s[2][2])) if s[0] == "t" else s
            for s in rel_segs]


# ---------------------------------------------------------------- tables

def row_line(cells):
    return "| " + " | ".join(cells) + " |"


def split_cells(line):
    """'| a | b |' -> ['a', 'b'], respecting \\| and {#n ...} labels."""
    cells, buf, k = [], [], 0
    s = line.strip()
    while k < len(s):
        c = s[k]
        if c == "\\" and k + 1 < len(s):
            buf.append(s[k:k + 2]); k += 2
        elif c == "{" and (m := ATOM_RE.match(s, k)):
            buf.append(m.group(0)); k = m.end()
        elif c == "|":
            cells.append("".join(buf)); buf = []; k += 1
        else:
            buf.append(c); k += 1
    cells.append("".join(buf))
    if cells and not cells[0].strip():
        cells = cells[1:]
    if cells and not cells[-1].strip():
        cells = cells[:-1]
    return [c.strip() for c in cells]


def split_paras(cell):
    """Split a cell at \\p without breaking other escapes."""
    out, buf, k = [], [], 0
    while k < len(cell):
        if cell[k] == "\\" and k + 1 < len(cell):
            if cell[k + 1] == "p":
                out.append("".join(buf).strip()); buf = []
            else:
                buf.append(cell[k:k + 2])
            k += 2
        else:
            buf.append(cell[k]); k += 1
    out.append("".join(buf).strip())
    return out


def take_shade(cell):
    """('{fundo} text') -> (True, 'text'); accepts the marker in any language."""
    for tok in SHADE_TOKENS:
        if cell.startswith(tok):
            return True, cell[len(tok):].strip()
    return False, cell


def canon_cell(cell):
    """Form used to decide whether a cell changed: labels and language ignored."""
    shaded, rest = take_shade(cell.strip())
    rest = re.sub(r"(?<!\\)\{#(\d+)[^}]*\}", r"{#\1}", rest)
    return ("\x00shade " if shaded else "") + rest


def canon_line(line):
    """Form used to compare whole lines: object labels and block descriptions ignored."""
    line = re.sub(r"(?<!\\)\{#\d+[^}]*\}", "{#}", line)
    line = re.sub(r"^\[#\d+[^\]]*\]", "[#]", line)
    if line.lstrip().startswith("|"):
        return row_line([canon_cell(c) for c in split_cells(line)])
    return line
