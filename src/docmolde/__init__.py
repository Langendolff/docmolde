"""docmolde: an AI edits the text, the document keeps its formatting.

docmolde turns a Word document into compact text that an AI (or a person) can
read and edit, then applies the edited text back onto the original document
without losing its formatting.
"""
from .api import apply, count_tokens, extract, measure, verify
from .errors import DocmoldeError, TextError, UnsupportedDocument

__version__ = "0.2.0"

__all__ = [
    "apply", "extract", "verify", "measure", "count_tokens",
    "DocmoldeError", "TextError", "UnsupportedDocument", "__version__",
]
