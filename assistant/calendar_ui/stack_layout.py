"""Binder-style layout for overlapping events (shared by day + week views).

Events whose blocks overlap on screen form a *cluster*. Instead of splitting the
column into narrow side-by-side lanes, the cluster is drawn as a stack of cards:
each later card sits on top of the previous one, shifted right by ``step`` px so
the earlier cards' left edges stay visible like the tabs of a binder. Clicking a
card that is not on top "pops" it out (full width, raised); clicking the popped
card opens it for editing.

Two rules added 2026-09-28 (Gil, with four events overlapping at 9:00 and the
buried three reduced to slivers): each buried card steps right far enough that
its own title and time can be READ in the strip it keeps (`read_step`, capped so
the buried strips never take more than half the column — the card's text wraps
inside `strip`), and the viewer's OWN events go on top of the stack, other
people's shared ones underneath. "Other people's" is `feed_events.behind`: a
shared row OR one from a read-only link feed (2026-12-13).

How a cluster is drawn is the user's choice since 2026-12-06 (Settings ▸
Appearance ▸ Overlapping events, `ui.overlap_layout`; Gil picked C and asked for
all four): `indent` (C, the default) steps every card on top by the same small
`INDENT` and moves a buried card's name below whatever covers its start;
`stack` is the binder above; `lanes` (A) splits the width into side-by-side
lanes; `band` (B) draws an event of `BAND_MINUTES` or more that has shorter ones
on it as a narrow labelled band at the left, the short ones in lanes beside it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from assistant.calendar_ui.feed_events import behind


@dataclass
class Placed:
    event: dict
    x: int
    w: int
    top: int
    height: int
    depth: int          # 0 = bottom of the stack
    stack_size: int     # 1 = not overlapping anything
    full_x: int         # geometry to use when popped out
    full_w: int
    strip: int = 0      # visible width of a buried card (0 = the whole card shows)
    label_top: int = 0  # px from the card's top where its text starts (below a card covering it)
    band: bool = False  # drawn as a narrow band, its name written up the side


#: the layouts, in the order Settings shows them: (value, name)
MODES = (("indent", "Small, even indent"), ("stack", "Stacked over"),
         ("lanes", "Side by side"), ("band", "Long ones as a band"))
#: the step every card on top of another moves right, in `indent`
INDENT = 16
#: in `band`, an event this long with a shorter one on it becomes a band
BAND_MINUTES = 240
#: a band's width
BAND_W = 22


def _lanes(grp: list[tuple], _unused=None) -> tuple[list[int], int]:
    """Each box's lane (the first one free at its start) and how many lanes."""
    ends: list[int] = []
    lanes = []
    for _ev, top, h in grp:
        for i, end in enumerate(ends):
            if end <= top:
                ends[i] = top + h
                lanes.append(i)
                break
        else:
            ends.append(top + h)
            lanes.append(len(ends) - 1)
    return lanes, max(1, len(ends))


def stacked_layout(events: list[dict], avail_w: int, hour_height: float, min_h: int,
                   left_pad: int, right_pad: int, step: int, to_min: Callable[[str], int],
                   read_step: int = 0, buried_share: float = 0.5, mode: str = "stack") -> list[Placed]:
    if not events:
        return []

    def ev_s(ev): return to_min(ev.get("start_time", "0:00"))
    def ev_e(ev): return max(to_min(ev.get("end_time", "0:00")), ev_s(ev) + 15)

    boxes = []
    for ev in sorted(events, key=lambda e: (ev_s(e), -ev_e(e))):
        top = int(ev_s(ev) / 60 * hour_height)
        h = max(int((ev_e(ev) - ev_s(ev)) / 60 * hour_height), min_h)
        boxes.append((ev, top, h))

    # Clusters by *pixel* overlap so a 15-minute event stretched to min_h still stacks.
    clusters: list[list[tuple]] = []
    cur: list[tuple] = []
    cur_bottom = -1
    for b in boxes:
        if cur and b[1] >= cur_bottom:
            clusters.append(cur); cur = []; cur_bottom = -1
        cur.append(b)
        cur_bottom = max(cur_bottom, b[1] + b[2])
    if cur:
        clusters.append(cur)

    usable = avail_w - left_pad - right_pad
    out: list[Placed] = []
    if mode in ("lanes", "band", "indent"):
        for grp in clusters:
            out += _placed(grp, mode, usable, left_pad, hour_height)
        return out
    for grp in clusters:
        n = len(grp)
        # Other people's shared events at the bottom, the viewer's own on top;
        # time order within each (stable sort keeps the start-time order).
        grp = sorted(grp, key=lambda b: 0 if behind(b[0]) else 1)
        want = max(step, read_step)
        eff_step = want if n < 2 else max(4, min(want, int(usable * buried_share / (n - 1))))
        for depth, (ev, top, h) in enumerate(grp):
            x = left_pad + depth * eff_step if n > 1 else left_pad
            w = max(usable - depth * eff_step, 40) if n > 1 else max(usable, 40)
            strip = eff_step if n > 1 and depth < n - 1 else 0
            out.append(Placed(ev, x, w, top + 1, h - 2, depth, n, left_pad, max(usable, 40),
                              strip))
    return out


def _placed(grp: list[tuple], mode: str, usable: int, left: int, hour_height: float) -> list[Placed]:
    """One cluster in `lanes`, `band` or `indent` (see the module's note)."""
    n = len(grp)
    full_w = max(usable, 40)
    if n == 1:
        ev, top, h = grp[0]
        return [Placed(ev, left, full_w, top + 1, h - 2, 0, 1, left, full_w)]
    out: list[Placed] = []
    if mode == "indent":
        grp = sorted(grp, key=lambda b: 0 if behind(b[0]) else 1)
        for depth, (ev, top, h) in enumerate(grp):
            x = left + depth * INDENT
            # the name starts below any card drawn over this one's start
            covered = [t + hh for (_e, t, hh) in grp[depth + 1:] if t <= top + 4 and t + hh > top]
            label = min(max(covered) - top, max(h - 20, 0)) if covered else 0
            out.append(Placed(ev, x, max(usable - depth * INDENT, 40), top + 1, h - 2, depth, n, left,
                              full_w, 0, label))
        return out
    long_mins = BAND_MINUTES / 60 * hour_height
    bands = [b for b in grp if mode == "band" and b[2] >= long_mins] if mode == "band" else []
    if bands and len(bands) == n:                      # all long: nothing shorter sits on them
        bands = []
    rest = [b for b in grp if b not in bands]
    for i, (ev, top, h) in enumerate(bands):
        out.append(Placed(ev, left + i * (BAND_W + 2), BAND_W, top + 1, h - 2, i, n, left, full_w,
                          band=True))
    start = left + len(bands) * (BAND_W + 2)
    room = max(usable - (start - left), 40)
    lanes, count = _lanes(rest, None)
    w = max(room // count, 24)
    for (ev, top, h), lane in zip(rest, lanes):
        out.append(Placed(ev, start + lane * w, w - (2 if lane < count - 1 else 0), top + 1, h - 2,
                          len(bands) + lane, n, left, full_w))
    return out


def paint_band(widget, title: str, when: str, ink: str) -> None:
    """A band's name and time written up its side, inside the band (called
    from an event block's paintEvent after its background is drawn)."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter
    p = QPainter(widget)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    f = QFont(widget.font())
    f.setPixelSize(max(9, min(12, widget.width() - 10)))
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor(ink))
    p.translate(widget.width() / 2 + QFontMetrics(f).ascent() / 2 - 1, widget.height() - 6)
    p.rotate(-90)
    text = QFontMetrics(f).elidedText(f"{title} · {when}", Qt.TextElideMode.ElideRight, max(widget.height() - 12, 0))
    p.drawText(0, 0, text)
    p.end()
