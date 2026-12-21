"""A counter's money moves with its count (Gil, 2026-12-21: "when I add or
take off one the money amount isn't updating"). The phone drew the tap itself
and changed only the counts; the money waited for the whole tab to be read
again, which fails away from the hub. Now the tap moves both, and the press's
own answer puts the hub's exact figure in."""
from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import sys

import pytest

from assistant.api import server

IOS = pathlib.Path(__file__).resolve().parents[2] / "MACalendar-iOS/MACalendar-iOS/Features/Playground"


def _cut(src: str, head: str) -> str:
    """One top-level declaration, from its first line to its closing brace."""
    at = src.index(head)
    return src[at:src.index("\n}\n", at) + 3]


def _card(client, cid):
    data = client.get("/tabs/timer/view").get_json()["data"]["counters"]["items"]
    return next(i for i in data if i["id"] == cid)


def test_the_hub_moves_the_money_and_its_answer_says_it():
    c = server.create_app().test_client()
    cid = c.post("/counters", json={"title": "Lessons", "price_per_unit": 12.5}).get_json()["id"]
    try:
        for delta, count, money in ((1, 1, 12.5), (1, 2, 25), (-1, 1, 12.5)):
            said = c.post(f"/counters/{cid}/press", json={"delta": delta}).get_json()
            assert (said["count"], said["payout"]) == (count, money)
            assert (_card(c, cid)["count"], _card(c, cid)["payout"]) == (count, money)
        assert _card(c, cid)["settings"]["price_per_unit"] == 12.5      # what the phone reckons with
    finally:
        c.delete(f"/counters/{cid}")


def test_the_phone_moves_both_and_keeps_the_answer():
    store = (IOS / "PlaygroundStore.swift").read_text()
    assert "return PlayCounter.tapped(it, by:" in store
    act = store[store.index("func act("):store.index("func settle(")]
    assert "settleCounter(" in act and act.index("settleCounter(") > act.index("api.mutate(")


@pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("swiftc"), reason="needs the Swift compiler")
def test_the_phones_reckoning(tmp_path):
    src = (IOS / "PlaygroundModels.swift").read_text()
    main = """
let card: PlayValue = .obj(["id": .str("1"), "count": .num(2), "payout": .num(25),
                            "settings": .obj(["price_per_unit": .num(12.5)])])
let up = PlayCounter.tapped(card, by: 1), down = PlayCounter.tapped(card, by: -1)
let said = PlayCounter.settled(down, answer: .obj(["count": .num(1), "payout": .num(10)]))
print(up["count"].string, up["payout"].string, down["count"].string, down["payout"].string, said["payout"].string)
"""
    f = tmp_path / "main.swift"
    f.write_text("import Foundation\n" + _cut(src, "enum PlayValue:") + _cut(src, "enum PlayCounter {") + main)
    subprocess.run(["swiftc", str(f), "-o", str(tmp_path / "t")], check=True, capture_output=True, text=True)
    out = subprocess.run([str(tmp_path / "t")], check=True, capture_output=True, text=True).stdout.split()
    assert out == ["3", "37.5", "1", "12.5", "10"], json.dumps(out)
