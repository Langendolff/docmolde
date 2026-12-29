# Changelog

All notable changes are listed here. Versions follow [Semantic Versioning](https://semver.org).

## [Unreleased]

Planned:
- Footnote, header and footer text.
- Apply edits as tracked changes.
- PowerPoint (.pptx), OpenDocument (.odt) and spreadsheets (.xlsx).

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
