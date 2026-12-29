import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import docxbuild  # noqa: E402


@pytest.fixture
def report(tmp_path):
    """Path of a synthetic ABNT-style report with every supported feature."""
    return str(docxbuild.make_docx(tmp_path / "report.docx", docxbuild.report_body()))


@pytest.fixture
def make(tmp_path):
    """make(body_xml) -> path of a .docx with that body."""
    counter = iter(range(1000))

    def _make(body):
        return str(docxbuild.make_docx(tmp_path / f"doc{next(counter)}.docx", body))
    return _make


@pytest.fixture
def out(tmp_path):
    return str(tmp_path / "out.docx")
