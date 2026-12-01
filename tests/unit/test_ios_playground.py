"""Playground tabs on the phone (T9c), mirroring the Mac's renderer. CI has
no Xcode: this reads the Swift; the Mac runner builds it."""
from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2] / "MACalendar-iOS"
IOS = ROOT / "MACalendar-iOS"
PG = IOS / "Features/Playground"


def _src(name: str) -> str:
    return (PG / name).read_text(encoding="utf-8")


def test_one_registry_names_every_block_the_schema_has():
    from assistant.playground import spec
    named = {m.model_fields["type"].annotation.__args__[0] for m in
             (spec.Heading, spec.Text, spec.ListBlock, spec.Form, spec.Button, spec.Stat)}
    src = _src("PlaygroundBlocks.swift")
    assert named <= set(re.findall(r'"(\w+)": \{ AnyView', src)), "a block the phone cannot draw"
    assert "registry[ctx.block[\"type\"].string]" in src and "can't show" in src, "unknown = a note"


def test_the_actions_are_the_macs_five_fixed_routes():
    src = _src("PlaygroundModels.swift")
    for route in ('"/tabs/\\(t)/rows"', '"/tabs/\\(t)/rows/\\(r)"', '"/todos"', '"/todos/\\(r)/toggle"'):
        assert route in src, route
    for action in ("rows.add", "rows.update", "rows.delete", "todo.create", "todo.toggle"):
        assert f'"{action}"' in src
    assert "default: return nil" in src, "anything else is refused"


def test_untrusted_text_is_never_markdown():
    for name in ("PlaygroundBlocks.swift", "PlaygroundTabView.swift"):
        src = _src(name)
        # every Text built from a description or a record is verbatim
        assert not re.search(r'\bText\((ctx|item|tab|block|field)', src), name
        assert "Text(verbatim:" in src


def test_it_draws_offline_from_its_own_copy_and_queues_writes():
    src = _src("PlaygroundStore.swift")
    assert 'featureFolder("playground")' in src and "view-\\(name).json" in src
    assert "api.mutate(" in src, "a write while the Mac is away waits in the queue"
    assert "applyLocally" in src, "shown at once, before the Mac answers"
    assert '"/tabs"' in src and "/view" in src


def test_custom_tabs_follow_the_built_ins_and_the_router_knows_them():
    shell = (IOS / "Views/ContentView.swift").read_text(encoding="utf-8")
    assert "visibility.visible + playground.features" in shell
    assert "PlaygroundStore.shared.refresh(api: api)" in shell
    reg = (IOS / "Features/FeatureRegistry.swift").read_text(encoding="utf-8")
    assert "PlaygroundStore.shared.has(name)" in reg and "func bounceOffMissing()" in reg
    assert "1000 + t.order" in _src("PlaygroundStore.swift")


def test_the_files_are_in_the_project():
    proj = (ROOT / "MACalendar-iOS.xcodeproj/project.pbxproj").read_text(encoding="utf-8")
    for name in ("PlaygroundModels.swift", "PlaygroundStore.swift", "PlaygroundBlocks.swift",
                 "PlaygroundTabView.swift"):
        assert name in proj, name
