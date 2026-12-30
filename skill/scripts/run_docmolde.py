"""Run the docmolde bundled with this skill: python run_docmolde.py extract|verify|apply ...

The package is in lib/ next to this file, so nothing has to be installed
besides lxml.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))

try:
    import lxml  # noqa: F401
except ImportError:
    sys.exit("docmolde needs lxml: run  pip install lxml  and try again.")

from docmolde.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
