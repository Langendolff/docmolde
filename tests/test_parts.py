"""Headers, footers, footnotes and endnotes: sections [@name] after the body."""
import zipfile

import pytest
from docxbuild import NS, body_para, para, run, X

import docmolde
from docmolde.api import removed_refs


def part(path, name):
    return zipfile.ZipFile(path).read(name)


def edit(text, old, new):
    assert text.count(old) == 1, (old, text.count(old))
    return text.replace(old, new)


def check(src, text, out, lang="en"):
    r = docmolde.verify(src, text, out, lang=lang)
    assert r["ok"], (r["differences"], r["changed_parts"])
    return r["stats"]


def test_extract_lists_the_parts(report):
    text = docmolde.extract(report, lang="en")
    assert "\n[@header1 sections 1, 2]\n[Header-right] Sample report\n" in text
    assert "\n[@footer1 sections 1, 2]\n" in text
    assert "\n[@note1]\n[FootnoteText] {#9 note number} A footnote.\n" in text
    assert "It cites a source{#3 note @note1}" in text
    pt = docmolde.extract(report, lang="pt")
    assert "[@cabecalho1 seções 1, 2]" in pt and "[@nota1]" in pt and "{#3 nota @nota1}" in pt


def test_edit_header_rewrites_only_the_header(report, out):
    text = docmolde.extract(report, lang="en")
    text = edit(text, "[Header-right] Sample report", "[Header-right] Sample report, **2026**")
    stats = check(report, text, out)
    assert stats["parts_edited"] == 1
    xml = part(out, "word/header1.xml").decode()
    assert "Sample report, " in xml and '<w:b/></w:rPr><w:t xml:space="preserve">2026' in xml
    assert '<w:pStyle w:val="Header"/><w:jc w:val="right"/>' in xml
    for name in ("word/document.xml", "word/footer1.xml", "word/footnotes.xml"):
        assert part(out, name) == part(report, name)


def test_edit_footnote_keeps_its_number_and_the_separators(report, out):
    text = docmolde.extract(report, lang="en")
    text = edit(text, "{#9 note number} A footnote.", "{#9 note number} Smith, *A Book*, 2020.\n"
                "[FootnoteText] A second paragraph.")
    check(report, text, out)
    xml = part(out, "word/footnotes.xml").decode()
    assert "<w:footnoteRef/>" in xml and "A Book" in xml and "A second paragraph." in xml
    assert "<w:separator/>" in xml and "<w:continuationSeparator/>" in xml
    assert xml.count('<w:pStyle w:val="FootnoteText"/>') == 2
    assert part(out, "word/document.xml") == part(report, "word/document.xml")


def test_parts_left_out_stay_as_they_were(report, out):
    text = docmolde.extract(report, lang="en")
    body = text[:text.index("\n[@header1")] + "\n"
    body = edit(body, "used to test docmolde.", "used to test docmolde again.")
    check(report, body, out)
    for name in ("word/header1.xml", "word/footer1.xml", "word/footnotes.xml"):
        assert part(out, name) == part(report, name)
    assert removed_refs(text, body) == []
    assert removed_refs(text, edit(text, "[Header-center-empty] {#8 field}\n", "")) == ["8"]


def test_unchanged_text_gives_identical_parts(report, out):
    text = docmolde.extract(report, lang="en")
    check(report, text, out)
    with zipfile.ZipFile(report) as a, zipfile.ZipFile(out) as b:
        for name in a.namelist():
            assert a.read(name) == b.read(name), name


def test_names_work_in_either_language(report, out):
    text = docmolde.extract(report, lang="en")
    text = edit(text, "[@note1]", "[@nota1]")
    text = edit(text, "} A footnote.", "} Uma nota.")
    check(report, text, out)
    assert "Uma nota." in part(out, "word/footnotes.xml").decode()


def test_empty_section_keeps_one_empty_paragraph(report, out):
    text = docmolde.extract(report, lang="en")
    text = edit(text, "[Header-right] Sample report\n", "")
    check(report, text, out)
    xml = part(out, "word/header1.xml").decode()
    assert "Sample report" not in xml and xml.count("<w:p>") == 1


@pytest.mark.parametrize("old,new,msg", [
    ("[@note1]", "[@note7]", "unknown part [@note7]"),
    ("[@footer1 sections 1, 2]", "[@header1]", "part [@header1] appears twice"),
    ("[FootnoteText] {#9 note number}", "[FootnoteText] {#8}", "object {#8} belongs to [@footer1]"),
    ("The picture above", "{#9} The picture above", "object {#9} belongs to [@note1] and cannot move to the body"),
])
def test_errors(report, out, old, new, msg):
    text = edit(docmolde.extract(report, lang="en"), old, new)
    with pytest.raises(docmolde.TextError) as e:
        docmolde.apply(report, text, out, lang="en")
    assert msg in str(e.value)


def _with_parts(src, dst, header, endnote):
    """Copy src with another header and an endnote."""
    end = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:endnotes {NS}>'
           '<w:endnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:endnote>'
           f'<w:endnote w:id="1">{endnote}</w:endnote></w:endnotes>')
    hdr = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:hdr {NS}>{header}</w:hdr>'
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename == "word/_rels/document.xml.rels":
                data = data.replace(b"</Relationships>", (
                    b'<Relationship Id="rIdEnd" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                    b'relationships/endnotes" Target="endnotes.xml"/></Relationships>'))
            if info.filename == "word/header1.xml":
                data = hdr.encode()
            zout.writestr(info, data)
        zout.writestr("word/endnotes.xml", end)
    return dst


def test_endnotes_and_header_objects(make, tmp_path, out):
    src = make(body_para("Text") + para("See", X('<w:r><w:endnoteReference w:id="1"/></w:r>')))
    header = para("Left", X('<w:r><w:ptab w:relativeTo="margin" w:alignment="right" w:leader="none"/></w:r>'),
                  run("Right"))
    src = _with_parts(src, str(tmp_path / "parts.docx"), header,
                      para(X('<w:r><w:endnoteRef/></w:r>'), run(" An endnote.")))
    text = docmolde.extract(src, lang="en")
    assert "{#1 note @endnote1}" in text and "\n[@endnote1]\n" in text
    assert "Left{#2 tab}Right" in text      # a positional tab is kept, not dropped
    text = edit(text, "Left{#2 tab}Right", "Left side{#2 tab}Right side")
    text = edit(text, " An endnote.", " An edited endnote.")
    check(src, text, out)
    assert b"<w:ptab " in part(out, "word/header1.xml") and b"Left side" in part(out, "word/header1.xml")
    assert b"An edited endnote." in part(out, "word/endnotes.xml")
