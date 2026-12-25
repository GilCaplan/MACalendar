"""AST scan proving SQL under assistant/ never interpolates values.

Plain string constants, implicit concatenation, `+` of string constants, and
module-level string constants (including imported ones like `LIKE_ESCAPE`) are
accepted anywhere. Dynamic SQL (`f-string`, `%`-formatting, `.format()`, `+`
with non-constants, or constructed query variables) is allowed only at the
explicitly whitelisted `path::function` sites where every interpolated piece is
a schema identifier, static clause, or bound-parameter placeholder list.
"""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ASSISTANT_ROOT = ROOT / "assistant"
SQL_METHODS = frozenset({"execute", "executemany", "executescript"})

# Calls named `.execute` that are not sqlite3 (e.g. Action.execute(intent, cfg)).
NON_SQL_EXECUTE: dict[str, str] = {
    "assistant/engine/__init__.py::_commit": "Action.execute(item.intent, cfg), not sqlite3",
}

ALLOWED_SQL_SITES: dict[str, str] = {
    "assistant/features/translate/store.py::JobStore.__init__": (
        "walks the module constants _ADDED (whole ALTER TABLE statements) and _COLUMNS_OF (two PRAGMAs)"),
    "assistant/photos/query.py::describe": (
        "_BY_IDS is the module constant _SELECT + WHERE p.id IN ({marks}); {marks} is '?' joined per id"),
    "assistant/photos/clip.py::bursts": (
        "a constant SELECT + WHERE id IN ({marks}); {marks} is ','.join('?' * len(asked)), every id a parameter"),
    "assistant/photos/query.py::narrowed": (
        "the SELECT from compile_sql (the same constant clauses as query.search); only the "
        "LIMIT parameter is raised; every value a parameter"),
    "assistant/photos/vector_index.py::search": (
        "_BY_ROWID gets only a run of '?' placeholders (one per FAISS hit); the "
        "rowids are bound as parameters, nothing from the request is in the text"),
    "assistant/photos/query.py::search": (
        "the SELECT from compile_sql: joined only from the module-level _W_* clause constants "
        "after validation; IN lists are '?' marks counted from validated lists; every value a parameter"),
    "assistant/photos/query.py::_by_photo": (
        "template is one of the module constants _NAMES_IN / _TAGS_IN; {marks} is '?' joined per id"),
    "assistant/playground/atlas.py::query": (
        "joined only from the module-level constant dicts _GROUP / _WHERE / _VALUES, keyed by the "
        "DIMENSIONS whitelist after a membership check; every value is a ? parameter"),
    "assistant/calendar_ui/importer.py::_read_calendar_cache_db": (
        "iterates over a tuple of two static SELECT literal strings"
    ),
    "assistant/db/base.py::StoreBase.__init__": (
        "iterates stmt over static _CREATE_INDEXES DDL lines"
    ),
    "assistant/db/base.py::StoreBase._add_columns": (
        "internal caller table name and static ALTER TABLE migration tuple"
    ),
    "assistant/db/base.py::StoreBase._say_which_zone": (
        "table names from sqlite_master, columns from a literal set; the values are bound"
    ),
    "assistant/db/base.py::StoreBase._stamp_version": (
        "interpolates module-level int constant SCHEMA_VERSION"
    ),
    "assistant/db/base.py::StoreBase.row_by_client_token": (
        "table validated against _IDEMPOTENT_TABLES whitelist tuple"
    ),
    "assistant/db/base.py::StoreBase.set_client_token": (
        "table validated against _IDEMPOTENT_TABLES whitelist tuple"
    ),
    "assistant/db/base.py::StoreBase._migrate_client_tokens": (
        "table iterates over _IDEMPOTENT_TABLES whitelist tuple"
    ),
    "assistant/db/base.py::StoreBase._migrate_workouts": (
        "table and stmt iterate over static _WORKOUT_MIGRATIONS DDL tuple"
    ),
    "assistant/db/coursework.py::CourseworkMixin.update_course": (
        "set_clause built from allowed column-name whitelist"
    ),
    "assistant/db/coursework.py::CourseworkMixin.update_assignment": (
        "set_clause built from allowed column-name whitelist"
    ),
    "assistant/db/events.py::EventsMixin.find_events_at": (
        "query built from static WHERE clause literals"
    ),
    "assistant/db/events.py::EventsMixin.update_event": (
        "set_clause built from allowed column-name whitelist"
    ),
    "assistant/db/events.py::EventsMixin.update_series_range": (
        "set_clause built from the RANGE_FIELDS column whitelist"
    ),
    "assistant/db/events.py::EventsMixin.update_series": (
        "set_clause built from allowed common column-name whitelist"
    ),
    "assistant/db/links.py::LinksMixin._follow_event": (
        "set_clause built from fixed title/due_date column mapping"
    ),
    "assistant/db/sources.py::SourcesMixin.update_calendar_source": (
        "set_clause built from allowed column-name whitelist"
    ),
    "assistant/db/sources.py::SourcesMixin.save_external_event": (
        "column names from fixed fields dict and '?' placeholder count"
    ),
    "assistant/db/sources.py::SourcesMixin.delete_events_not_in": (
        "gone is fixed text and ', '.join('?' for _ in keep_external_ids)"
    ),
    "assistant/db/timers.py::TimersMixin.get_timers": (
        "where is static '' or 'WHERE archived = 0'"
    ),
    "assistant/db/timers.py::TimersMixin.update_timer": (
        "sets built from allowed column-name whitelist"
    ),
    "assistant/db/timers.py::TimersMixin.update_timer_session": (
        "sets built from allowed column-name whitelist"
    ),
    "assistant/db/timers.py::TimersMixin.get_counters": (
        "where is static '' or 'WHERE archived = 0'"
    ),
    "assistant/db/timers.py::TimersMixin.update_counter": (
        "sets built from allowed column-name whitelist"
    ),
    "assistant/db/timers.py::TimersMixin.update_counter_press": (
        "sets built from allowed column-name whitelist"
    ),
    "assistant/db/timers.py::TimersMixin.update_counter_payout": (
        "sets built from allowed column-name whitelist"
    ),
    "assistant/db/todos.py::TodosMixin.get_todos": (
        "query built from static condition literals"
    ),
    "assistant/db/todos.py::TodosMixin.update_todo": (
        "set_clause built from allowed column-name whitelist"
    ),
    "assistant/db/todos.py::TodosMixin.record_tag_suggestion": (
        "on_conflict is one of two static column-assignment strings"
    ),
    "assistant/db/todos.py::TodosMixin.update_subtask": (
        "set_clause built from allowed column-name whitelist"
    ),
    "assistant/db/verify.py::_rows": (
        "t comes from sqlite_master table listing"
    ),
    "assistant/db/workout.py::WorkoutMixin.get_workout_templates": (
        "where is static '' or \"WHERE status != 'draft'\""
    ),
    "assistant/db/workout.py::WorkoutMixin._insert_plan_items": (
        "cols and marks built from fixed _PLAN_ITEM_FIELDS tuple"
    ),
    "assistant/db/workout.py::WorkoutMixin.get_workout_plan_items": (
        "where built from static condition literals"
    ),
    "assistant/db/workout.py::WorkoutMixin.update_workout_plan_item": (
        "sets built from fixed _PLAN_ITEM_FIELDS tuple"
    ),
    "assistant/db/workout.py::WorkoutMixin.get_workout_sessions": (
        "query built from static condition and LIMIT literals"
    ),
    "assistant/db/workout.py::WorkoutMixin.update_workout_session": (
        "set_clause built from allowed column-name whitelist"
    ),
    "assistant/engine/fastrule/experiments/fast_sandbox.py::main": (
        "offline experiment script: where uses int(a.min_rank)/int(a.max_rank)"
    ),
    "assistant/features/ask/store.py::Store.chats": (
        "_ROW is the class constant column list; the limit is a ? parameter"),
    "assistant/features/ask/store.py::Store.listing": (
        "_ROW is the class constant column list; WHERE and ORDER BY are picked from fixed literals by a "
        "bool; the folder, limit and offset are ? parameters"),
    "assistant/features/ask/store.py::Store.pinned": (
        "_ROW is the class constant column list; no values"),
    "assistant/features/ask/store.py::Store.find": (
        "fixed clauses joined: one 'MATCH ?' and one 'LIKE ? ESCAPE' per word; every word, quoted for "
        "FTS5 or escaped for LIKE, is a ? parameter"),
    "assistant/features/ask/store.py::Store.titled": (
        "_ROW plus one fixed 'title LIKE ? ESCAPE' per word; every word is an escaped ? parameter"),
    "assistant/features/flashcards/store.py::FlashcardStore.__init__": (
        "table iterates over ('subjects', 'sets') literal tuple"
    ),
    "assistant/features/flashcards/store.py::FlashcardStore._next_id": (
        "table is 'subjects' or 'sets'"
    ),
    "assistant/features/flashcards/store.py::FlashcardStore.set_archived": (
        "table looked up from {'subject': 'subjects', 'set': 'sets'}"
    ),
    "assistant/features/flashcards/store.py::FlashcardStore.update_set": (
        "sets built from allowed column-name whitelist"
    ),
    "assistant/features/flashcards/store.py::FlashcardStore.study": (
        "marks is ','.join('?' * len(set_ids))"
    ),
    "assistant/intent/memory.py::CommandMemory.pending": (
        "q built from static '' or \" WHERE status='pending'\""
    ),
    "assistant/db/health.py::problems": (
        "the table and column names are changelog.FKS's and three literals; no value comes from outside"
    ),
    "assistant/sync/changelog.py::trigger": (
        "a trigger's name and body come from the callers' literals and this file's own table and column names"
    ),
    "assistant/sync/changelog.py::state": (
        "interpolates the module-level constant STATE"
    ),
    "assistant/sync/changelog.py::set_aside": (
        "the ASIDE constant"
    ),
    "assistant/sync/changelog.py::make_way": (
        "table, pk and columns from tables(conn) and the file's own index list"
    ),
    "assistant/sync/replica.py::Replica.aside": (
        "the ASIDE constant"
    ),
    "assistant/sync/replica.py::Replica.pull": (
        "the STATE constant"
    ),
    "assistant/sync/changelog.py::new_mark": (
        "a PRAGMA takes no parameter; int(n)"
    ),
    "assistant/sync/changelog.py::tables": (
        "name comes from sqlite_master table listing"
    ),
    "assistant/sync/changelog.py::columns": (
        "table comes from changelog schema table/FK identifiers"
    ),
    "assistant/sync/changelog.py::install": (
        "LOG/STATE constants and t/pk from tables(conn) sqlite_master listing"
    ),
    "assistant/sync/changelog.py::row": (
        "table and pk from tables(conn) schema identifiers"
    ),
    "assistant/sync/changelog.py::upsert": (
        "table/pk from tables(conn) and cols filtered by columns(conn, table)"
    ),
    "assistant/sync/changelog.py::renumber": (
        "table/pk from tables(conn), child/col from FKS schema map, LOG constant"
    ),
    "assistant/sync/changelog.py::free_id": (
        "table and pk from tables(conn) schema identifiers"
    ),
    "assistant/sync/hub.py::note_replica": (
        "interpolates module constant REPLICAS"
    ),
    "assistant/sync/hub.py::replicas": (
        "interpolates module constant REPLICAS"
    ),
    "assistant/sync/hub.py::wait_for_change": (
        "cl.LOG constant; seq and replica bound"
    ),
    "assistant/sync/hub.py::pull": (
        "cl.LOG constant and t from cl.tables(conn)"
    ),
    "assistant/sync/hub.py::trim": "cl.LOG constant; the age is bound",
    "assistant/sync/hub.py::apply_push": (
        "cl.STATE/cl.LOG constants, t validated in cl.tables(conn), fixed savepoint"
    ),
    "assistant/sync/hub.py::_from": (
        "interpolates module constant cl.LOG"
    ),
    "assistant/sync/replica.py::Replica.cursor": (
        "interpolates module constant cl.STATE"
    ),
    "assistant/sync/replica.py::Replica.pending": (
        "interpolates module constant cl.LOG"
    ),
    "assistant/sync/replica.py::Replica.push": (
        "interpolates module constants cl.LOG and cl.STATE"
    ),
    "assistant/sync/replica.py::Replica._apply": (
        "cl.LOG/cl.STATE constants and t/pk validated in cl.tables(conn)"
    ),
    "assistant/sync/replica.py::Replica.reconcile_plan": (
        "t from cl.tables(conn) schema listing"
    ),
    "assistant/sync/replica.py::Replica.reconcile": (
        "interpolates module constants cl.LOG and cl.STATE"
    ),
    "assistant/users/migrate.py::snapshot": (
        "t comes from sqlite_master table listing"
    ),
}


def _is_const_expr(node: ast.AST, consts: set[str]) -> bool:
    if isinstance(node, ast.Constant) and isinstance(node.value, (str, int)):
        return True
    if isinstance(node, ast.Name) and node.id in consts:
        return True
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _is_const_expr(node.left, consts) and _is_const_expr(node.right, consts)
    return False


def _collect_module_constants(root: Path) -> dict[str, set[str]]:
    """Collect module-level str/int constants per module, including imports."""
    trees: dict[str, tuple[ast.Module, str]] = {}
    local_consts: dict[str, set[str]] = {}
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(root.parent).as_posix()
        mod_name = rel[:-3].replace("/", ".")
        if mod_name.endswith(".__init__"):
            mod_name = mod_name[: -len(".__init__")]
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        trees[mod_name] = (tree, rel)
        consts: set[str] = set()
        for stmt in tree.body:
            if isinstance(stmt, ast.Assign):
                for target in stmt.targets:
                    if isinstance(target, ast.Name) and _is_const_expr(stmt.value, consts):
                        consts.add(target.id)
            elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and stmt.value:
                if _is_const_expr(stmt.value, consts):
                    consts.add(stmt.target.id)
        local_consts[mod_name] = consts

    resolved: dict[str, set[str]] = {}
    for mod_name, (tree, rel) in trees.items():
        consts = set(local_consts[mod_name])
        for stmt in tree.body:
            if isinstance(stmt, ast.ImportFrom) and stmt.module:
                src_consts = local_consts.get(stmt.module, set())
                for alias in stmt.names:
                    if alias.name in src_consts:
                        consts.add(alias.asname or alias.name)
        resolved[rel] = consts
    return resolved


def scan_source(
    source: str,
    rel_path: str,
    module_consts: set[str] | None = None,
    allowed_sites: dict[str, str] | None = None,
) -> list[tuple[str, int, str]]:
    """Return unwhitelisted non-constant `.execute`/`.executemany`/`.executescript` calls."""
    tree = ast.parse(source, filename=rel_path)
    consts = set(module_consts or ())
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if isinstance(target, ast.Name) and _is_const_expr(stmt.value, consts):
                    consts.add(target.id)
    allowed = ALLOWED_SQL_SITES if allowed_sites is None else allowed_sites
    flagged: list[tuple[str, int, str]] = []

    def walk(node: ast.AST, scope: str) -> None:
        for child in ast.iter_child_nodes(node):
            next_scope = scope
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                next_scope = child.name if not scope else f"{scope}.{child.name}"
            if (
                isinstance(child, ast.Call)
                and isinstance(child.func, ast.Attribute)
                and child.func.attr in SQL_METHODS
                and child.args
            ):
                arg0 = child.args[0]
                key = f"{rel_path}::{next_scope or '<module>'}"
                if (
                    key in NON_SQL_EXECUTE
                    and isinstance(arg0, ast.Attribute)
                    and arg0.attr == "intent"
                ):
                    walk(child, next_scope)
                    continue
                if not _is_const_expr(arg0, consts) and key not in allowed:
                    seg = ast.get_source_segment(source, arg0) or ast.dump(arg0)
                    flagged.append((key, child.lineno, seg))
            walk(child, next_scope)

    walk(tree, "")
    return flagged


def test_sql_is_parameterised() -> None:
    module_consts = _collect_module_constants(ASSISTANT_ROOT)
    flagged: list[tuple[str, int, str]] = []
    for path in sorted(ASSISTANT_ROOT.rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        flagged.extend(
            scan_source(
                path.read_text(encoding="utf-8"),
                rel,
                module_consts=module_consts.get(rel, set()),
            )
        )
    assert flagged == [], "Unwhitelisted non-constant SQL calls:\n" + "\n".join(
        f"  {key}:{ln}: {seg}" for key, ln, seg in flagged
    )


def test_planted_interpolated_value_is_flagged() -> None:
    samples = [
        'def f(cursor, x):\n    cursor.execute(f"SELECT * FROM t WHERE a = {x}")\n',
        'def f(cursor, x):\n    cursor.execute("SELECT * FROM t WHERE a = %s" % x)\n',
        'def f(cursor, x):\n    cursor.execute("SELECT * FROM t WHERE a = {}".format(x))\n',
        'def f(cursor, x):\n    cursor.execute("SELECT * FROM t WHERE a = " + x)\n',
    ]
    for src in samples:
        hits = scan_source(src, "assistant/planted.py")
        assert len(hits) == 1, f"Expected 1 flagged call for:\n{src}\ngot: {hits}"
        assert hits[0][0] == "assistant/planted.py::f"
