# docmolde

**An AI edits the text; the document keeps its formatting.**

[Leia em português](README.pt-BR.md)

docmolde turns a Word document (`.docx`) into compact plain text that an AI
model (or a person) can read and edit, then applies the edited text back onto
the original file **without losing its formatting**: styles, direct
formatting, tables, pictures, footnotes, fields, headers, page setup.

*Molde* is Portuguese for *mold*: the document is the mold, the text is poured
into it.

```
report.docx ──extract──▶ report.txt ──AI edits──▶ report.txt ──apply──▶ new.docx
                                                       (the original report.docx is the mold)
```

## Why

A `.docx` file is XML. The text is buried in markup: a 12-page project has
55,000 tokens of XML for 5,000 tokens of text. Asking an AI to edit the XML
wastes context and breaks things; giving it plain text loses the formatting
on the way back. docmolde sits in between:

| Document | Raw XML | docmolde text | Plain text |
|---|---|---|---|
| 12-page project, 16 formats, 3 tables | 55,323 | 6,050 (10.9%) | 4,939 |
| Lab report with 18 pictures, 4 tables | 188,490 | 9,644 (5.1%) | 7,514 |

(tokens, cl100k)

## Install

```bash
uv tool install docmolde        # or: pipx install docmolde
```

Python 3.10 or newer. The only dependency is `lxml`.

## Use

```bash
docmolde extract report.docx report.txt
# ... edit report.txt (an AI, or you) ...
docmolde apply   report.docx report.txt new.docx
docmolde verify  report.docx report.txt new.docx   # apply and check the result
docmolde measure report.docx                       # compare sizes
```

Commands also have Portuguese names (`extrair`, `aplicar`, `verificar`,
`medir`). `--lang pt|en` sets the language of the legend and messages; the
default follows your system language (or `DOCMOLDE_LANG`).

From Python:

```python
import docmolde

text = docmolde.extract("report.docx")
text = text.replace("Draft", "Final")
docmolde.apply("report.docx", text, "new.docx")
```

## The text format

```
%   p1: centered, bold — e.g. "FEDERAL UNIVERSITY OF EXAMPLE"
%   Heading1: style heading 1 — e.g. "1 INTRODUCTION"
%   body: justified, first-line indent 1.25 cm — e.g. "This report is a synthetic"
%
[p1] FEDERAL UNIVERSITY OF EXAMPLE
[p2 x3]
[Heading1] {#2 bookmark}1 INTRODUCTION
It cites a source{#3 note} and links to {#4 link:"an example site"}.
Water is H~2~O and 10^3^ is a thousand; **bold** and *italic* words.
[#3 table]
| Task | Jan | Feb | Mar |
| Write | {shade} |  |  |
```

- **One line per paragraph.** `[p1]`, `[Heading1]`: the paragraph's **class**,
  a group of paragraphs with the same formatting (style *and* direct
  formatting, since real-world templates are often formatted by hand). The
  most used class is the body and has no tag. The legend at the top describes
  every class, so an AI knows which one to use.
- `**bold**`, `*italic*`, `^superscript^`, `~subscript~`, `\n` line break.
  Marks are relative to the class: in a bold class, `**x**` means *not* bold.
- `{#n ...}`: an object inside a paragraph (picture, footnote, field, link,
  table-of-contents bookmark). It can be moved or deleted, not edited.
- `[#n ...]`: a kept block (table of contents, section break, table with
  vertically merged cells). It can be moved or deleted.
- `[#n table]` followed by `| cell | cell |` lines: an editable table. Rows
  can be edited, added (they copy the format of the row next to them) or
  deleted; the number of columns is fixed. In a cell, `\p` starts a new
  paragraph, `\|` is a literal bar, and `{shade}` (or `{fundo}`) shades the
  cell, for example to mark a month in a schedule.
- `[p2 x3]`: three empty paragraphs. Lines starting with `%` are ignored.
- Escape `\ * ^ ~ { |` with a backslash; a body paragraph starting with `[`
  is written `\[`.

See [docs/FORMAT.md](docs/FORMAT.md) for the full specification and
[examples/](examples/) for a document, its text in both languages, an edited
version and the result.

## How applying works

The edited text is applied **onto the original file**:

- A paragraph whose class and text did not change is copied from the original
  with everything it had.
- A new or edited paragraph is rebuilt from its class: the class's paragraph
  format and dominant run format, plus the bold/italic/sub/superscript marks
  in the text. An explicit "not bold" in the original is kept, so text does
  not inherit bold from a style.
- Table rows and cells are matched the same way; new rows copy their
  neighbour's borders, widths and fonts.
- Only `word/document.xml` is rewritten. Every other part of the package
  (styles, headers, footers, pictures, numbering, footnotes) is copied byte
  for byte.

`verify` re-reads the result and compares the paragraph format, run format and
marks of every paragraph, and the text, formatting and shading of every table
cell, with what the text asked for.

## Using it with an AI

The text is self-describing: give the model the extracted text and your
request, and ask for the whole text back.

```
You edit documents in the docmolde format described in the % lines of the text.
Return the WHOLE edited document, with no comments before or after it.
Use only the classes in the legend. Never invent [#n] or {#n}: they can only
be moved or deleted.
```

If `apply` fails, its error names the line and the problem (`unknown class
[p99]`, `table [#3] has 11 columns, but the row has 3 cells`): send it back to
the model and ask for a corrected text. Built-in AI commands and an MCP server
are planned (see the [changelog](CHANGELOG.md)).

## Limitations (0.1)

- Word only. PowerPoint, spreadsheets and OpenDocument are planned.
- Tables with vertically merged cells, or a table inside a cell, are closed
  blocks. Columns cannot be added or removed.
- Footnote, header and footer text is not exposed (only the `{#n note}`
  reference).
- In an edited paragraph, formatting of a span other than bold, italic,
  superscript and subscript (a different colour or size for a few words)
  falls back to the class format.
- Class names (`p1`, `p2`) follow the order of appearance and can change
  between extractions; the formatting they stand for does not.
- New headings are not in the table of contents until it is updated in Word
  (F9) or LibreOffice.

## Develop

```bash
git clone https://github.com/Langendolff/docmolde && cd docmolde
uv sync
uv run pytest
```

Tests build their documents in code ([tests/docxbuild.py](tests/docxbuild.py));
no real document is needed. If LibreOffice (`soffice`) or Wordcraft
(`wordcraft-cli`) is installed, extra tests check that edited files open and
validate. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[Apache License 2.0](LICENSE).
