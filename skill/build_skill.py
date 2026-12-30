"""Build dist/docmolde-skill.zip: the skill with docmolde's code inside.

    uv run python skill/build_skill.py

The zip holds one folder, docmolde/, ready to upload as a skill in claude.ai
or to hand to any AI chat that runs code:

    docmolde/
        SKILL.md                  instructions for the AI
        LICENSE
        references/FORMAT.md      full text format specification
        scripts/run_docmolde.py   runs the bundled docmolde
        scripts/replace_text.py   exact replacements in a docmolde text
        scripts/lib/docmolde/     the package (pure Python; needs lxml)
"""
import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(ROOT, "skill")
PACKAGE = os.path.join(ROOT, "src", "docmolde")
DATE = (2026, 1, 1, 0, 0, 0)        # same bytes on every build of the same files


def version():
    with open(os.path.join(PACKAGE, "__init__.py"), encoding="utf-8") as f:
        return re.search(r'__version__ = "([^"]+)"', f.read()).group(1)


def files():
    """(path inside the zip, path on disk)"""
    yield "docmolde/SKILL.md", os.path.join(SKILL, "SKILL.md")
    yield "docmolde/LICENSE", os.path.join(ROOT, "LICENSE")
    yield "docmolde/references/FORMAT.md", os.path.join(ROOT, "docs", "FORMAT.md")
    for name in ("run_docmolde.py", "replace_text.py"):
        yield f"docmolde/scripts/{name}", os.path.join(SKILL, "scripts", name)
    for base, dirs, names in os.walk(PACKAGE):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for name in sorted(names):
            if name.endswith(".py"):
                rel = os.path.relpath(os.path.join(base, name), PACKAGE).replace(os.sep, "/")
                yield f"docmolde/scripts/lib/docmolde/{rel}", os.path.join(base, name)


def build(out=None):
    out = out or os.path.join(ROOT, "dist", "docmolde-skill.zip")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for arc, path in files():
            with open(path, "rb") as f:
                data = f.read()
            if arc == "docmolde/SKILL.md":   # note the version the code comes from
                data = data.replace(b"\n# docmolde: edit a .docx",
                                    f"\n<!-- docmolde {version()} -->\n# docmolde: edit a .docx".encode(), 1)
            info = zipfile.ZipInfo(arc, date_time=DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, data)
    return out


if __name__ == "__main__":
    print(build(sys.argv[1] if len(sys.argv) > 1 else None))
