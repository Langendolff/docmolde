# The docmolde text format (version 1)

This is the reference for the text that `docmolde extract` writes and
`docmolde apply` reads. Its syntax is in English in every language: `--lang`
changes only the legend and the class descriptions (the `%` lines) and the
messages. The Portuguese names that docmolde 0.2 wrote (`[corpo]`,
`[centro-negrito]`, `{fundo}`, `[@nota1]`) are still accepted.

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
  have no tag. It also answers to `[body]`.
- Other classes are named after their formatting, so a name stays the same as
  long as the formatting does:
  - a class with a paragraph style starts with the style id (`Heading1`);
  - then the alignment (`center`, `just`, `right`, `left`), indents (`indent`,
    `hanging`, `margin`), `list`, the font size (`10pt`), `bold`, `italic`,
    `caps` and `empty` (only empty paragraphs); `normal` if there is none;
  - when two classes would get the same name, only what tells them apart is
    added: line spacing (`ls1.5`), space before or after in points
    (`before12`, `after3`) and the font;
  - if they are still alike, they are numbered (`normal-1`, `normal-2`).
The Portuguese names of docmolde 0.2 (`centro-negrito`, `justif-recuo`,
`vazio`, `corpo`) are accepted, and so are the names docmolde 0.1 used (`p1`,
`p2`... in order of appearance; `Heading1.2`).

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
plain text. An object can be moved anywhere in its part, including into
another paragraph, or deleted. A note reference is labelled with the note it
points to: `{#3 note @note1}`; in a note, `{#n note number}` is the number
Word shows before the note's text. It cannot be edited or duplicated. Labels such as
`{#4 link:"an example site"}` are for reading only.

## Blocks `[#n]`

Body-level items that are not paragraphs: tables, the table of contents,
section breaks, other content controls. A block can be moved or deleted.

## Headers, footers and notes `[@name]`

After the body come the other parts with text, each starting with a line
`[@name ...]`; the lines up to the next `[@...]` are that part's text, in the
same format as the body (classes, marks, objects, blocks, tables).

```
[@header1 sections 1, 2]
[Header-right] Sample report

[@footer1 sections 1, 2]
[Header-center-empty] {#8 field}

[@note1]
[FootnoteText] {#9 note number} A footnote.
```

- Names: `header1`, `footer1`… in the order the sections use them;
  `note<id>` and `endnote<id>` use the note's id in the file. The Portuguese
  names `cabecalho1`, `rodape1`, `nota1` and `notafim1` are also accepted.
  What follows the name (which sections use the header, and on which
  pages) is for reading only.
- A part whose `[@name]` line is missing stays as it was, so a text with
  only the body edits only the body. A part written with no lines keeps one
  empty paragraph.
- Objects and blocks belong to their part: one cannot move to the body or to
  another part. New parts cannot be added: to remove a note, delete its
  reference `{#n note @noteN}` from the body.
- A part's name appears once.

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
- `{shade}` at the start of a cell means the cell's shading
  differs from most cells of its row: on a row without shading, the cell takes
  the table's most used highlight colour; on a shaded row, the cell loses its
  shading.
- Rows are matched to the original by content. A row with the same cells is
  copied; an edited row is rebuilt from the original row in its place; a new
  row copies the row before it. Cells that did not change are copied.
- A row must have as many cells as a row of the original table, unless
  columns are added or removed.
- **Columns.** When most rows have a different number of cells than the
  table had, columns were added or removed. docmolde compares a row with its
  original to find where: a new column takes the width and format of the
  column to its left, and the table keeps its total width. A row with merged
  cells (such as a title row) stretches over the new columns.
- Writing `[#n table]` without rows keeps the table unchanged.

## Applying

1. Paragraphs whose class and text match an original paragraph are copied
   from the original.
2. Other paragraphs are built from their class's paragraph properties and
   dominant run properties, with the marks applied. If the class's runs had an
   explicit `w:b w:val="0"` (or italic), "not bold" is written explicitly.
   An edited paragraph is paired with the original it came from (same class,
   same stretch of the document, similar text). Its words are compared with
   the original's: unchanged words keep their run properties, replaced words
   take the properties of what they replace, and inserted words take their
   neighbours' when both agree and the class's otherwise. If that would make
   another format the paragraph's most used one, the class's is used
   throughout.
3. Objects and blocks are copied from the original wherever they are placed.
4. The final section properties stay at the end of the body.
5. A header, footer or note whose section is in the text is rebuilt the same
   way. Only `word/document.xml` and the header, footer, footnote and endnote
   files can change, and only if their content did; every other part is copied
   unchanged.

With tracked changes (`--track`), the same matching decides what is kept;
the differences are written as `w:ins`, `w:del`, `w:rPrChange` and
`w:tcPrChange` instead of being applied silently. Paragraphs are matched in
order there, so a moved paragraph is a deletion and an insertion.

An error (unknown class, part, block or object, an object moved to another
part, a row outside a table, a wrong number of cells) stops `apply` before anything is written, and names the line.
