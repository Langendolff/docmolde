---
name: docmolde
description: Edit, revise, fill in or translate an existing Word document (.docx) while keeping its formatting exactly, by turning it into compact text with docmolde, editing that text and applying it back onto the original file. Use this whenever the user uploads or points to a .docx and wants its content changed, such as rewriting paragraphs, fixing errors, updating a report, filling a template (ABNT, university or company models), editing tables, headers, footers or footnotes, or getting the edits as tracked changes to review in Word, even if they never mention docmolde. Not for creating a document from nothing with no file to start from.
---

# docmolde: edit a .docx and keep its formatting

docmolde turns a Word document into a short text, one line per paragraph,
where each line carries its formatting class. You edit that text like any
text; docmolde applies it back onto the original file, so everything you did
not touch (styles, margins, pictures, numbering, fonts) comes out as it was,
and what you wrote takes the formatting of its class. The text is 10 to 20
times smaller than the document's XML, so even long documents fit easily.

The code is bundled in this skill: it needs Python 3.10+ and `lxml`, nothing
else, and no internet.

## Workflow

Below, `DM` means `python <this skill's folder>/scripts/run_docmolde.py` and
`REPLACE` means `python <this skill's folder>/scripts/replace_text.py`.

1. **Extract** the document to text:
   ```bash
   DM extract input.docx text.txt
   ```
   Read `text.txt` whole. The `%` lines at the top explain the format and
   list every paragraph class with its formatting and an example; that
   legend is what tells you which class to use for new paragraphs.

2. **Edit** the text. Change only what the user asked for and copy every
   other line exactly as it is, because docmolde compares lines with the
   original to decide what to keep.
   - For a few changes, write the replacements to a JSON file and apply
     them; each `old` must occur exactly once in the text (take more of the
     line if needed). This avoids rewriting the whole text:
     ```bash
     REPLACE text.txt edits.json edited.txt
     ```
     where `edits.json` is `[{"old": "...", "new": "..."}, ...]`.
   - For large rewrites, write the whole edited text to `edited.txt`.

3. **Apply and verify** onto the original, writing a new file:
   ```bash
   DM verify input.docx edited.txt output.docx
   ```
   It prints `OK` when the result matches the text. If it prints an error,
   the message names the line and the problem (an unknown class, a table
   row with the wrong number of cells, an object that does not exist): fix
   that line and run it again. Never write over the user's original file.

4. **Deliver** `output.docx` to the user (in claude.ai, save it under
   `/mnt/user-data/outputs/`) and say in a sentence or two what changed.
   If you removed a picture, table or note, say so.

**Tracked changes.** When the user wants to review the edits in Word
("track changes", "mark what you changed", "so I can accept or reject"),
add `--track --author "Claude"` to the verify command. Edited paragraphs are
then compared word by word, and new, deleted and moved paragraphs and table
rows are marked; `verify --track` checks that accepting every change gives
the edited document and that rejecting every change gives the original.

**Language.** `--lang pt` or `--lang en` (before the command:
`DM --lang pt extract ...`) only changes the legend and messages. The syntax
is the same either way.

## The text format in short

```
[center-bold] FEDERAL UNIVERSITY OF EXAMPLE
[empty x3]
[Heading1] {#2 bookmark}1 INTRODUCTION
A body paragraph has no tag. It cites a source{#3 note @note1}.
Water is H~2~O and 10^3^ is a thousand; **bold** and *italic* words.
[#3 table]
| Task | Jan | Feb |
| Write | {shade} |  |

[@header1 sections 1, 2]
[Header-right] Sample report

[@note1]
[FootnoteText] {#9 note number} The footnote's text.
```

- **`[class]`** at the start of a line is the paragraph's formatting class.
  Use only classes listed in the legend, and pick the one whose description
  fits (a new heading takes the class of the other headings). The most used
  class, the body, has no tag.
- **Marks** `**bold**`, `*italic*`, `^superscript^`, `~subscript~`, `\n`
  (line break) are relative to the class: in a bold class, `**x**` means
  *not* bold.
- **`{#n ...}`** is an object (picture, footnote reference, field, link,
  bookmark) and **`[#n ...]`** a block (table of contents, section break,
  locked table). Keep them; move or delete one only when the request calls
  for it, and never invent a number. The words after the number are only a
  label.
- **Tables**: after `[#n table]`, one `| cell | cell |` line per row. Rows can
  be edited, added or deleted; every row keeps the same number of cells
  (change every row the same way to add or remove a column). In a cell, `\p`
  starts a new paragraph, `\|` is a literal bar and `{shade}` shades the cell.
- **`[@name]`** starts a header, footer or note; the lines up to the next
  `[@...]` are its text. Keep these lines. A section you leave out of the
  edited text stays as it was, so you can drop sections you do not change.
- Escape `\ * ^ ~ { |` with a backslash in text; a body paragraph that
  starts with `[` is written `\[`.

## If something goes wrong

- `No module named 'lxml'`: run `pip install lxml` (it is usually already
  installed).
- A class name in the error ("unknown class [X]") lists the valid ones:
  choose from that list.
- New footnotes, headers or footers cannot be created; edit the existing
  ones, or put the text in the body.
- docmolde handles Word files (.docx, .docm, .dotx). For an old `.doc` or an
  `.odt`, convert it to .docx first (for example with LibreOffice:
  `soffice --headless --convert-to docx file.doc`), if that tool is there.

The full specification is in `references/FORMAT.md`; read it only for an
unusual case (merged tables, tracked changes details, class naming).
