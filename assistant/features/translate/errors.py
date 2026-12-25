"""The errors Translate raises on purpose: a sentence for the user."""


class TranslateError(Exception):
    """Why this document cannot be translated as asked, in words a person reads."""


class JobError(Exception):
    """A sentence for the user: what went wrong and what to do; `code` is what
    the route answers with."""

    def __init__(self, text: str, code: int = 400):
        super().__init__(text)
        self.code = code
