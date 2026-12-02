"""An OFFLINE place name for a coordinate: the nearest town in GeoNames.

Data: GeoNames `cities1000.txt` (every place over 1,000 people or a seat of
an administrative division), `admin1CodesASCII.txt` and `countryInfo.txt`,
licensed Creative Commons Attribution 4.0 (https://www.geonames.org/,
checked 2026-12-02; DECISION.md). The installer downloads them ONCE into the
machine's photo-models folder (`MACALENDAR_PHOTO_MODELS`, default
`~/.assistant_tools/photo_models/geonames/`); this module only reads files.
No file, no place names: a photo's place is then unknown, never guessed.

Updating is running the installer again; nothing here fetches anything.
"""
from __future__ import annotations

import math
import os
import threading

import numpy as np

ATTRIBUTION = "Place names from GeoNames (geonames.org), CC BY 4.0."
#: further than this from any listed place, the place is unknown
MAX_KM = 40.0
EARTH_KM = 6371.0

_lock = threading.Lock()
_cache: dict[str, object] = {}


def models_dir() -> str:
    return os.environ.get("MACALENDAR_PHOTO_MODELS") or os.path.expanduser(
        "~/.assistant_tools/photo_models")


def data_dir() -> str:
    return os.path.join(models_dir(), "geonames")


def available() -> bool:
    return os.path.isfile(os.path.join(data_dir(), "cities1000.txt"))


def _unit(lat, lon):
    la, lo = np.radians(lat), np.radians(lon)
    return np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], axis=-1)


def _load() -> dict | None:
    with _lock:
        if "table" in _cache:
            return _cache["table"]
        base = data_dir()
        cities = os.path.join(base, "cities1000.txt")
        if not os.path.isfile(cities):
            return None
        admin1, countries = {}, {}
        try:
            with open(os.path.join(base, "admin1CodesASCII.txt"), encoding="utf-8") as f:
                for line in f:
                    cols = line.rstrip("\n").split("\t")
                    if len(cols) >= 2:
                        admin1[cols[0]] = cols[1]
        except OSError:
            pass
        try:
            with open(os.path.join(base, "countryInfo.txt"), encoding="utf-8") as f:
                for line in f:
                    if line.startswith("#"):
                        continue
                    cols = line.rstrip("\n").split("\t")
                    if len(cols) >= 5:
                        countries[cols[0]] = cols[4]
        except OSError:
            pass
        names, regions, ccs, lats, lons = [], [], [], [], []
        with open(cities, encoding="utf-8") as f:
            for line in f:
                cols = line.rstrip("\n").split("\t")
                if len(cols) < 11:
                    continue
                try:
                    lat, lon = float(cols[4]), float(cols[5])
                except ValueError:
                    continue
                names.append(cols[1])
                ccs.append(cols[8])
                regions.append(admin1.get(f"{cols[8]}.{cols[10]}", ""))
                lats.append(lat)
                lons.append(lon)
        table = {"names": names, "regions": regions, "ccs": ccs, "countries": countries,
                 "vec": _unit(np.array(lats), np.array(lons))}
        _cache["table"] = table
        return table


def reset() -> None:
    with _lock:
        _cache.clear()


def place(lat: float | None, lon: float | None) -> dict | None:
    """{place, region, country} of the nearest listed town within MAX_KM, or None."""
    if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    table = _load()
    if not table or not table["names"]:
        return None
    v = _unit(np.array(lat), np.array(lon))
    sims = table["vec"] @ v
    i = int(np.argmax(sims))
    km = EARTH_KM * math.acos(max(-1.0, min(1.0, float(sims[i]))))
    if km > MAX_KM:
        return None
    cc = table["ccs"][i]
    return {"place": table["names"][i], "region": table["regions"][i] or None,
            "country": table["countries"].get(cc) or cc or None}
