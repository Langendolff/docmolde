"""Error reporting, the command line and the language setting."""
import os
import shutil
import subprocess
import sys

import pytest

import docmolde
from docmolde.cli import main
from docmolde.i18n import default_lang


@pytest.mark.parametrize("line, message", [
    ("[nope] text", "unknown class [nope]"),
    ("[#99 table]", "block [#99] does not exist"),
    ("Text with {#99 picture}.", "object {#99} does not exist"),
])
def test_errors_name_the_line_and_write_nothing(report, out, line, message):
    text = docmolde.extract(report, lang="en") + line + "\n"
    with pytest.raises(docmolde.TextError) as e:
        docmolde.apply(report, text, out, lang="en")
    assert message in e.value.message
    assert e.value.line == len(text.splitlines())
    assert not os.path.exists(out)


def test_errors_in_portuguese(report, out):
    text = docmolde.extract(report, lang="pt") + "[nada] texto\n"
    with pytest.raises(docmolde.TextError) as e:
        docmolde.apply(report, text, out, lang="pt")
    assert "classe [nada] desconhecida" in e.value.message


def test_not_a_docx(tmp_path):
    bad = tmp_path / "x.docx"
    bad.write_text("not a zip")
    with pytest.raises(docmolde.UnsupportedDocument):
        docmolde.extract(str(bad))
    with pytest.raises(docmolde.UnsupportedDocument):
        docmolde.extract(str(tmp_path / "x.pdf"))


def test_cli_extract_apply_verify(report, tmp_path, capsys):
    txt, out = str(tmp_path / "t.txt"), str(tmp_path / "o.docx")
    assert main(["--lang", "en", "extract", report, txt]) == 0
    with open(txt, encoding="utf-8") as f:
        text = f.read().replace("used to test docmolde.", "used to test the CLI.")
    with open(txt, "w", encoding="utf-8") as f:
        f.write(text)
    assert main(["--lang", "en", "apply", report, txt, out]) == 0
    assert "rebuilt 1" in capsys.readouterr().out
    assert main(["--lang", "en", "verify", report, txt, out]) == 0
    assert "OK" in capsys.readouterr().out


def test_cli_portuguese_aliases_and_stdout(report, tmp_path, capsys):
    assert main(["--lang", "pt", "extrair", report]) == 0
    text = capsys.readouterr().out
    assert text.startswith("% docmolde: cada linha")
    txt = tmp_path / "t.txt"
    txt.write_text(text, encoding="utf-8")
    assert main(["--lang", "pt", "verificar", report, str(txt), str(tmp_path / "o.docx")]) == 0
    assert "parágrafos: mantidos" in capsys.readouterr().out


def test_cli_error_exit_code(report, tmp_path, capsys):
    txt = tmp_path / "t.txt"
    txt.write_text(docmolde.extract(report, lang="en") + "[nope] x\n", encoding="utf-8")
    assert main(["--lang", "en", "apply", report, str(txt), str(tmp_path / "o.docx")]) == 2
    err = capsys.readouterr().err
    assert "error: line" in err and "unknown class [nope]" in err


def test_cli_measure(report, capsys):
    assert main(["--lang", "en", "measure", report]) == 0
    assert "docmolde" in capsys.readouterr().out


def test_module_entry_point(report):
    r = subprocess.run([sys.executable, "-m", "docmolde", "--lang", "en", "extract", report],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0 and "FEDERAL UNIVERSITY OF EXAMPLE" in r.stdout


def test_default_language_follows_environment(monkeypatch):
    for var in ("DOCMOLDE_LANG", "LC_ALL", "LC_MESSAGES", "LANG"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("LANG", "pt_BR.UTF-8")
    assert default_lang() == "pt"
    monkeypatch.setenv("DOCMOLDE_LANG", "en")
    assert default_lang() == "en"


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice not installed")
def test_libreoffice_opens_edited_document(report, tmp_path):
    text = docmolde.extract(report, lang="en")
    text = text.replace("| Review |  | {shade} |  |", "| Review |  | {shade} |  |\n| Publish |  |  | {shade} |")
    text = text.replace("used to test docmolde.", "used to test **docmolde** with LibreOffice.")
    out = tmp_path / "edited.docx"
    docmolde.apply(report, text, str(out), lang="en")
    r = subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(tmp_path), str(out)],
                       capture_output=True, text=True, timeout=180)
    pdf = tmp_path / "edited.pdf"
    assert pdf.exists() and pdf.stat().st_size > 1000, r.stderr


@pytest.mark.skipif(not shutil.which("wordcraft-cli"), reason="Wordcraft not installed")
def test_wordcraft_validates_edited_document(report, tmp_path):
    text = docmolde.extract(report, lang="en")
    text = text.replace("| Review |  | {shade} |  |", "| Review |  | {shade} |  |\n| Publish |  |  | {shade} |")
    text = text.replace("[Heading1] {#5 bookmark}2 RESULTS", "[Heading1] 2 METHOD\nNew **text**.\n[Heading1] {#5 bookmark}3 RESULTS")
    out = tmp_path / "edited.docx"
    docmolde.apply(report, text, str(out), lang="en")
    for path in (report, str(out)):
        r = subprocess.run(["wordcraft-cli", "validate", path], capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stdout
