"""The phone's Settings ▸ Servers & logs ▸ "Keep this app installed" (TASKS 66;
Gil: the auto-reinstall's settings on ALL devices). Held without building
Swift: the phone's choices must be ones the server accepts."""
from __future__ import annotations

import re

from assistant.host.autoreload import DAYS_RANGE, INTERVAL_RANGE
from tests.unit._ios_sources import ios_source

SRC = ios_source("ServersView.swift")


def test_the_section_reads_changes_and_starts_it_through_the_routes():
    for s in ('"/autoreload"', '"/autoreload/now"', 'method: "PATCH"', "Keep this app installed",
              '"Reinstall now"', "autoreload-enabled", "await loadReinstall()"):
        assert s in SRC, s


def test_its_choices_are_ones_the_server_accepts():
    lo, hi = (int(x) for x in re.search(r"in: (\d+)\.\.\.(\d+)\)\s*\n\s*\.accessibilityIdentifier\(\"autoreload-days\"\)",
                                         SRC).groups())
    assert (lo, hi) == DAYS_RANGE
    every = [int(x) for x in re.search(r"static let checkEvery = \[([\d, ]+)\]", SRC).group(1).split(",")]
    assert all(INTERVAL_RANGE[0] <= m <= INTERVAL_RANGE[1] for m in every) and 60 in every


def test_a_refusal_off_the_mac_says_how_to_get_it():
    assert "Only the admin can change this" in SRC and "isn't reachable; nothing was changed" in SRC
