"""Apply exact replacements to a docmolde text.

    python replace_text.py text.txt edits.json edited.txt

edits.json is a list of {"old": "...", "new": "..."}. Each "old" must occur
exactly once in the text as it is when that replacement is applied, so a
replacement never lands in the wrong place.
"""
import json
import sys


def main(argv):
    if len(argv) != 3:
        sys.exit(__doc__)
    src, edits_path, dst = argv
    with open(src, encoding="utf-8") as f:
        text = f.read()
    with open(edits_path, encoding="utf-8") as f:
        edits = json.load(f)
    for k, e in enumerate(edits, 1):
        old, new = e.get("old"), e.get("new")
        if not isinstance(old, str) or not old or not isinstance(new, str):
            sys.exit(f"replacement {k}: needs a non-empty \"old\" and a \"new\" string")
        n = text.count(old)
        if n != 1:
            sys.exit(f"replacement {k}: \"old\" occurs {n} times; it must occur once "
                     f"(include more of the line). old = {old[:80]!r}")
        text = text.replace(old, new)
    with open(dst, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(f"{len(edits)} replacements written to {dst}")


if __name__ == "__main__":
    main(sys.argv[1:])
