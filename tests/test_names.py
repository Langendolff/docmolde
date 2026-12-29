"""Class names: stable, readable, accepted in either language and from 0.1."""
import docxbuild as b

import docmolde


def classes(text):
    return [line.split(":")[0].strip("% ") for line in text.splitlines()
            if line.startswith("%   ")]


def test_names_do_not_depend_on_other_classes(make):
    """Removing a class from the document does not rename the others (0.1 did)."""
    full = make(b.para(b.run("Title", b=True), jc="center") + b.para(b.run("Note", sz=20))
                + b.body_para("The body of this document is the longest class of all."))
    without_title = make(b.para(b.run("Note", sz=20))
                         + b.body_para("The body of this document is the longest class of all."))
    assert "[10pt] Note" in docmolde.extract(full, lang="en")
    assert "[10pt] Note" in docmolde.extract(without_title, lang="en")


def test_clashing_classes_are_told_apart_by_what_differs(make):
    caption = '<w:p><w:pPr><w:spacing w:after="60" w:line="240" w:lineRule="auto"/></w:pPr>' \
              + b.run("Table 1 - Data", sz=20) + "</w:p>"
    source = '<w:p><w:pPr><w:spacing w:before="60" w:line="240" w:lineRule="auto"/></w:pPr>' \
             + b.run("Source: the author.", sz=20) + "</w:p>"
    path = make(caption + source + b.body_para("The body of this document is the longest class of all."))
    names = classes(docmolde.extract(path, lang="en"))
    assert "10pt-after3" in names and "10pt-before3" in names


def test_identical_descriptions_get_numbers(make):
    a = '<w:p><w:pPr><w:keepNext/></w:pPr>' + b.run("Kept with next") + "</w:p>"
    c = '<w:p><w:pPr><w:keepLines/></w:pPr>' + b.run("Lines kept") + "</w:p>"
    path = make(a + c + b.body_para("The body of this document is the longest class of all."))
    names = classes(docmolde.extract(path, lang="en"))
    assert "normal-1" in names and "normal-2" in names


def test_names_from_the_other_language_and_from_0_1_still_apply(report, out):
    text = docmolde.extract(report, lang="en")
    text = text.replace("[center] Sample City, 2026", "[centro] Sample City, 2027")
    text = text.replace("[10pt] Table 1 – Schedule", "[p4] Table 1 – Plan")   # 0.1 name
    r = docmolde.verify(report, text, out, lang="en")
    assert r["ok"], r["differences"]
    after = docmolde.extract(out, lang="en")
    assert "[center] Sample City, 2027" in after and "[10pt] Table 1 – Plan" in after
