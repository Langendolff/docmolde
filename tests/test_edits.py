"""Edits to paragraphs, objects and blocks."""
import zipfile

import docxbuild as b

import docmolde


def doc_xml(path):
    return zipfile.ZipFile(path).read("word/document.xml").decode()


def edit(text, old, new, count=1):
    assert text.count(old) == count, (old, text.count(old))
    return text.replace(old, new)


def check(report, text, out):
    r = docmolde.verify(report, text, out, lang="en")
    assert r["ok"], r["differences"]
    return r["stats"]


def test_rewrite_paragraph_keeps_the_rest(report, out):
    text = docmolde.extract(report, lang="en")
    text = edit(text, "used to test docmolde.", "used to test docmolde end to end.")
    stats = check(report, text, out)
    assert stats["paragraphs_rebuilt"] == 1
    xml = doc_xml(out)
    assert "end to end." in xml
    assert '<w:ind w:firstLine="709"/>' in xml  # rebuilt with the body class format


def test_new_paragraphs_take_their_class_format(report, out):
    text = docmolde.extract(report, lang="en")
    text = edit(text, "[Heading1] {#5 bookmark}2 RESULTS",
                "[Heading1] 2 METHOD\nWe wrote **bold**, *italic*, CO~2~ and m^2^.\n"
                "[Heading1] {#5 bookmark}3 RESULTS")
    stats = check(report, text, out)
    assert stats["paragraphs_rebuilt"] == 3
    xml = doc_xml(out)
    assert '<w:pStyle w:val="Heading1"/>' in xml and "2 METHOD" in xml
    assert '<w:b/></w:rPr><w:t xml:space="preserve">bold</w:t>' in xml
    assert '<w:i/></w:rPr><w:t xml:space="preserve">italic</w:t>' in xml
    assert '<w:vertAlign w:val="subscript"/></w:rPr><w:t xml:space="preserve">2</w:t>' in xml
    assert '<w:vertAlign w:val="superscript"/></w:rPr><w:t xml:space="preserve">2</w:t>' in xml
    # the bookmark of the table of contents moved with the renamed heading
    assert xml.index('w:name="_Toc2"') > xml.index("2 METHOD")


def test_delete_and_reorder_paragraphs(report, out):
    text = docmolde.extract(report, lang="en")
    text = edit(text, "The picture above is a placeholder.\n", "")
    text = edit(text, "Table 1 shows the schedule.\n", "")
    text = edit(text, "[Heading1] {#5 bookmark}2 RESULTS\n",
                "[Heading1] {#5 bookmark}2 RESULTS\nTable 1 shows the schedule.\n")
    stats = check(report, text, out)
    assert stats["paragraphs_removed"] == 1
    assert "placeholder" not in doc_xml(out)


def test_move_and_delete_objects(report, out):
    text = docmolde.extract(report, lang="en")
    text = edit(text, 'It cites a source{#3 note @note1} and links to {#4 link:"an example site"}.',
                'It links to {#4 link:"an example site"}.')
    text = edit(text, "[center-empty] {#6 picture}\nThe picture above is a placeholder.",
                "The picture below is a placeholder.\n[center-empty] {#6 picture}")
    check(report, text, out)
    xml = doc_xml(out)
    assert "footnoteReference" not in xml
    assert 'r:id="rIdLink1"' in xml
    assert xml.index("below is a placeholder") < xml.index('r:embed="rIdImg1"')


def test_move_and_delete_blocks(report, out):
    text = docmolde.extract(report, lang="en")
    text = edit(text, "[#1 table of contents]\n", "")
    text = edit(text, "[center-bold] CONTENTS\n", "")
    stats = check(report, text, out)
    assert "Table of Contents" not in doc_xml(out)
    assert stats["blocks"] == 2  # section break + table


def test_repeated_empty_paragraphs(report, out):
    text = docmolde.extract(report, lang="en")
    text = edit(text, "[empty x3]", "[empty x5]")
    stats = check(report, text, out)
    assert stats["paragraphs_rebuilt"] == 2


def test_special_characters_round_trip(make, out):
    tricky = "a*b **c** x^2 y~1 {#9} pipe | back\\slash [bracket] tab\tend"
    path = make(b.body_para("Body text.") + b.body_para(tricky) + b.body_para("[starts with bracket"))
    text = docmolde.extract(path, lang="en")
    assert "\\[starts with bracket" in text
    text = edit(text, "tab\\tend", "tab\\tend!")
    r = docmolde.verify(path, text, out, lang="en")
    assert r["ok"], r["differences"]
    xml = doc_xml(out)
    assert "a*b **c** x^2 y~1 {#9} pipe | back\\slash [bracket] tab</w:t></w:r>" not in xml
    assert 'tab</w:t><w:tab/><w:t xml:space="preserve">end!' in xml


def test_explicit_bold_off_is_kept(make, out):
    path = make(b.para(b.run("Not bold here.", b_off=True), style="BoldStyle")
                + b.body_para("The body of this document is the longest class."))
    text = docmolde.extract(path, lang="en")
    text = edit(text, "[BoldStyle] Not bold here.", "[BoldStyle] Still not bold.")
    docmolde.apply(path, text, out, lang="en")
    xml = doc_xml(out)
    assert '<w:b w:val="0"/></w:rPr><w:t xml:space="preserve">Still not bold.' in xml


def test_marks_are_relative_to_a_bold_class(make, out):
    path = make(b.para(b.run("Title", b=True), jc="center")
                + b.body_para("The body of this document is the longest class."))
    text = docmolde.extract(path, lang="en")
    text = edit(text, "[center-bold] Title", "[center-bold] Title **not bold**")
    docmolde.apply(path, text, out, lang="en")
    xml = doc_xml(out)
    assert '<w:b/></w:rPr><w:t xml:space="preserve">Title </w:t>' in xml
    # the original run had an explicit bold, so "not bold" is written as an explicit off
    assert '<w:b w:val="0"/></w:rPr><w:t xml:space="preserve">not bold</w:t>' in xml


def test_portuguese_names_work_in_english_mode(report, out):
    text = docmolde.extract(report, lang="pt")
    text = edit(text, "Table 1 shows the schedule.", "[corpo] Table 1 shows the plan.")
    r = docmolde.verify(report, text, out, lang="en")
    assert r["ok"], r["differences"]


def test_paragraph_written_mostly_in_italic(report, out):
    """Its most used run is italic: the class must still read back the same."""
    text = docmolde.extract(report, lang="en")
    text = edit(text, "used to test docmolde.", "used to test *a very long title written in italics, long enough to be most of the paragraph*.")
    check(report, text, out)
