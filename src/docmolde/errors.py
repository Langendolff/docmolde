"""Exceptions raised by docmolde."""


class DocmoldeError(Exception):
    """Base class for every error docmolde raises."""


class TextError(DocmoldeError):
    """The edited text cannot be applied to the document.

    ``line`` is the 1-based line of the text file where the problem is, or
    ``None`` when the problem is not tied to one line.
    """

    def __init__(self, message, line=None):
        self.line = line
        self.message = message
        super().__init__(message)


class UnsupportedDocument(DocmoldeError):
    """The file is not a document docmolde can read."""
