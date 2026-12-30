"""Editable tables: cells, rows, shading."""
import re
import zipfile

import docxbuild as b
import pytest

import docmolde


def doc_xml(path):
    return zipfile.ZipFile(path).read("word/document.xml").decode()


def rows_xml(path):
    return re.findall(r"<w:tr>.*?</w:tr>", doc_xml(path))


def edit(text, old, new):
    assert text.count(old) == 1, old
    return text.replace(old, new)


def check(report, text, out, lang="en"):
    r = docmolde.verify(report, text, out, lang=lang)
    assert r["ok"], r["differences"]
    return r["stats"]


def test_edit_one_cell(report, out):
    text = docmolde.extract(report, lang="en")
    text = edit(text, "| Write | {shade} |  |  |", "| Draft | {shade} |  |  |")
    stats = check(report, text, out)
    assert stats["table_rows_rebuilt"] == 1 and stats["table_rows_kept"] == 2
    row = rows_xml(out)[1]
    assert "Draft" in row and 'w:fill="808080"' in row


def test_add_row_copies_neighbour_format(report, out):
    text = docmolde.extract(report, lang="en")
    text = edit(text, "| Review |  | {shade} |  |", "| Review |  | {shade} |  |\n| Publish |  |  | {shade} |")
    check(report, text, out)
    rows = rows_xml(out)
    assert len(rows) == 4
    new = rows[3]
    assert "Publish" in new
    assert new.count('<w:tcW w:w="1000" w:type="dxa"/>') == 3
    assert new.count('w:fill="808080"') == 1


def test_delete_row(report, out):
    text = docmolde.extract(report, lang="en")
    text = edit(text, "| Write | {shade} |  |  |\n", "")
    stats = check(report, text, out)
    assert len(rows_xml(out)) == 2
    assert stats["table_rows_removed"] == 1


def test_shading_on_and_off(report, out):
    text = docmolde.extract(report, lang="en")
    text = edit(text, "| Write | {shade} |  |  |", "| Write |  | {shade} | {shade} |")
    check(report, text, out)
    row = rows_xml(out)[1]
    cells = re.findall(r"<w:tc>.*?</w:tc>", row)
    assert ['w:fill="808080"' in c for c in cells] == [False, False, True, True]


def test_shading_marker_in_either_language(report, out):
    text = docmolde.extract(report, lang="en")
    text = edit(text, "| Review |  | {shade} |  |", "| Review | {fundo} |  |  |")
    check(report, text, out)
    cells = re.findall(r"<w:tc>.*?</w:tc>", rows_xml(out)[2])
    assert ['w:fill="808080"' in c for c in cells] == [False, True, False, False]


def test_cell_with_paragraphs_marks_and_bar(report, out):
    text = docmolde.extract(report, lang="en")
    text = edit(text, "| Review |  | {shade} |  |", "| Review\\p**final** a\\|b |  | {shade} |  |")
    check(report, text, out)
    first = re.findall(r"<w:tc>.*?</w:tc>", rows_xml(out)[2])[0]
    assert first.count("<w:p>") == 2
    assert '<w:b/></w:rPr><w:t xml:space="preserve">final</w:t>' in first
    assert "a|b" in first


def test_column_count_mismatch_is_an_error(report, out):
    text = docmolde.extract(report, lang="en")
    text = edit(text, "| Write | {shade} |  |  |", "| Write | {shade} |")
    with pytest.raises(docmolde.TextError) as e:
        docmolde.apply(report, text, out, lang="en")
    assert e.value.line is not None
    assert "4 columns" in e.value.message and "2 cells" in e.value.message


def test_row_outside_a_table_is_an_error(report, out):
    text = docmolde.extract(report, lang="en")
    text = edit(text, "Table 1 shows the schedule.", "Table 1 shows the schedule.\n| stray | row |")
    with pytest.raises(docmolde.TextError):
        docmolde.apply(report, text, out, lang="en")


def test_horizontal_merge_stays_editable(make, out):
    path = make(b.body_para("Body.") + b.table([
        [b.cell("TEAM", bold=True, width=4000, span=2)],
        [b.cell("Name"), b.cell("Role")],
        [b.cell("Ana"), b.cell("Writer")],
    ]))
    text = docmolde.extract(path, lang="en")
    assert "| TEAM |" in text
    text = edit(text, "| Ana | Writer |", "| Ana | Writer |\n| Bia | Reviewer |")
    r = docmolde.verify(path, text, out, lang="en")
    assert r["ok"], r["differences"]
    assert "Reviewer" in doc_xml(out)


def test_vertical_merge_is_a_closed_block(make, out):
    merged = ('<w:tc><w:tcPr><w:vMerge w:val="restart"/></w:tcPr><w:p><w:r><w:t>A</w:t></w:r></w:p></w:tc>'
              '<w:tc><w:p><w:r><w:t>B</w:t></w:r></w:p></w:tc>')
    cont = '<w:tc><w:tcPr><w:vMerge/></w:tcPr><w:p/></w:tc><w:tc><w:p><w:r><w:t>C</w:t></w:r></w:p></w:tc>'
    path = make(b.body_para("Body.") + b.table([[merged], [cont]]))
    text = docmolde.extract(path, lang="en")
    assert re.search(r'\[#1 table 2x2: "ABC…"\]', text)
    assert "| A |" not in text
    docmolde.apply(path, text, out, lang="en")


def team_table(make):
    return make(b.body_para("The body of this document is the longest class of all.") + b.table([
        [b.cell("PARTICIPANTS", bold=True, width=6000, span=3)],
        [b.cell("Name", bold=True), b.cell("ID", bold=True), b.cell("Hours", bold=True)],
        [b.cell("Ana"), b.cell("123"), b.cell("4 h")],
        [b.cell("Bia"), b.cell("456"), b.cell("20 h")],
    ]))


def grid(path):
    return [int(w) for w in re.findall(r'<w:gridCol w:w="(\d+)"/>', doc_xml(path))]


def test_add_columns(make, out):
    path = team_table(make)
    text = docmolde.extract(path, lang="en")
    text = edit(text, "| Name | ID | Hours |", "| Name | ID | Role | Hours | Total |")
    text = edit(text, "| Ana | 123 | 4 h |", "| Ana | 123 | Writer | 4 h | 0.00 |")
    text = edit(text, "| Bia | 456 | 20 h |", "| Bia | 456 | Reviewer | 20 h | 0.00 |")
    r = docmolde.verify(path, text, out, lang="en")
    assert r["ok"], r["differences"]
    assert r["stats"]["table_columns_changed"] == 1
    assert len(grid(out)) == 5 and sum(grid(out)) == 6000      # same total width
    rows = rows_xml(out)
    assert '<w:gridSpan w:val="5"/>' in rows[0]                 # the title row stretched
    header = re.findall(r"<w:tc>.*?</w:tc>", rows[1])
    assert len(header) == 5 and "Role" in header[2]
    assert '<w:b/></w:rPr><w:t xml:space="preserve">Role' in header[2]   # new header cell is bold too
    after = docmolde.extract(out, lang="en")
    assert "| Ana | 123 | Writer | 4 h | 0.00 |" in after


def test_add_column_left_empty_in_some_rows(make, out):
    path = team_table(make)
    text = docmolde.extract(path, lang="en")
    text = edit(text, "| Name | ID | Hours |", "| Name | ID | Hours | Notes |")
    text = edit(text, "| Ana | 123 | 4 h |", "| Ana | 123 | 4 h |  |")
    text = edit(text, "| Bia | 456 | 20 h |", "| Bia | 456 | 20 h | on leave |")
    r = docmolde.verify(path, text, out, lang="en")
    assert r["ok"], r["differences"]
    assert len(grid(out)) == 4


def test_remove_a_column(make, out):
    path = team_table(make)
    text = docmolde.extract(path, lang="en")
    text = edit(text, "| Name | ID | Hours |", "| Name | Hours |")
    text = edit(text, "| Ana | 123 | 4 h |", "| Ana | 4 h |")
    text = edit(text, "| Bia | 456 | 20 h |", "| Bia | 20 h |")
    r = docmolde.verify(path, text, out, lang="en")
    assert r["ok"], r["differences"]
    assert len(grid(out)) == 2 and sum(grid(out)) == 6000
    assert "123" not in doc_xml(out)
    assert '<w:gridSpan w:val="2"/>' in rows_xml(out)[0]


def test_new_month_column_in_a_schedule(report, out):
    text = docmolde.extract(report, lang="en")
    text = edit(text, "| Task | Jan | Feb | Mar |", "| Task | Jan | Feb | Mar | Apr |")
    text = edit(text, "| Write | {shade} |  |  |", "| Write | {shade} |  |  |  |")
    text = edit(text, "| Review |  | {shade} |  |", "| Review |  | {shade} |  | {shade} |")
    r = docmolde.verify(report, text, out, lang="en")
    assert r["ok"], r["differences"]
    cells = re.findall(r"<w:tc>.*?</w:tc>", rows_xml(out)[2])
    assert ['w:fill="808080"' in c for c in cells] == [False, False, True, False, True]


def test_extra_row_after_edited_rows_copies_the_row_above(report, out):
    """Not the header before the edited stretch (bold, in this table)."""
    text = docmolde.extract(report, lang="en")
    text = edit(text, "| Write | {shade} |  |  |", "| Draft | {shade} |  |  |")
    text = edit(text, "| Review |  | {shade} |  |", "| Check |  | {shade} |  |\n| Publish |  |  |  |")
    check(report, text, out)
    publish = next(r for r in rows_xml(out) if "Publish" in r)
    assert "<w:b/>" not in publish
