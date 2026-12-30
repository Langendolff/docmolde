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
uv tool install 'docmolde[ai]'  # with the `docmolde ai` command
```

Python 3.10 or newer. The only dependency is `lxml` (`docmolde ai` also needs `anthropic`, which the `ai` extra installs).

## Use

```bash
docmolde extract report.docx report.txt
# ... edit report.txt (an AI, or you) ...
docmolde apply   report.docx report.txt new.docx
docmolde verify  report.docx report.txt new.docx   # apply and check the result
docmolde measure report.docx                       # compare sizes
docmolde apply   report.docx report.txt new.docx --track --author "Ana"
```

Commands also have Portuguese names (`extrair`, `aplicar`, `verificar`,
`medir`). `--lang pt|en` sets the language of the legend, class descriptions
and messages; the default follows your system language (or `DOCMOLDE_LANG`).
The syntax of the text is in English either way, so a document always gives
the same text.

From Python:

```python
import docmolde

text = docmolde.extract("report.docx")
text = text.replace("Draft", "Final")
docmolde.apply("report.docx", text, "new.docx")
```

## The text format

```
%   center-bold: centered, bold — e.g. "FEDERAL UNIVERSITY OF EXAMPLE"
%   Heading1: style heading 1 — e.g. "1 INTRODUCTION"
%   body: justified, first-line indent 1.25 cm — e.g. "This report is a synthetic"
%
[center-bold] FEDERAL UNIVERSITY OF EXAMPLE
[empty x3]
[Heading1] {#2 bookmark}1 INTRODUCTION
It cites a source{#3 note @note1} and links to {#4 link:"an example site"}.
Water is H~2~O and 10^3^ is a thousand; **bold** and *italic* words.
[#3 table]
| Task | Jan | Feb | Mar |
| Write | {shade} |  |  |

[@header1 sections 1, 2]
[Header-right] Sample report

[@note1]
[FootnoteText] {#9 note number} A footnote.
```

- **One line per paragraph.** `[center-bold]`, `[Heading1]`: the paragraph's **class**,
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
  deleted, and columns can be added or removed by changing every row the
  same way (merged title rows stretch to fit). In a cell, `\p` starts a new
  paragraph, `\|` is a literal bar, and `{shade}` shades the
  cell, for example to mark a month in a schedule.
- `[@header1]`, `[@footer1]`, `[@note1]`, `[@endnote1]`: after the body,
  the text of each header, footer and note, in the same format. A part left
  out of the edited text stays as it was. `{#3 note @note1}` is the
  reference to note 1.
- `[empty x3]`: three empty paragraphs. Lines starting with `%` are ignored.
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
  in the text. In an edited paragraph, words that did not change keep their
  own format (a word in red, a different size), and a word that replaces
  another takes its format. An explicit "not bold" in the original is kept, so text does
  not inherit bold from a style.
- Table rows and cells are matched the same way; new rows copy their
  neighbour's borders, widths and fonts.
- Headers, footers and notes are rebuilt the same way, when their section is
  in the text. Only `word/document.xml` and the header, footer and note
  files can change, and only if their content did. Every other part of the
  package (styles, pictures, numbering, settings) is copied byte for byte.

`verify` re-reads the result and compares the paragraph format, run format and
marks of every paragraph, and the text, formatting and shading of every table
cell, with what the text asked for.

### Tracked changes

With `--track` (`track=True` in Python and in the MCP tools), the edits are
written as Word tracked changes, by `--author` (default `docmolde`; `Claude`
for `docmolde ai`), so a person can review them in Word or LibreOffice and
accept or reject each one:

- an edited paragraph is compared word by word: only the words that changed
  are marked deleted and inserted, and a word that only changed format
  (made bold, say) gets a formatting change;
- new paragraphs and table rows are marked inserted; removed ones stay in the
  document, marked deleted; a moved paragraph is deleted where it was and
  inserted where it goes;
- in a table, an edited cell shows its old text deleted and the new one
  inserted, and a cell whose shading changed gets a cell formatting change.
  If columns are added or removed, the old table is marked deleted and the
  new one inserted;
- headers, footers and notes are tracked the same way.

`verify --track` checks that accepting every change gives exactly what a
plain `apply` writes, and that rejecting every change gives the original.

## Using it with an AI

### With Claude, in one command

```bash
uv tool install 'docmolde[ai]'
ant auth login                  # or set ANTHROPIC_API_KEY
docmolde ai report.docx "Turn the schedule into a monthly plan up to June" -o new.docx --diff
```

`docmolde ai` sends the document's text and your request to Claude
(`claude-opus-5-5` by default; `--model` and `--effort` change it), applies
the answer onto the original and checks the result. If the answer does not
apply, the error goes back to the model, up to `--tries` times (3). It warns
when the model removed a picture, note or table, never overwrites the
original, and prints the tokens it used. Only the text goes to the API, not
the file. Credentials come from `ant auth login` (Anthropic's CLI) or
`ANTHROPIC_API_KEY`; usage is billed to that Claude API account.

From Python: `docmolde.ai.edit("report.docx", "request", "new.docx")`.

### Inside Claude Code, Claude Desktop and other MCP clients

```bash
claude mcp add docmolde -- uvx --from 'docmolde[mcp]' docmolde mcp
```

For Claude Desktop, add this to `claude_desktop_config.json`:

```json
{"mcpServers": {"docmolde": {"command": "uvx", "args": ["--from", "docmolde[mcp]", "docmolde", "mcp"]}}}
```

The assistant gets four tools: `extract` (read a document as docmolde text),
`replace` (change snippets of that text and write a new document, without
sending the rest again), `apply` (apply a whole edited text) and `measure`.
`replace` and `apply` check the result, report removed objects and never
change the original. No API key is needed: the assistant you are talking to
does the editing. Needs Python 3.11 or newer.

### In AI chats in the browser (a skill)

Web chats cannot run docmolde from your computer, so docmolde also comes as a
**skill**: a zip with instructions for the AI and docmolde's code inside. The
AI runs it in the chat's own code environment, on the .docx you attach, and
gives you the edited file to download. It reads the same compact text as the
MCP server, so it saves the same tokens, and your document stays in the chat.

Download `docmolde-skill.zip` from the
[latest release](https://github.com/Langendolff/docmolde/releases/latest)
(or build it with `python skill/build_skill.py`).

- **claude.ai**: turn on code execution, then upload the zip as a skill in
  Settings (Capabilities, Skills). Attach a .docx and ask for the change.
- **Other chats that run Python on uploaded files** (ChatGPT and others):
  attach the zip and the .docx and write: *"Unzip docmolde-skill.zip and
  follow docmolde/SKILL.md to edit my document: ..."*. It needs Python 3.10+
  and `lxml`, which these environments usually have. This has not been
  tested on every platform yet.

Use the MCP server when the AI runs on your computer, and the skill in the
browser.

### With any model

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
the model and ask for a corrected text.

## Limitations

- Word only. PowerPoint, spreadsheets and OpenDocument are planned.
- Tables with vertically merged cells, or a table inside a cell, are closed
  blocks.
- New footnotes, headers and footers cannot be created, only edited.
- New headings are not in the table of contents until it is updated in Word
  (F9) or LibreOffice.

## Develop

The skill lives in [skill/](skill/): `SKILL.md` (the instructions),
`scripts/`, `evals/` (test cases) and `build_skill.py`, which bundles the
package into `dist/docmolde-skill.zip`. Each release attaches the zip.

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
