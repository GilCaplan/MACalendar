"""The phone names the machines (TASKS 62): the hub by its own name, never
"your Mac" (the hub has been the PC since Q94), and itself by the name
chosen in Settings. Held without building Swift."""
from __future__ import annotations

import pathlib
import re

from tests.unit._ios_sources import ios_source

APP = pathlib.Path(__file__).resolve().parents[2] / "MACalendar-iOS" / "MACalendar-iOS"
LITERAL = re.compile(r'"(?:[^"\\\n]|\\.)*"')
#: An enum's raw value cannot interpolate; it names a SOURCE, never shown alone.
ALLOWED = {("EggWordSuggester.swift", 'mac = "your Mac"')}


def test_no_screen_calls_the_hub_a_mac():
    offenders = []
    for f in sorted(APP.rglob("*.swift")):
        for n, line in enumerate(f.read_text().splitlines(), 1):
            if line.lstrip().startswith("//") or not re.search(r"\bMac\b", line):
                continue
            if any(f.name == a and b in line for a, b in ALLOWED):
                continue
            if any(re.search(r"\bMac\b", lit) for lit in LITERAL.findall(line.split(" // ")[0])):
                offenders.append(f"{f.name}:{n}: {line.strip()}")
    assert not offenders, ("name the hub with \\(Hub.the) / \\(Hub.The), or say \"a computer\"; "
                           "never \"Mac\":\n" + "\n".join(offenders))


def test_the_hub_name_comes_from_the_hub_and_never_from_the_backup():
    src = ios_source("APIClient.swift")
    body = src[src.index("func refreshHubName"):src.index("func renameThisPhone")]
    assert "guard !onBackup" in body and 'request("/devices")' in body and '"this"' in body
    assert "Hub.remember(name)" in body


def test_names_from_outside_are_cleaned_like_the_hub_cleans_them():
    hub = ios_source("Hub.swift")
    assert "controlCharacters" in hub and "\\u{202E}" in hub and "prefix(64)" in hub


def test_the_phone_enrols_and_renames_under_its_chosen_name():
    src = ios_source("APIClient.swift")
    assert src.count("let label = Hub.phoneLabel") == 2        # enrol and pair
    assert 'mutate("/devices/\\(Self.deviceID)/rename"' in src  # queued when away
    assert "PhoneNameSection()" in ios_source("SettingsView.swift")


def test_no_screen_sends_you_to_a_menu_bar():
    """A menu bar is a Mac's: the PC hub's server sits in Linux's top bar."""
    offenders = [f"{f.name}:{n}" for f in sorted(APP.rglob("*.swift"))
                 for n, line in enumerate(f.read_text().splitlines(), 1)
                 if not line.lstrip().startswith("//")
                 and any("menu bar" in lit.lower() for lit in LITERAL.findall(line))]
    assert not offenders, offenders


def test_the_address_hint_does_not_offer_the_macs_old_default():
    """It read "Defaults to <the Mac's Tailscale address>" under the PC hub."""
    src = ios_source("SettingsView.swift")
    shown = [line for line in src.splitlines() if "defaultServerURL" in line
             and not line.lstrip().startswith("//")]
    assert not [line for line in shown if "Text(" in line or line.lstrip().startswith("+")], shown
