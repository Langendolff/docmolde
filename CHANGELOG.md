# Changelog

All notable changes are listed here. Versions follow [Semantic Versioning](https://semver.org).

## [Unreleased]

Added:
- A skill for AI chats in the browser (claude.ai, and any chat that runs
  Python on uploaded files): `docmolde-skill.zip`, with the instructions and
  docmolde's code inside, attached to each release. Build it with
  `python skill/build_skill.py`.

Fixed:
- A paragraph whose text was mostly bold or italic, in a class that is not,
  was read back as another class, so `verify` reported a formatting
  difference.
- The legend said a table's number of columns is fixed; columns can be added
  and removed since 0.2.

Planned:
- PowerPoint (.pptx), OpenDocument (.odt) and spreadsheets (.xlsx).

## [0.3.0] - 2026-12-30

Added:
- Footnote, endnote, header and footer text, in sections after the body:
  `[@note1]`, `[@endnote1]`, `[@header1]`, `[@footer1]`. A part left out
  of the edited text stays as it was. Note references show their note:
  `{#3 note @note1}`. `verify` checks these parts too.
- `--track` (and `--author`) on `apply`, `verify` and `ai`, `track=True` in
  Python and in the MCP tools: write the edits as Word tracked changes. Edited
  paragraphs are compared word by word; formatting changes, new and deleted
  rows and changed cell shading are tracked too. `verify --track` checks that
  accepting every change gives what a plain apply writes and that rejecting
  every change gives the original.

Changed:
- The syntax of the text is in English in every language: class names
  (`center-bold`, `body`, `empty`), `{shade}`, object and block labels. A
  document now gives the same text whatever `--lang` is; the language changes
  only the legend, the class descriptions and the messages. The Portuguese
  names of 0.2 (`[centro-negrito]`, `[corpo]`, `{fundo}`) are still accepted.
- A run with something docmolde does not know (a positional tab, a page
  number in a header) is kept whole as an object; before, it was dropped when
  its paragraph was rebuilt.
- `measure` counts the XML and text of headers, footers and notes too.

Fixed:
- A row added after edited rows copied the row before the edited stretch
  (often the bold header) instead of the row above it.

## [0.2.0] - 2026-12-29

Added:
- Class names describe the formatting (`center-bold`, `10pt`, `just-indent`;
  in Portuguese `centro-negrito`, `justif-recuo`) and stay the same between
  extractions. Names in the other language and the 0.1 names (`p1`, `p2`)
  still work.
- Add and remove table columns by editing every row the same way.
- The legend describes space before and after a paragraph.
- In an edited paragraph, unchanged words keep their run format (colour,
  size, font), and replaced words take the format of what they replace.
- `docmolde ai` (`docmolde ia`): edit a document from a request with Claude.
  Errors go back to the model until the text applies; warns about removed
  objects. Needs the `ai` extra (`docmolde[ai]`).
- `docmolde mcp`: an MCP server for AI assistants, with the tools `extract`,
  `replace`, `apply` and `measure`. Needs the `mcp` extra (`docmolde[mcp]`)
  and Python 3.11 or newer.

Changed:
- An unedited document comes back byte for byte identical, XML declaration
  included.

## [0.1.0] - 2026-12-29

First public version.

- `extract`, `apply`, `verify` and `measure` commands, with Portuguese names
  (`extrair`, `aplicar`, `verificar`, `medir`), and a Python API.
- Word (.docx) paragraphs grouped into classes by style and direct formatting.
- Bold, italic, superscript and subscript marks; objects `{#n}` and blocks `[#n]`.
- Editable tables: edit cells, add and delete rows, cell shading (`{shade}`).
- Unchanged paragraphs, rows and cells are copied from the original; only the
  main document part is rewritten.
- `verify` compares the formatting and text of every paragraph and table cell
  with what the text asked for.
- Legend, descriptions and messages in English and Portuguese.
