"""The one error the Translate chain raises on purpose: a sentence for the user."""


class TranslateError(Exception):
    """Why this document cannot be translated as asked, in words a person reads."""
