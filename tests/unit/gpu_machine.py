"""A pretend computer for the GPU protocol: cards with real memory, an ollama
that sees them all and one per card, games, other programs, and cards that drop
off. The app's own code (router, placement, protocol, keeper, guard's floors)
runs on it untouched; only what would reach a driver or a socket is replaced.
Invented cards and models."""
from __future__ import annotations

import random

import requests

from assistant.gpu import cards as cards_mod
from assistant.gpu import guard, keeper, placement, protocol, servers
from assistant.model_hosts import router

BASE, SPREAD = "http://base", "http://spread"
CMD = "llama3.1:8b"                                # the example config's command model
#: MiB of each model's file; what it takes in all is `Machine.takes`
FILES = {CMD: 4700, "embed": 280, "mid": 8300, "large": 11000, "wide": 16500, "giant": 60000}


class Reply:
    def __init__(self, code=200):
        self.status_code = code


class Machine:
    def __init__(self, monkeypatch, tmp_path, *, totals=(16300, 16300), screen=1, seed=0):
        self.rnd = random.Random(seed)
        self.now = 1_000_000.0
        self.total = {f"GPU-{chr(97 + i) * 4}": t for i, t in enumerate(totals)}
        self.ids = list(self.total)
        self.screen = self.ids[screen] if screen is not None and screen < len(self.ids) else None
        self.gone: set[str] = set()
        self.games: dict[str, int] = {}
        self.other: dict[str, int] = {}
        self.dead: set[str] = set()                    # servers that do not answer
        #: (url, model) -> {device: MiB}; "used" is the order of use
        self.mem: dict[tuple[str, str], dict[str, int]] = {}
        self.used: dict[tuple[str, str], float] = {}
        self.sent: list[tuple[str, str, dict]] = []    # generating calls answered
        self.loads: list[tuple[str, str]] = []
        self.unloads: list[tuple[str, str]] = []
        self.off_rate = 1.0                            # what a load takes, beside what was worked out
        monkeypatch.delenv("MACALENDAR_GPU_PASSTHROUGH", raising=False)
        monkeypatch.setenv("MACALENDAR_GPU_PLACEMENT", str(tmp_path / "gpu.json"))
        monkeypatch.setattr(placement, "_tags", {})
        monkeypatch.setattr(placement, "_ps", {})
        monkeypatch.setattr(placement, "_info", {})
        monkeypatch.setattr(placement, "_store", {"key": None, "data": None})
        monkeypatch.setattr(keeper, "_tried", {"at": 0.0, "moved": 0.0})
        monkeypatch.setattr(keeper, "_load", lambda m, base: self.call(m))
        monkeypatch.setattr(placement.time, "sleep", lambda s: None)
        monkeypatch.setattr(cards_mod, "read", lambda *_a, **_k: self.cards())
        monkeypatch.setattr(cards_mod, "forget", lambda: None)
        monkeypatch.setattr(guard, "read", lambda *_a, **_k: self.reading())
        monkeypatch.setattr(servers, "urls", self.urls)
        monkeypatch.setattr(servers, "up", lambda url, max_age=0: self.answers(url))
        monkeypatch.setattr(servers, "mark_down", lambda url: None)
        monkeypatch.setattr(servers, "ensure", lambda card, url, cfg=None: self.answers(url))
        monkeypatch.setattr(servers, "loaded", self.loaded)
        monkeypatch.setattr(servers, "unload", lambda url, m, lanes=None: self.unload(url, m))
        monkeypatch.setattr(placement, "sizes", lambda *_a: {m: s * 2**20 for m, s in FILES.items()})
        monkeypatch.setattr(placement, "holding", lambda url: {m for u, m in self.mem if u == url})
        monkeypatch.setattr(router, "plan", lambda m, base: [(router.store.LOCAL, base, {})])

    # -- what is there
    def url(self, dev):
        return f"http://{dev}"

    def urls(self, cards, cfg=None):
        out = {c["id"]: self.url(c["id"]) for c in cards}
        return {**out, servers.SPLIT: SPREAD} if servers.split_card(cards) else out

    def on(self):
        return [i for i in self.ids if i not in self.gone]

    def answers(self, url):
        return url not in self.dead and (url in (BASE, SPREAD) or url[7:] in self.on())

    def used_on(self, dev):
        return (400 + self.games.get(dev, 0) + self.other.get(dev, 0)
                + sum(where.get(dev, 0) for where in self.mem.values()))

    def free(self, dev):
        return max(0, self.total[dev] - self.used_on(dev))

    def cards(self):
        return [{"id": i, "index": n, "kind": "nvidia", "name": f"Card {i[-1].upper()}", "usable": True,
                 "display": i == self.screen, "total_mib": self.total[i], "free_mib": self.free(i),
                 "backend": "cuda"} for n, i in enumerate(self.on())]

    def reading(self):
        on = self.on()
        return guard.Reading(
            cards={n: guard.Card(index=n, total=self.total[i], free=self.free(i)) for n, i in enumerate(on)},
            display={n for n, i in enumerate(on) if i == self.screen},
            games={n: [("a game", self.games[i])] for n, i in enumerate(on) if self.games.get(i, 0) >= 768})

    def floor(self, dev):
        n = self.on().index(dev)
        return guard.floor_mib(self.reading(), n, guard.Limits())

    # -- ollama
    def takes(self, model):
        ctx = placement.context_for(model)
        return int(protocol.need_mib(FILES[model] * 2**20, None, ctx) * self.off_rate)

    def loaded(self, url):
        if not self.answers(url):
            return []
        return [{"name": m, "size": 100, "size_vram": 100, "expires_at": f"{self.used[(u, m)]:020.3f}"}
                for u, m in self.mem if u == url]

    def unload(self, url, model):
        if self.mem.pop((url, model), None) is not None:
            self.unloads.append((url, model))

    def load(self, url, model):
        """As ollama puts it: on one card when one holds it, whatever that leaves,
        else over all of them by free memory (the spreading one always does);
        False when even that does not fit."""
        need = self.takes(model)
        sees = self.on() if url in (BASE, SPREAD) else [url[7:]]
        best = max(sees, key=self.free, default=None)
        if best is None:
            return False
        if self.free(best) >= need and url != SPREAD:
            self.mem[(url, model)] = {best: need}
        else:
            total = sum(self.free(i) for i in sees)
            if len(sees) < 2 or total < need:
                return False
            self.mem[(url, model)] = {i: need * self.free(i) // total for i in sees}
        self.loads.append((url, model))
        return True

    def post(self, url, json=None, timeout=None, headers=None):
        self.now += 1
        base = next(u for u in (BASE, SPREAD, *(self.url(i) for i in self.ids)) if url.startswith(u + "/"))
        if not self.answers(base):
            raise requests.ConnectionError(base)
        model = json["model"]
        if (base, model) not in self.mem:
            assert (json.get("options") or {}).get("num_gpu") == placement.ALL_LAYERS, "could use the processor"
            if not self.load(base, model):
                return Reply(500)
        self.used[(base, model)] = self.now
        self.sent.append((base, model, json))
        return Reply()

    # -- what a person or the app does
    def call(self, model):
        """None when it was answered, else why not."""
        from assistant.exceptions import GpuUnavailableError
        try:
            got = router.post("/api/chat", {"model": model, "messages": []}, 60, BASE, session=self)
        except GpuUnavailableError as e:
            return str(e)
        return None if got.status_code == 200 else f"status {got.status_code}"

    def keep(self):
        self.now += keeper.RETRY_S + 1
        real = keeper.time.time
        did = keeper.step(BASE, now=self.now)
        assert keeper.time.time is real
        return did

    def where(self, model):
        got = [w for (_u, m), w in self.mem.items() if m == model]
        assert len(got) <= 1, f"{model} is loaded twice: {self.mem}"
        return set(got[0]) if got else set()

    def drop(self, dev):
        """A card falls off the bus: everything on it is lost, a split model too."""
        self.gone.add(dev)
        for key in [k for k, w in self.mem.items() if dev in w]:
            del self.mem[key]

    def settings(self, **change):
        data = placement.load()
        data.update(change)
        placement.save(data)
