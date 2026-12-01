"""Item 58: a swallowed exception leaves a trace, one module at a time.

For each module listed here, an `except ...: pass` becomes
`except ...: logger.debug("<what failed>", exc_info=True)` and nothing else:
the same handlers, the same exception types, the same control flow. The
message is a constant, so no input can reach the log line.
"""
from __future__ import annotations

import ast
import collections
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

# module -> the handler types it had before the sweep (must be unchanged)
MODULES = {
    "assistant/host/supervisor.py": {"Exception": 3, "FileNotFoundError": 1, "OSError": 3,
                                     "subprocess.TimeoutExpired": 2},
    "assistant/intent/rule_parser.py": {"Exception": 10, "ValueError": 7,
                                        "(ImportError, OSError)": 1, "(TypeError, ValueError)": 2,
                                        "(ValueError, AttributeError)": 3,
                                        "(ValueError, TypeError)": 1},
    "assistant/calendar_ui/window.py": {"ValueError": 5, "OSError": 3, "queue.Empty": 2,
                                        "Exception": 8},
    "assistant/db/base.py": {"sqlite3.IntegrityError": 1, "sqlite3.OperationalError": 9},
    "assistant/llm_bus.py": {"Exception": 4, "OSError": 4},
    "assistant/checkpoint.py": {"(AttributeError, OSError)": 2, "Exception": 2, "OSError": 6,
                                "ValueError": 1},
}
# module -> how many `except ...: pass` it had (each must now be one debug call).
# thinking_panel.py is not here: main fixes its two data-losing sites itself.
SITES = {
    "assistant/host/supervisor.py": 3,     # + the console log's roll-over (2026-12-01)
    "assistant/intent/rule_parser.py": 9,
    "assistant/calendar_ui/window.py": 7,     # 9 sites, 2 of them queue.Empty (exempt)
    "assistant/db/base.py": 6,
    "assistant/llm_bus.py": 5,
    "assistant/checkpoint.py": 5,
}
# A handler for these is the normal end of a polling loop, not a failure: it stays
# `pass` (a debug line with a traceback there would fire on every empty poll).
EXPECTED_SILENT = {"queue.Empty"}


def _tree(rel):
    return ast.parse((ROOT / rel).read_text())


def _handlers(tree):
    return [n for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler)]


def _is_debug_log(stmt):
    if not (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call)):
        return False
    call = stmt.value
    f = call.func
    if not (isinstance(f, ast.Attribute) and f.attr == "debug"
            and isinstance(f.value, ast.Name) and f.value.id == "logger"):
        return False
    if len(call.args) != 1 or not (isinstance(call.args[0], ast.Constant)
                                   and isinstance(call.args[0].value, str)
                                   and call.args[0].value.strip()):
        return False
    kw = {k.arg: k.value for k in call.keywords}
    return (set(kw) == {"exc_info"} and isinstance(kw["exc_info"], ast.Constant)
            and kw["exc_info"].value is True)


@pytest.mark.parametrize("rel", sorted(MODULES))
def test_no_handler_is_only_pass(rel):
    silent = [h.lineno for h in _handlers(_tree(rel))
              if len(h.body) == 1 and isinstance(h.body[0], ast.Pass)
              and not (h.type is not None and ast.unparse(h.type) in EXPECTED_SILENT)]
    assert silent == [], f"{rel}: silent except at lines {silent}"


@pytest.mark.parametrize("rel", sorted(MODULES))
def test_handler_types_are_unchanged(rel):
    got = collections.Counter(ast.unparse(h.type) if h.type else "BARE"
                              for h in _handlers(_tree(rel)))
    assert dict(got) == MODULES[rel]


@pytest.mark.parametrize("rel", sorted(MODULES))
def test_an_expected_silent_handler_is_not_logged(rel):
    for h in _handlers(_tree(rel)):
        if h.type is not None and ast.unparse(h.type) in EXPECTED_SILENT:
            assert not any(_is_debug_log(s) for s in h.body), f"{rel}:{h.lineno}"


@pytest.mark.parametrize("rel", sorted(MODULES))
def test_the_module_has_a_logger(rel):
    tree = _tree(rel)
    ok = any(isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "logger"
                                               for t in n.targets)
             and "getLogger(__name__)" in ast.unparse(n.value)
             for n in tree.body)
    assert ok, f"{rel}: needs module-level logger = logging.getLogger(__name__)"


@pytest.mark.parametrize("rel", sorted(MODULES))
def test_every_debug_handler_is_exactly_one_debug_call(rel):
    """A handler that logs at debug does only that (behaviour unchanged)."""
    for h in _handlers(_tree(rel)):
        if any(_is_debug_log(s) for s in h.body):
            assert len(h.body) == 1, f"{rel}:{h.lineno} handler does more than log"


@pytest.mark.parametrize("rel", sorted(MODULES))
def test_debug_handlers_cover_the_former_pass_sites(rel):
    n = sum(1 for h in _handlers(_tree(rel)) if len(h.body) == 1 and _is_debug_log(h.body[0]))
    assert n >= SITES[rel], f"{rel}: {n} debug handlers, expected the {SITES[rel]} former pass sites"


@pytest.mark.parametrize("rel", sorted(MODULES))
def test_the_module_still_imports(rel):
    import importlib
    mod = rel.removesuffix(".py").replace("/", ".")
    if "calendar_ui" in mod:
        pytest.importorskip("PyQt6")
    importlib.import_module(mod)
