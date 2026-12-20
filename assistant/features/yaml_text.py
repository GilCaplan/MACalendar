"""Editing config.yaml as TEXT, so the comments survive.

`yaml.safe_load` → mutate → `yaml.dump` is the obvious way to change one
setting, and it silently destroys every comment in the file. It did: flipping
the Coursework tab from the phone rewrote the user's config.yaml and took the
whole commentary with it — the notes explaining what each block is for, why
`jude.priority` is background, which values are safe to change. Every VALUE
survived, which is exactly why nobody noticed until the file was read again.

`config.yaml` is gitignored, so there is no copy to restore from. That makes
this a one-way loss and worth avoiding rather than detecting.

A round-trip YAML library (ruamel) would solve it and is a dependency this
project does not have and should not take for one setting. So: find the line,
change the line, leave every other byte alone.

Deliberately narrow. It edits a SCALAR at a known path in a mapping that is
already there, or appends one — which covers the settings a client is allowed
to change. It does not rewrite structure, and anything it cannot find it
reports rather than guessing.
"""

from __future__ import annotations

import re

_SCALARS = {True: "true", False: "false", None: "null"}

#: A key this module will write. Anything else — above all a key carrying a
#: newline — would be written into the file as more YAML: a code review
#: (2026-12-20) injected `update.mac_checkout`, which reaches a shell on the
#: Mac, through a SUB-key of an allowed block on `PATCH /config`.
#: One exception: a playground tab's switch is `tab:<slug>` (spec._SLUG), a
#: colon with no space after it, which YAML reads as part of the key.
_KEY_RE = re.compile(r"^(?:[A-Za-z_][A-Za-z0-9_]*|tab:[a-z][a-z0-9_]{1,31})$")


def _check_key(key) -> None:
    if not isinstance(key, str) or not _KEY_RE.match(key):
        raise ValueError(f"not a setting name: {key!r}")


def _fmt(value) -> str:
    if isinstance(value, bool) or value is None:
        return _SCALARS[value]
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value)
    # One line, always: a line break or another control character in a value
    # is a second line of YAML, the same hole as a bad key.
    if re.search(r"[\x00-\x08\x0a-\x1f\x7f\u2028\u2029\x85]", text):
        raise ValueError("a setting's value must be one line of text")
    # Quote anything that could be read back as another type, or that carries
    # a character YAML treats specially.
    if text == "" or re.search(r'[:#\[\]{}",\']|^\s|\s$', text) or text.lower() in (
            "true", "false", "null", "yes", "no", "on", "off"):
        return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return text


def set_nested(text: str, parent: str, key: str, value) -> str:
    """Set `parent: { key: value }`, preserving everything else byte for byte.

    Creates the parent block at the end of the file if it is absent, and adds
    the key to an existing block if only that is missing.
    """
    _check_key(parent)
    _check_key(key)
    lines = text.split("\n")
    parent_re = re.compile(rf"^{re.escape(parent)}\s*:\s*(#.*)?$")

    start = next((i for i, l in enumerate(lines) if parent_re.match(l)), None)
    if start is None:
        block = [f"{parent}:", f"  {key}: {_fmt(value)}"]
        while lines and not lines[-1].strip():
            lines.pop()
        return "\n".join(lines + [""] + block + [""])

    # The block runs until the next line at column 0 that is not blank and not
    # a comment — a comment after the block belongs to whatever follows it, so
    # stopping at one would insert into somebody else's documentation.
    end = len(lines)
    for i in range(start + 1, len(lines)):
        line = lines[i]
        if line.strip() and not line.startswith((" ", "\t")) and not line.lstrip().startswith("#"):
            end = i
            break

    # The block's OWN keys sit at one indentation, the first entry's; a deeper
    # line belongs to a nested block (todo: sync: mode), so neither the match
    # nor the insert may land there. Matching at any depth edited todo.sync.mode
    # for "todo.mode", and inserting at the last line's depth put a new
    # todo key inside todo.sync, where nothing reads it.
    child = next((re.match(r"^(\s*)", lines[i]).group(1) for i in range(start + 1, end)
                  if lines[i].strip() and not lines[i].lstrip().startswith("#")), "  ") or "  "
    key_re = re.compile(rf"^{re.escape(child)}{re.escape(key)}\s*:\s*(.*?)(\s+#.*)?$")
    for i in range(start + 1, end):
        m = key_re.match(lines[i])
        if m:
            _old, trailing = m.group(1), m.group(2) or ""
            lines[i] = f"{child}{key}: {_fmt(value)}{trailing}"
            return "\n".join(lines)

    # Present block, absent key: insert after the last real entry in it (its
    # nested lines included), so a trailing blank line or comment stays where
    # the author put it, at the block's own indentation.
    insert = start + 1
    for i in range(start + 1, end):
        if lines[i].strip() and not lines[i].lstrip().startswith("#"):
            insert = i + 1
    lines.insert(insert, f"{child}{key}: {_fmt(value)}")
    return "\n".join(lines)


def set_top(text: str, key: str, value) -> str:
    """Set a TOP-LEVEL scalar, preserving the rest of the file."""
    _check_key(key)
    lines = text.split("\n")
    key_re = re.compile(rf"^{re.escape(key)}\s*:\s*(.*?)(\s+#.*)?$")
    for i, line in enumerate(lines):
        m = key_re.match(line)
        if m:
            lines[i] = f"{key}: {_fmt(value)}{m.group(2) or ''}"
            return "\n".join(lines)
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines + [f"{key}: {_fmt(value)}", ""])
