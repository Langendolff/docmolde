"""Without edits, a document must come back unchanged."""
import zipfile

import pytest
from lxml import etree

import docmolde


def c14n(path):
    xml = zipfile.ZipFile(path).read("word/document.xml")
    return etree.tostring(etree.fromstring(xml), method="c14n")


@pytest.mark.parametrize("lang", ["pt", "en"])
def test_unedited_document_is_identical(report, out, lang):
    text = docmolde.extract(report, lang=lang)
    stats = docmolde.apply(report, text, out, lang=lang)
    assert c14n(out) == c14n(report)
    assert stats.get("paragraphs_rebuilt", 0) == 0
    assert stats.get("table_rows_rebuilt", 0) == 0
    zo, zn = zipfile.ZipFile(report), zipfile.ZipFile(out)
    assert zo.namelist() == zn.namelist()
    for name in zo.namelist():
        assert zo.read(name) == zn.read(name), name     # byte for byte, document.xml included


@pytest.mark.parametrize("lang", ["pt", "en"])
def test_verify_passes_without_edits(report, out, lang):
    r = docmolde.verify(report, docmolde.extract(report, lang=lang), out, lang=lang)
    assert r["ok"], r


def test_text_written_in_one_language_applies_in_the_other(report, out):
    pt = docmolde.extract(report, lang="pt")
    docmolde.apply(report, pt, out, lang="en")
    assert c14n(out) == c14n(report)


def test_extraction_is_much_smaller_than_xml(report):
    m = docmolde.measure(report)
    assert m["docmolde"] < m["xml"] / 3
    assert m["tables"] == 1


def test_legend_and_classes_are_described(report):
    pt = docmolde.extract(report, lang="pt")
    en = docmolde.extract(report, lang="en")
    assert "centralizado, negrito" in pt and "centered, bold" in en
    assert "{fundo}" in pt and "{shade}" in en
    assert "\nThis report is a synthetic document used to test docmolde.\n" in pt


def test_class_names_come_from_formatting(report):
    en = docmolde.extract(report, lang="en")
    pt = docmolde.extract(report, lang="pt")
    for name in ("[center-bold] FEDERAL", "[empty x3]", "[center] Sample City", "[10pt] Table 1"):
        assert name in en
    for name in ("[centro-negrito] FEDERAL", "[vazio x3]", "[centro] Sample City", "[10pt] Table 1"):
        assert name in pt
