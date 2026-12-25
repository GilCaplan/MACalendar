"""The published system pages (engine, MACTranslate, MAChat, MACPhotos) describe this code."""
from __future__ import annotations

import json
import random
import re
import shutil
import subprocess

import pytest

from scripts.system_pages import PAGES, ROOT, page, to_site

NAMES = sorted(p.stem for p in PAGES.glob("*.html") if "window.SYSTEM" in p.read_text(encoding="utf-8"))


def _content(name: str) -> dict:
    text = (PAGES / f"{name}.html").read_text(encoding="utf-8")
    return json.loads(re.search(r"window\.SYSTEM = (\{.*?\n\});", text, re.S).group(1))


def _kit(name: str, part: str) -> str:
    k = next(k for k in _content(name)["kit"] if k["name"] == part)
    return " ".join([k["short"], *k["more"], *k["tech"]])


def test_the_four_systems_with_a_model_have_a_page():
    assert {"engine", "mactranslate", "machat", "macphotos"} <= set(NAMES)


@pytest.mark.parametrize("name", NAMES)
def test_every_file_it_names_is_there_and_every_picture_can_be_drawn(name):
    s = _content(name)
    for step, files in page(PAGES / f"{name}.html")["steps"].items():
        for f in files:
            assert (ROOT / f).exists(), f"{name}, {step}: {f} is gone. Correct the page and its commit."
    viewer = (PAGES / "system.js").read_text(encoding="utf-8")
    drawn = set(re.findall(r"^    (\w+): (?:f|\(\)) =>", viewer, re.M))
    for x in s["examples"]:
        steps = x.get("steps", s["steps"])
        assert {f["v"] for f in x["frames"]} <= drawn
        assert all(0 <= f["s"] < len(steps) == 6 for f in x["frames"])
    icons = {k["icon"] for k in [*s["kit"], *(k for x in s["examples"] for k in x.get("kit", []))]} | {st["icon"] for x in s["examples"] for st in [*s["steps"], *x.get("steps", [])]}
    assert all(re.search(rf"\b{i}: 'M", viewer) for i in icons), icons
    assert all(len(k) == 4 for k in [s["kit"], *(x["kit"] for x in s["examples"] if "kit" in x)]) and re.fullmatch(r"[0-9a-f]{8,}", s["commit"])


@pytest.mark.parametrize("name", NAMES)
def test_every_page_can_be_reached_from_every_other(name):
    assert f"'{name}.html'" in (PAGES / "system.js").read_text(encoding="utf-8")


def test_the_numbers_and_lists_are_the_code_s():
    from assistant.config import GpuConfig, OllamaConfig, PhotosConfig
    from assistant.engine.llmjudge import llmjudge
    from assistant.features.ask import chat, facts, settings, tools
    from assistant.features.translate import languages
    from assistant.gpu import guard, keeper
    from assistant.photos import imaging, objects
    text = {n: json.dumps(_content(n), ensure_ascii=False) for n in NAMES}
    assert f"{chat.MAX_ROUNDS} rounds at most" in text["machat"]
    assert f"fold at {facts.FOLD_AT:.0%}" in text["machat"]
    assert f"{len(tools.TOOLS)} look-ups" in text["machat"]
    asked = [v for k, v in settings.TONGUES.items() if k != "same"]
    assert f"in {len(asked)}" in _kit("machat", "Languages") and all(t in _kit("machat", "Languages") for t in asked)
    assert all(languages.name(c) in _kit("mactranslate", "Languages") for c in languages.offered())
    assert f"top {objects.VERIFY_TOP} looked at twice" in text["macphotos"]
    assert f"{PhotosConfig().k} shown" in text["macphotos"]
    kinds = _kit("macphotos", "Files").lower()
    assert all(e.strip(".") in kinds for e in imaging.EXTENSIONS if e not in (".jpeg", ".heif", ".tif"))
    limits = guard.Limits()
    assert f"{limits.margin_mib / 1024:g} GB kept free" in text["engine"]
    assert f"{limits.desktop_mib / 1024:g} GB more for the screen, {limits.game_mib_free / 1024:g} more in a game" in text["engine"]
    assert f"every {keeper.EVERY_S:g} seconds" in text["engine"]
    assert f"{GpuConfig().keep_loaded.rstrip('m')} minutes, yours to change" in text["engine"]
    assert f"{llmjudge.MAX_REENTRIES} retries at most" in text["engine"]
    assert OllamaConfig().model == "llama3.1:8b" and "Llama 3.1 8B" in text["engine"]


def test_the_other_tabs_count_as_the_code_does():
    from assistant.engine.label import train
    from assistant.features.flashcards import cardformat, fsrs
    text, viewer = json.dumps(_content("tabs"), ensure_ascii=False), (PAGES / "system.js").read_text(encoding="utf-8")
    weights = re.search(r"const W = \[(.*?)\]", viewer).group(1)
    assert tuple(float(w) for w in weights.split(",")) == fsrs.W and f"Math.min({fsrs.MAX_DAYS}," in viewer
    assert f"back in {fsrs.RELEARN_MINUTES} minutes" in text and len(cardformat.TYPES) == 7 and "Seven kinds" in text
    assert f"count {train.PERSONAL_WEIGHT} times" in text and f"Needs {train.MIN_PERSONAL_TO_JUDGE} answers" in text
    assert f"lose {train.GENERIC_TOLERANCE * 100:g} points" in text


@pytest.mark.parametrize("name", NAMES)
def test_every_word_is_in_english(name):
    """Gil, 2026-12-25: all information in English. Another language is drawn (~~~~), and written only as an
    output the reader picks; the first one offered is English."""
    s = _content(name)
    outs = s.pop("outs", [])
    assert not outs or outs[0]["name"] == "English"
    assert not re.search(r"[\u0370-\u06ff]", json.dumps([s, outs[:1]], ensure_ascii=False))


def test_the_languages_to_pick_are_the_ones_the_app_offers():
    from assistant.features.ask import settings
    from assistant.features.translate import languages
    offered = {n: {o["name"] for o in _content(n)["outs"]} for n in ("mactranslate", "machat")}
    assert offered["mactranslate"] == {languages.name(c) for c in languages.offered()}
    assert offered["machat"] == {v for k, v in settings.TONGUES.items() if k != "same"}


VIEWER = (PAGES / "levels.js").read_text(encoding="utf-8")


def _flows() -> list[dict]:
    """Every flow with its own scenes and code walk: the system's, or the example's when it has its own."""
    out = []
    for n in NAMES:
        s = _content(n)
        for x in s["examples"]:
            flow = {"page": n, "live": x.get("live") or s["live"], "walks": x.get("walks") or s["walks"], "parts": x.get("parts") or s["parts"]}
            if flow not in out:
                out.append(flow)
    return out


FLOWS = _flows()


def test_every_flow_has_a_scene_of_its_own_and_one_to_try():
    named = [x for f in FLOWS for x in f["live"]] + [x["scene"] for n in NAMES for x in _content(n)["examples"] if "scene" in x]
    assert all(len(f["live"]) == 2 for f in FLOWS) and len(named) == len(set(named))
    assert set(named) == set(re.findall(r"^    (\w+): \(\) =>", VIEWER, re.M))


@pytest.mark.parametrize("flow", FLOWS, ids=lambda f: f["live"][0])
def test_the_code_shown_is_the_code(flow):
    """`python scripts/system_pages.py --code` copies the lines again."""
    for step in [s for w in flow["walks"] for s in w["steps"]]:
        source = "\n".join(x.strip() for x in (ROOT / step["f"]).read_text(encoding="utf-8").splitlines())
        assert "\n".join(x.strip() for x in step["code"]) in source, f"{step['f']}, {step['fn']}: the lines have changed. Run scripts/system_pages.py --code"
        assert f"def {step['fn'].split('.')[-1].rstrip('()')}(" in source


@pytest.mark.parametrize("flow", FLOWS, ids=lambda f: f["live"][0])
def test_the_architecture_names_real_files_and_joins_real_parts(flow):
    p = flow["parts"]
    boxes = {b["id"]: b for r in p["rows"] for b in r["boxes"]}
    assert all((ROOT / b["f"]).exists() for b in boxes.values() if b.get("f")), [b["f"] for b in boxes.values()]
    for a, b, _, lo, hi in p["wires"]:
        assert max(boxes[a]["lo"], boxes[b]["lo"]) <= lo and hi <= min(boxes[a]["hi"], boxes[b]["hi"]), (a, b)
    for depth in (1, 2, 3):
        joined = {frozenset(w[:2]) for w in p["wires"] if w[3] <= depth <= w[4]}
        for t in p["trips"]:
            if t["lo"] <= depth <= t.get("hi", 3):
                path = [k for k in t["path"] if boxes[k]["lo"] <= depth <= boxes[k]["hi"]]
                assert all(frozenset(x) in joined for x in zip(path, path[1:])), (t["n"], depth, path)


def test_the_values_shown_between_the_steps_are_what_the_code_returns(registry_with_real_actions):
    from assistant.engine.fastrule.fastrule import FastRule
    from assistant.features.flashcards import fsrs
    from assistant.features.ranker import rank, table
    from assistant.features.translate import checks
    from assistant.gpu import protocol
    from assistant.intent.rule_parser import RULE_THRESHOLD
    walks = json.dumps([f["walks"] for f in FLOWS], ensure_ascii=False)
    one = FastRule(RULE_THRESHOLD).run("book the dentist on Monday at 4pm", None)
    two = FastRule(RULE_THRESHOLD).run("book the gym at 6 and remind me to buy milk", None)
    assert one.committed and f"committed, confidence {one.confidence:.2f}" in walks
    assert not two.committed and f"deferred, confidence {two.confidence:.2f}" in walks
    assert "a 5,000 MiB file, 1,000 to remember: 7,012 MiB" in walks and int(5000 * (1 + protocol.WORK_PART) + 1000 + protocol.WORK_MIB) == 7012
    s, d = fsrs.next_state(None, None, 0, 3)
    after = fsrs.next_state(s, d, fsrs.interval_days(s), 3)
    assert f"r = {fsrs.retrievability(fsrs.interval_days(s), s):.2f}, difficulty {after[1]:.2f}" in walks
    assert f"stability {after[0]:.1f}" in walks and f"in {fsrs.interval_days(after[0])} days" in walks
    said, bad, good = "נפגשים ב-<1>10:30</1> בחדר 4 <x2/>", "Meet at <1>10</1> in room 4 <x2/>", "Meet at <1>10:30</1> in room 4 <x2/>"
    assert checks.problems(said, bad, "en", "he") == ["numbers"] and checks.problems(said, good, "en", "he") == []
    rows = re.findall(r"\['(Phone \w)', (\d+), (\d+), (\d+)\]", (PAGES / "system.js").read_text(encoding="utf-8"))
    t = table.read("p.csv", "\n".join(["Phone,Price,Battery,Weight", *(",".join(r) for r in rows)]).encode())
    best = rank.rank(t, {"key": "Phone", "criteria": [{"column": "Price", "better": "lower", "weight": 1}, {"column": "Battery", "better": "higher", "weight": 1}]})["rows"][0]
    assert f"{best['Phone']}: {best['_score']}" in walks


def test_the_two_prompts_are_read_as_the_engine_page_shows(registry_with_real_actions, fresh_calendar, monkeypatch):
    """The complex one: three asks, the rules build two and leave the third to the model."""
    import assistant.engine as engine
    import assistant.engine.llm as llm
    monkeypatch.setattr(llm, "is_reachable", lambda cfg=None: True)      # the tests' settings refuse the call itself
    seen, commit = [], engine._commit

    def keep(state, *a, **k):
        seen.append((state.rule_confidence, [(i.text, i.slots.get("recur_until"), i.intent) for i in state.items]))
        return commit(state, *a, **k)

    monkeypatch.setattr(engine, "_commit", keep)
    scene = VIEWER[VIEWER.index("prompts: () =>"):VIEWER.index("trace: () =>")]
    said = ["".join(t for _, t in re.findall(r"\['(\w?)', '(.*?)'\]", x)) for x in re.findall(r"say: (\[\[.*?\]\])", scene)]
    simple = engine.Engine().run(said[0], source="test")
    assert simple["parse"] == "fast" and f"<b>{seen[0][0]:.2f}</b>, and 0.80 is enough" in scene
    seen.clear()
    hard = engine.Engine().run(said[1], source="test")
    assert hard["parse"] == "deep" and hard["actions"] == ["create_event", "create_todo"]
    piano, milk, gym = seen[-1][1]
    assert piano[2].title == "piano" and (piano[2].start_time, piano[2].end_time) == ("17:00", "18:00") and piano[2].recur_days == ["tuesday"]
    assert piano[1].endswith("-01-31") and milk[2].titles == ["buy milk"] and gym[0] == "cancel the gym" and gym[2] is None


def test_the_scenes_use_the_code_s_numbers():
    from assistant.engine.label import train
    from assistant.features.ask import tools
    from assistant.gpu import guard
    limits = guard.Limits()
    assert f"plays = c => c.used * 1024 >= {limits.game_mib}, reserve = (c, i) => {limits.margin_mib} + (i ? 0 : {limits.desktop_mib}) + (plays(c) ? {limits.game_mib_free} : 0)" in VIEWER
    assert f"judged = a >= {train.MIN_PERSONAL_TO_JUDGE}" in VIEWER and f"o < -{train.GENERIC_TOLERANCE * 100:g}" in VIEWER
    windows = re.search(r"windows: \(\) => \{\s*const W = (\[\[.*?\]\]);", VIEWER, re.S).group(1)
    assert len(re.findall(r"\['", windows)) == len(tools.TOOLS)
    assert not re.search(r"[\u0400-\u06ff]", VIEWER)


def test_no_page_says_only_one_computer_has_an_engine():
    s = (PAGES / "explorer.html").read_text(encoding="utf-8")
    assert not re.search(r"no parser|contains a parser|thin client", s, re.I)


def test_the_copy_for_the_website_is_a_whole_page_in_its_colours(tmp_path):
    to_site(tmp_path)
    s = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert s.startswith("<!DOCTYPE html>") and s.count("<body>") == 1 and "--bg:#0B1220" in s
    assert "prefers-color-scheme: dark" not in s[:s.index("<body>")]
    assert all((tmp_path / f"{n}.html").exists() for n in NAMES) and 'href="machat.html"' in s
    assert (tmp_path / "levels.js").exists()


def test_the_setup_scene_places_models_as_the_protocol_does():
    """Build your own setup (engine page): its place() is protocol.plan() again, so both are given the
    same 3,000 made-up computers and must say the same."""
    if not shutil.which("node"):
        pytest.skip("needs node")
    from assistant.gpu import protocol
    rnd, need, worlds = random.Random(7), {"cmd": 5837, "tr": 9011, "mid": 11366, "big": 20173}, []
    for _ in range(3000):
        mac = rnd.random() < 0.1
        cards = [{"id": f"c{i}", "name": f"Card {i}", "kind": "apple" if mac else rnd.choice(["nvidia", "nvidia", "nvidia", "amd"]), "base": mac, "display": i == 0,
                  "total": rnd.choice([rnd.randint(4, 48) * 1024, rnd.randint(4000, 50000)])} for i in range(1 if mac else rnd.randint(0, 3))]
        for c in cards:
            c["free"] = c["total"] - rnd.choice([0, 0, rnd.randint(0, c["total"] // 2)])      # already in use
        games = {"c0": "a game"} if cards and not mac and rnd.random() < 0.3 else {}
        floor = {} if mac else {c["id"]: 1024 + (1536 if c["display"] else 0) + (2048 if c["id"] in games else 0) for c in cards}
        held = []
        for n, m in enumerate(rnd.sample(list(need), rnd.randint(0, 3)) if cards else []):
            on = [rnd.choice(cards)] if rnd.random() < 0.75 or len(cards) < 2 else cards
            parts = [[c["id"], need[m] // len(on)] for c in on]
            if all(c["free"] >= p[1] for c, p in zip(on, parts)):
                held.append({"model": m, "where": on[0]["id"] if len(on) == 1 else "all", "parts": parts, "last": n})
                for c, p in zip(on, parts):
                    c["free"] -= p[1]
        if games:
            cards[0]["free"] = max(0, cards[0]["free"] - 6144)
        worlds.append({"cards": cards, "floor": floor, "games": games, "held": held, "need": need, "command": "cmd", "ask": rnd.choice(list(need))})
    js = "globalThis.window={};" + VIEWER + ";const W=JSON.parse(require('fs').readFileSync(0));console.log(JSON.stringify(W.map(w=>window.LEVELS.place(w,w.ask))))"
    theirs = json.loads(subprocess.run(["node", "-e", js], input=json.dumps(worlds), capture_output=True, text=True, check=True, timeout=60).stdout)
    seen = set()
    for w, got in zip(worlds, theirs):
        plan = protocol.plan(protocol.World(
            cards=[dict(c, free_mib=c["free"], total_mib=c["total"]) for c in w["cards"]], floor=w["floor"], games=w["games"],
            held=[protocol.Held(h["model"], h["where"], str(h["last"]), tuple(map(tuple, h["parts"]))) for h in w["held"]],
            need=need.get, command="cmd"), w["ask"])
        assert (got["where"], got["evict"]) == (plan.where, [h.model for h in plan.evict]), w
        if plan.where == "all" and plan.shares:
            assert [tuple(p) for p in got["parts"]] == list(plan.shares), w
        seen.add((plan.where if plan.where in ("all", "none") else "one", bool(plan.evict)))
    assert seen >= {("one", False), ("one", True), ("all", False), ("all", True), ("none", False)}


def test_the_setup_scene_says_what_a_setup_gives():
    """settle() and better(): with no computer only commands run, each phone by itself (DEVQA Q85), and a
    suggestion always helps and never stops something that ran."""
    if not shutil.which("node"):
        pytest.skip("needs node")
    js = "globalThis.window={};" + VIEWER + """
      const L = window.LEVELS, all = { cmd: true, tr: true, chat: true, jude: true, photo: true }, card = (gb, used = 0) => ({ name: 'Custom', gb, kind: 'nvidia', used });
      const pc = (id, ...cards) => ({ id, kind: 'pc', name: '', mem: 16, cards }), phone = (id, kind) => ({ id, kind, name: '', mem: 16, cards: [] }), states = s => Object.fromEntries(Object.entries(L.settle(s).out).map(([k, r]) => [k, r.state]));
      const alone = states({ devs: [phone(1, 'iphone'), phone(2, 'ipad')], on: all }), one = { devs: [pc(1, card(13.5, 3))], main: 1, on: { cmd: true, tr: true } }, off = states({ devs: [pc(1, card(24)), pc(2, card(12)), phone(3, 'iphone')], main: 1, on: all, off: true });
      const bad = []; let n = 0; for (let i = 0; i < 400; i++) { const gb = () => 4 + (i * 7919 + 13 * n++) % 400 / 10, s = { devs: [pc(1, ...Array.from({ length: i % 4 }, () => card(gb(), i % 3)))], main: 1, on: all }; if (i % 2) s.devs.push(pc(2, card(gb()))); const b = L.better(s); if (b) { const was = states(s), then = states(b.next); if (Object.keys(was).some(k => was[k] !== 'no' && then[k] === 'no') || JSON.stringify(was) === JSON.stringify(then) && L.settle(b.next).out.chat.m === L.settle(s).out.chat.m && L.settle(b.next).out.cmd.at === L.settle(s).out.cmd.at && L.settle(b.next).out.tr.at === L.settle(s).out.tr.at) bad.push([was, then, b.what]); } }
      console.log(JSON.stringify({ alone, off, tr: states(one).tr, more: L.better(one).what.gb, bad }))"""
    got = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True, timeout=60).stdout)
    assert got["alone"] == {"cmd": "ok", "tr": "no", "chat": "no", "jude": "no", "photo": "no"}
    assert got["off"]["cmd"] == "ok" and got["off"]["chat"] != "no" and {got["off"][k] for k in ("tr", "jude", "photo")} == {"no"}
    assert (got["tr"], got["more"]) == ("no", 3)          # 8.8 to run, 4.5 kept free, 3 in use: 16.3 GB
    assert not got["bad"], got["bad"][:3]
