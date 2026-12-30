"""The skill package (skill/build_skill.py): it runs with nothing but lxml."""
import json
import os
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "skill"))
import build_skill  # noqa: E402


def run(args, cwd):
    env = dict(os.environ, PYTHONPATH="", DOCMOLDE_LANG="en")   # the bundled copy, not the installed one
    return subprocess.run([sys.executable, *args], cwd=cwd, capture_output=True, text=True, env=env)


def test_skill_zip_edits_a_document(report, tmp_path):
    z = build_skill.build(str(tmp_path / "skill.zip"))
    with zipfile.ZipFile(z) as f:
        names = f.namelist()
        f.extractall(tmp_path)
    assert "docmolde/SKILL.md" in names and "docmolde/scripts/lib/docmolde/formats/docx.py" in names
    assert not any("__pycache__" in n or n.endswith(".pyc") for n in names)
    dm = str(tmp_path / "docmolde" / "scripts" / "run_docmolde.py")
    rep = str(tmp_path / "docmolde" / "scripts" / "replace_text.py")
    assert run([dm, "extract", report, "t.txt"], tmp_path).returncode == 0
    (tmp_path / "e.json").write_text(json.dumps([{"old": "used to test docmolde.", "new": "used as a skill."}]))
    assert run([rep, "t.txt", "e.json", "e.txt"], tmp_path).returncode == 0
    r = run([dm, "verify", report, "e.txt", "out.docx", "--track"], tmp_path)
    assert r.returncode == 0 and "OK" in r.stdout, r.stdout + r.stderr
    (tmp_path / "bad.json").write_text(json.dumps([{"old": "|", "new": "x"}]))
    r = run([rep, "t.txt", "bad.json", "e3.txt"], tmp_path)
    assert r.returncode != 0 and "must occur once" in r.stderr


def test_build_is_reproducible(tmp_path):
    a = build_skill.build(str(tmp_path / "a.zip"))
    b = build_skill.build(str(tmp_path / "b.zip"))
    assert open(a, "rb").read() == open(b, "rb").read()
