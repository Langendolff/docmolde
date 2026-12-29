# The docmolde text format (version 1)

This is the reference for the text that `docmolde extract` writes and
`docmolde apply` reads. It is the same in every language: `--lang` changes
only the legend, class descriptions and labels, never the syntax, and text
written in one language applies with either setting.

## Lines

The text is UTF-8, one item per line. Blank lines and lines starting with `%`
are ignored. The extractor writes a legend in `%` lines at the top.

| Line | Meaning |
|---|---|
| `text` | a paragraph of the body class |
| `[name] text` | a paragraph of class `name` |
| `[name]` | an empty paragraph of class `name` |
| `[name xN]` | N empty paragraphs of class `name` |
| `[#n ...]` | block number `n`; everything after the number is a label and is ignored |
| `\| a \| b \|` | a table row; it belongs to the table block on the lines above it |

## Classes

A class groups paragraphs with the same paragraph properties (`w:pPr`, minus
section properties and tracked changes), the same dominant run properties
(`w:rPr` of the run with the most characters, minus bold, italic, vertical
alignment and language) and the same base bold and italic.

- The class with the most characters is the **body** class. Its paragraphs
  have no tag. It also answers to `[body]` and `[corpo]`.
- A class whose paragraphs use a paragraph style is named after the style id
  (`Heading1`; `Heading1.2` for a second class with the same style).
- Other classes are named `p1`, `p2`... in order of appearance.

Names depend on the document and can change between extractions. Use the names
from the legend of the text you are editing.

## Inline marks

| Write | Meaning |
|---|---|
| `**...**` | toggle bold |
| `*...*` | toggle italic |
| `^...^` | superscript |
| `~...~` | subscript |
| `\n` | line break |
| `\t` | tab |
| `\x` | the character `x` literally (for `\ * ^ ~ { \|`) |
| `{#n}` or `{#n label}` | object number `n` |

Bold and italic are **relative to the class**: in a class whose text is bold,
`**x**` makes `x` not bold. A body paragraph whose text starts with `[` is
written `\[`.

## Objects `{#n}`

Pictures, footnote and endnote references, fields (page numbers,
cross-references), hyperlinks, equations, content controls, tracked changes,
table-of-contents bookmarks and anything else inside a paragraph that is not
plain text. An object can be moved anywhere, including into another
paragraph, or deleted. It cannot be edited or duplicated. Labels such as
`{#4 link:"an example site"}` are for reading only.

## Blocks `[#n]`

Body-level items that are not paragraphs: tables, the table of contents,
section breaks, other content controls. A block can be moved or deleted.

## Tables

A table without vertically merged cells and without nested tables is written
as `[#n table]` followed by one line per row:

```
[#3 table]
| Task | Jan | Feb |
| Write | {shade} |  |
```

- Cells are separated by `|`. Leading and trailing spaces in a cell are
  ignored. A horizontally merged cell is one cell.
- In a cell, `\p` separates paragraphs and `\|` is a literal bar. Marks work
  as in paragraphs, relative to the formatting of the cell's own paragraph.
- `{shade}` (or `{fundo}`) at the start of a cell means the cell's shading
  differs from most cells of its row: on a row without shading, the cell takes
  the table's most used highlight colour; on a shaded row, the cell loses its
  shading.
- Rows are matched to the original by content. A row with the same cells is
  copied; an edited row is rebuilt from the original row in its place; a new
  row copies the row before it. Cells that did not change are copied.
- A row must have as many cells as a row of the original table.
- Writing `[#n table]` without rows keeps the table unchanged.

## Applying

1. Paragraphs whose class and text match an original paragraph are copied
   from the original.
2. Other paragraphs are built from their class's paragraph properties and
   dominant run properties, with the marks applied. If the class's runs had an
   explicit `w:b w:val="0"` (or italic), "not bold" is written explicitly.
3. Objects and blocks are copied from the original wherever they are placed.
4. The final section properties stay at the end of the body.
5. Only `word/document.xml` changes; every other part is copied unchanged.

An error (unknown class, block or object, a row outside a table, a wrong
number of cells) stops `apply` before anything is written, and names the line.
