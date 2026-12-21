"""A pretend computer for the GPU protocol: cards with real memory, the one model
server, games, other programs, and cards that drop off. The app's own code (router, placement, protocol, keeper, guard's floors)
runs on it untouched; only what would reach a driver or a socket is replaced.
Invented cards and models."""
from __future__ import annotations

import random

import requests

from assistant.gpu import cards as cards_mod
from assistant.gpu import guard, keeper, placement, protocol, server
from assistant.gpu.ollama import ALL_LAYERS, Ollama
from assistant.model_hosts import router

BASE = "http://base"
CMD = "llama3.1:8b"                                # the example config's command model
#: MiB of each model's file; what it takes in all is `Machine.takes`
FILES = {CMD: 4700, "embed": 280, "mid": 8300, "large": 11000, "wide": 16500, "giant": 60000}


class Reply:
    def __init__(self, code=200):
        self.status_code = code


#: a process per model
FILES_PID = {m: 100 + n for n, m in enumerate(FILES)}


class Program(Ollama):
    """The model server on the pretend computer. Its options are Ollama's own."""

    def __init__(self, pc):
        self.pc = pc

    def up(self, url):
        return not self.pc.dead

    def installed(self, url):
        return [{"name": m, "size": s * 2**20} for m, s in FILES.items()]

    def loaded(self, url):
        return [{"name": m, "size": 100, "size_vram": 100, "expires_at": f"{self.pc.used.get(m, 0):020.3f}"}
                for m in self.pc.mem]

    def describe(self, url, model):
        return {}, model

    def weights_of(self, pid, url):
        return next(m for m, p in FILES_PID.items() if p == pid)

    def free(self, url, model):
        if self.pc.mem.pop(model, None) is not None:
            self.pc.unloads.append(model)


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
        self.dead = False                              # the server does not answer
        #: model -> {device: MiB}; "used" is the order of use
        self.mem: dict[str, dict[str, int]] = {}
        self.pinned: dict[str, str | None] = {}        # the card each was told
        self.used: dict[str, float] = {}
        self.sent: list[tuple[str, dict]] = []         # generating calls answered
        self.loads: list[str] = []
        self.unloads: list[str] = []
        self.off_rate = 1.0                            # what a load takes, beside what was worked out
        monkeypatch.delenv("MACALENDAR_GPU_PASSTHROUGH", raising=False)
        monkeypatch.setenv("MACALENDAR_GPU_PLACEMENT", str(tmp_path / "gpu.json"))
        monkeypatch.setattr(placement, "_tags", {})
        monkeypatch.setattr(placement, "_ps", {})
        monkeypatch.setattr(placement, "_info", {})
        monkeypatch.setattr(placement, "_store", {"key": None, "data": None})
        monkeypatch.setattr(keeper, "_tried", {"at": 0.0})
        monkeypatch.setattr(keeper, "_load", lambda m, base: self.call(m))
        monkeypatch.setattr(placement.time, "sleep", lambda s: None)
        monkeypatch.setattr(cards_mod, "read", lambda *_a, **_k: self.cards())
        monkeypatch.setattr(cards_mod, "forget", lambda: None)
        monkeypatch.setattr(guard, "read", lambda *_a, **_k: self.reading())
        monkeypatch.setattr(server, "_one", {"ollama": Program(self)})
        monkeypatch.setattr(placement, "CACHE_S", -1)
        monkeypatch.setattr(router, "plan", lambda m, base: [(router.store.LOCAL, base, {})])

    # -- what is there
    def on(self):
        return [i for i in self.ids if i not in self.gone]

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
            computing={n: {FILES_PID[m]: w[i] for m, w in self.mem.items() if i in w} for n, i in enumerate(on)},
            games={n: [("a game", self.games[i])] for n, i in enumerate(on) if self.games.get(i, 0) >= 768})

    def floor(self, dev):
        n = self.on().index(dev)
        return guard.floor_mib(self.reading(), n, guard.Limits())

    # -- ollama
    def takes(self, model):
        ctx = placement.context_for(model)
        return int(protocol.need_mib(FILES[model] * 2**20, None, ctx) * self.off_rate)

    def load(self, model, card):
        """As ollama puts it: whole on the card it is told, else spread over all
        of them by free memory; False when that does not fit."""
        need, sees = self.takes(model), self.on()
        if card is not None:
            if card >= len(sees) or self.free(sees[card]) < need:
                return False
            self.mem[model] = {sees[card]: need}
        else:
            total = sum(self.free(i) for i in sees)
            if total < need:
                return False
            self.mem[model] = {i: need * self.free(i) // total for i in sees}
        self.pinned[model] = None if card is None else sees[card]
        self.loads.append(model)
        return True

    def post(self, url, json=None, timeout=None, headers=None):
        self.now += 1
        if self.dead:
            raise requests.ConnectionError(url)
        model, options = json["model"], json.get("options") or {}
        assert options.get("num_gpu") == ALL_LAYERS, "could use the processor"
        card = options.get("main_gpu")
        if model in self.mem and self.pinned[model] != (None if card is None else self.on()[card]):       # other load options: loaded again
            del self.mem[model]
        if model not in self.mem and not self.load(model, card):
            return Reply(500)
        self.used[model] = self.now
        self.sent.append((model, json))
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
        return set(self.mem.get(model, ()))

    def drop(self, dev):
        """A card falls off the bus: everything on it is lost, a split model too."""
        self.gone.add(dev)
        for key in [k for k, w in self.mem.items() if dev in w]:
            del self.mem[key]

    def settings(self, **change):
        data = placement.load()
        data.update(change)
        placement.save(data)
