"""Safe SQL LIKE pattern builder for literal substring matching.

Callers must build queries using ``"LIKE ? " + LIKE_ESCAPE`` (with ``LIKE_ESCAPE``
as a code constant, never user input) and pass the return value of
``like_pattern`` as a bound SQL parameter.
"""
from __future__ import annotations

LIKE_ESCAPE = "ESCAPE '\\'"
MAX_TERM = 200

_MODE_WRAPPERS = {
    "contains": ("%", "%"),
    "prefix": ("", "%"),
    "suffix": ("%", ""),
    "exact": ("", ""),
}


def like_pattern(term: str, mode: str = "contains") -> str:
    """Escape a user search term for SQLite ``LIKE ? ESCAPE '\\'``.

    Escapes backslashes first, then ``%`` and ``_``, and wraps according to
    ``mode`` (``contains``, ``prefix``, ``suffix``, or ``exact``).
    """
    if not isinstance(term, str):
        raise TypeError("term must be a str")
    if "\x00" in term:
        raise ValueError("search term must not contain NUL bytes")
    if len(term) > MAX_TERM:
        raise ValueError(f"search term exceeds maximum length of {MAX_TERM}")
    if not isinstance(mode, str) or mode not in _MODE_WRAPPERS:
        raise ValueError("mode must be one of 'contains', 'prefix', 'suffix', or 'exact'")

    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    prefix, suffix = _MODE_WRAPPERS[mode]
    return f"{prefix}{escaped}{suffix}"
