"""Edits written as tracked changes (apply --track)."""
import re
import shutil
import subprocess
import zipfile

import pytest

import docmolde
from docmolde.cli import main


def xml(path, name="word/document.xml"):
    return zipfile.ZipFile(path).read(name).decode()


def edit(text, old, new):
    assert text.count(old) == 1, (old, text.count(old))
    return text.replace(old, new)


def tracked(report, text, out, author="Ana"):
    r = docmolde.verify(report, text, out, lang="en", track=True, author=author)
    assert r["ok"], (r["differences"], r["changed_parts"])
    return r["stats"]


def ins(x):
    return re.findall(r'<w:ins [^>]*>(.*?)</w:ins>', x)


def dels(x):
    return re.findall(r'<w:del [^>]*>(.*?)</w:del>', x)


def test_only_the_changed_words_are_marked(report, out):
    text = edit(docmolde.extract(report, lang="en"), "used to test docmolde.", "used to check docmolde.")
    tracked(report, text, out)
    x = xml(out)
    assert '<w:del w:id="' in x and 'w:author="Ana"' in x
    assert any("<w:delText xml:space=\"preserve\">test</w:delText>" in d for d in dels(x))
    assert any(">check<" in i for i in ins(x))
    assert "This report is a synthetic document used to </w:t>" in x   # unchanged words stay plain


def test_formatting_change_is_a_run_property_change(report, out):
    text = edit(docmolde.extract(report, lang="en"), "used to test docmolde.", "used to test **docmolde**.")
    tracked(report, text, out)
    x = xml(out)
    assert "<w:rPrChange " in x and not dels(x) and not ins(x)


def test_added_deleted_and_moved_paragraphs(report, out):
    text = docmolde.extract(report, lang="en")
    text = edit(text, "The picture above is a placeholder.\n", "")
    text = edit(text, "Table 1 shows the schedule.\n", "A new paragraph.\n")
    text = edit(text, "[Heading1] {#5 bookmark}2 RESULTS\n",
                "Water is H~2~O and 10^3^ is a thousand; **bold** and *italic* words.\n"
                "[Heading1] {#5 bookmark}2 RESULTS\n")
    text = text.replace("Water is H~2~O and 10^3^ is a thousand; **bold** and *italic* words.\n[Heading1] {#2",
                        "[Heading1] {#2", 1)
    stats = tracked(report, text, out)
    x = xml(out)
    assert stats["paragraphs_removed"] >= 1
    assert "placeholder" in x                                    # kept, marked deleted
    assert re.search(r'<w:pPr>.*?<w:rPr><w:del [^>]*/>', x)      # deleted paragraph mark
    assert re.search(r'<w:rPr><w:ins [^>]*/>', x)                # inserted paragraph mark


def test_tables(report, out):
    text = docmolde.extract(report, lang="en")
    text = edit(text, "| Review |  | {shade} |  |", "| Review |  |  | {shade} |\n| Publish | {shade} |  |  |")
    text = edit(text, "| Write | {shade} |  |  |", "| Draft | {shade} |  |  |")
    tracked(report, text, out)
    x = xml(out)
    assert re.search(r"<w:trPr><w:ins ", x)                      # new row
    assert "<w:tcPrChange " in x                                 # shading moved: no text change
    assert any(">Draft<" in i for i in ins(x)) and any(">Write<" in d for d in dels(x))


def test_deleted_table_rows_and_columns(report, out):
    text = docmolde.extract(report, lang="en")
    text = edit(text, "| Review |  | {shade} |  |\n", "")
    tracked(report, text, out)
    assert re.search(r"<w:trPr><w:del ", xml(out))
    text = docmolde.extract(report, lang="en")
    for old, new in (("| Task | Jan | Feb | Mar |", "| Task | Jan | Feb | Mar | Apr |"),
                     ("| Write | {shade} |  |  |", "| Write | {shade} |  |  |  |"),
                     ("| Review |  | {shade} |  |", "| Review |  | {shade} |  |  |")):
        text = edit(text, old, new)
    tracked(report, text, out)                                   # old table deleted, new inserted
    assert xml(out).count("<w:tbl>") == 2


def test_objects_headers_and_notes(report, out):
    text = docmolde.extract(report, lang="en")
    text = edit(text, ' and links to {#4 link:"an example site"}.', ".")
    text = edit(text, "[Header-right] Sample report", "[Header-right] Sample report 2026")
    text = edit(text, "} A footnote.", "} An edited footnote.")
    stats = tracked(report, text, out)
    assert stats["parts_edited"] == 2
    assert re.search(r"<w:hyperlink [^>]*><w:del ", xml(out))
    assert any("2026" in i for i in ins(xml(out, "word/header1.xml")))
    assert dels(xml(out, "word/footnotes.xml"))


def test_unchanged_text_has_no_changes(report, out):
    tracked(report, docmolde.extract(report, lang="en"), out)
    with zipfile.ZipFile(report) as a, zipfile.ZipFile(out) as b:
        for name in a.namelist():
            assert a.read(name) == b.read(name), name


def test_revision_ids_are_unique(report, out):
    text = docmolde.extract(report, lang="en")
    text = edit(text, "used to test docmolde.", "used to check docmolde.")
    text = edit(text, "The picture above is a placeholder.\n", "")
    tracked(report, text, out)
    ids = re.findall(r'<w:(?:ins|del|rPrChange) w:id="(\d+)"', xml(out))
    assert len(ids) == len(set(ids)) and min(map(int, ids)) > 2  # above the bookmarks' ids


def test_cli_track(report, tmp_path, capsys):
    txt, out = str(tmp_path / "r.txt"), str(tmp_path / "r.docx")
    assert main(["--lang", "en", "extract", report, txt]) == 0
    with open(txt, encoding="utf-8") as f:
        text = f.read().replace("used to test docmolde.", "used to check docmolde.")
    with open(txt, "w", encoding="utf-8") as f:
        f.write(text)
    assert main(["--lang", "en", "verify", report, txt, out, "--track", "--author", "Bia"]) == 0
    assert 'w:author="Bia"' in xml(out)


@pytest.mark.skipif(not shutil.which("wordcraft-cli"), reason="Wordcraft not installed")
def test_wordcraft_validates_tracked_document(report, out):
    text = docmolde.extract(report, lang="en")
    text = edit(text, "used to test docmolde.", "used to check **docmolde**.")
    text = edit(text, "The picture above is a placeholder.\n", "")
    text = edit(text, "| Review |  | {shade} |  |", "| Review |  |  | {shade} |\n| Publish |  |  |  |")
    tracked(report, text, out)
    r = subprocess.run(["wordcraft-cli", "validate", out], capture_output=True, text=True, timeout=120)
    assert "PASS" in r.stdout, r.stdout + r.stderr
