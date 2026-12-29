"""An edited paragraph keeps the run format (colour, size) of the words that did not change."""
import html
import re
import zipfile

import docxbuild as b

import docmolde

BODY = "The body of this document is the longest class of all, by far, with room to spare."


def runs(path, needle):
    """[(text, colour, size)] of the runs of the paragraph containing needle."""
    xml = zipfile.ZipFile(path).read("word/document.xml").decode()
    p = next(p for p in re.findall(r"<w:p>.*?</w:p>", xml) if needle in html.unescape(re.sub(r"<[^>]+>", "", p)))
    out = []
    for r in re.findall(r"<w:r>.*?</w:r>", p):
        text = html.unescape("".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", r)))
        color = re.search(r'<w:color w:val="(\w+)"/>', r)
        size = re.search(r'<w:sz w:val="(\d+)"/>', r)
        out.append((text, color and color.group(1), size and size.group(1)))
    return out


def colour_of(path, needle, word):
    return {c for t, c, _ in runs(path, needle) if word in t}


def warning_doc(make):
    return make(
        b.para(b.run("Mix the parts and "), b.run("never heat above 80 °C", color="FF0000"),
               b.run(" before the test starts.")) + b.body_para(BODY))


def apply(path, text, out):
    r = docmolde.verify(path, text, out, lang="en")
    assert r["ok"], r["differences"]
    return r["stats"]


def test_unchanged_red_words_stay_red(make, out):
    path = warning_doc(make)
    text = docmolde.extract(path, lang="en")
    text = text.replace("Mix the parts and", "Carefully mix both parts and")
    apply(path, text, out)
    assert colour_of(out, "Carefully", "never heat above 80 °C") == {"FF0000"}
    assert colour_of(out, "Carefully", "Carefully mix both parts") == {None}


def test_a_replaced_word_takes_the_format_it_replaces(make, out):
    path = warning_doc(make)
    text = docmolde.extract(path, lang="en")
    text = text.replace("above 80 °C", "above 60 °C")
    apply(path, text, out)
    assert colour_of(out, "Mix the parts", "60") == {"FF0000"}


def test_insertions_inside_and_at_the_edge_of_a_span(make, out):
    path = warning_doc(make)
    text = docmolde.extract(path, lang="en")
    text = text.replace("never heat above", "never, ever heat above")       # inside the red span
    text = text.replace("before the test starts.", "before the test starts. Then wait.")
    apply(path, text, out)
    assert colour_of(out, "Mix the parts", "ever heat") == {"FF0000"}
    assert colour_of(out, "Mix the parts", "Then wait.") == {None}


def test_rewriting_everything_does_not_leak_the_colour(make, out):
    path = warning_doc(make)
    text = docmolde.extract(path, lang="en")
    text = text.replace("Mix the parts and never heat above 80 °C before the test starts.",
                        "Read the manual and wear gloves at all times during the session.")
    apply(path, text, out)
    assert {c for _, c, _ in runs(out, "Read the manual")} == {None}


def test_marks_still_apply_on_kept_format(make, out):
    path = warning_doc(make)
    text = docmolde.extract(path, lang="en")
    text = text.replace("never heat above 80 °C", "**never** heat above 80 °C")
    apply(path, text, out)
    xml = zipfile.ZipFile(out).read("word/document.xml").decode()
    assert re.search(r'<w:b/><w:color w:val="FF0000"/></w:rPr><w:t[^>]*>never</w:t>', xml)


def test_when_the_odd_format_would_win_the_class_format_is_used(make, out):
    path = warning_doc(make)
    text = docmolde.extract(path, lang="en")
    text = text.replace("Mix the parts and never heat above 80 °C before the test starts.",
                        "and never heat above 80 °C")
    apply(path, text, out)
    assert {c for _, c, _ in runs(out, "never heat")} == {None}


def test_moved_paragraph_is_still_matched_only_nearby(make, out):
    """A paragraph edited far from where an unused look-alike was is built from its class."""
    path = make(b.para(b.run("Alpha "), b.run("red", color="FF0000"), b.run(" alpha alpha alpha."))
                + b.body_para(BODY) + b.body_para(BODY + " Second.")
                + b.para(b.run("Alpha blue alpha alpha alpha.")))
    text = docmolde.extract(path, lang="en")
    assert text.count("[normal] Alpha") == 2
    r = docmolde.verify(path, text, out, lang="en")
    assert r["ok"] and r["stats"].get("paragraphs_rebuilt", 0) == 0
