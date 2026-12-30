"""Rebuild the files in this folder. Run from the repository root:

    uv run python examples/build_examples.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tests"))

import docxbuild  # noqa: E402

import docmolde  # noqa: E402

doc = os.path.join(HERE, "report.docx")
docxbuild.make_docx(doc, docxbuild.report_body())
for lang in ("en", "pt"):
    with open(os.path.join(HERE, f"report.{lang}.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write(docmolde.extract(doc, lang=lang))

text = docmolde.extract(doc, lang="en")
edits = [
    ("used to test docmolde.", "used to show what **docmolde** does."),
    ("[Heading1] {#5 bookmark}2 RESULTS",
     "[Heading1] 2 METHOD\nThe text was edited as plain text and applied back onto the original file.\n"
     "[Heading1] {#5 bookmark}3 RESULTS"),
    ("| Review |  | {shade} |  |", "| Review |  | {shade} |  |\n| Publish |  |  | {shade} |"),
    ("The picture above is a placeholder.\n", ""),
    ("{#9 note number} A footnote.", "{#9 note number} Smith, J. *A Sample Book*. 2026."),
]
for old, new in edits:
    assert text.count(old) == 1, old
    text = text.replace(old, new)
with open(os.path.join(HERE, "report-edited.txt"), "w", encoding="utf-8", newline="\n") as f:
    f.write(text)
result = docmolde.verify(doc, text, os.path.join(HERE, "report-edited.docx"), lang="en")
print("ok" if result["ok"] else result["differences"], result["stats"])
