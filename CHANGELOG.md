# Changelog

All notable changes are listed here. Versions follow [Semantic Versioning](https://semver.org).

## [Unreleased]

Planned:
- Stable class names across extractions.
- Keep run formatting (colour, size) of the unchanged parts of an edited paragraph.
- Add and remove table columns.
- Footnote, header and footer text.
- Apply edits as tracked changes.
- `docmolde ai`: edit a document from a request with Claude, retrying on errors.
- `docmolde mcp`: an MCP server for AI assistants.
- PowerPoint (.pptx), OpenDocument (.odt) and spreadsheets (.xlsx).

## [0.1.0] - unreleased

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
