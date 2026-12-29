# Contributing

Thanks for helping. Issues and pull requests are welcome in English or
Portuguese.

## Setup

```bash
uv sync
uv run pytest
```

Optional: install LibreOffice and/or Wordcraft to run the tests that open and
validate edited files.

## Rules

- **Never commit a real document.** Tests build their documents in code with
  [tests/docxbuild.py](tests/docxbuild.py). If a bug needs a specific
  structure, reproduce it there. If you can only reproduce it with a real file,
  describe the structure in the issue instead of attaching the file, unless it
  contains nothing personal.
- An unedited document must come back unchanged
  (`tests/test_roundtrip.py`). Any change to extraction or applying keeps that
  true.
- Every new feature comes with a test that edits a document and runs
  `docmolde.verify`.
- User-facing text (legend, descriptions, messages) goes in
  [src/docmolde/i18n.py](src/docmolde/i18n.py), in English and Portuguese.
- Changes to the text syntax update [docs/FORMAT.md](docs/FORMAT.md) and the
  changelog.

## Layout

```
src/docmolde/
  textformat.py     the text format, independent of file formats
  formats/docx.py   Word support: analysis, extraction, parsing, applying
  api.py            extract / apply / verify / measure
  cli.py            the docmolde command
  i18n.py           English and Portuguese text
tests/
  docxbuild.py      builds synthetic .docx files
```
