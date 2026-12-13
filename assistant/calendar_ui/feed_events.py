"""Which events are somebody else's, and how the day and week views treat them.

Gil, 2026-12-13, with a team calendar connected: its all-day items came in as
12a–11:59p timed events, drew as full-height green slabs, covered his own
events, and stretched the visible hours to a full 24. Two rules, here once so
the day and week views cannot drift:

- **Behind.** An event from a read-only link feed, or from someone who shared
  their calendar, sits UNDER the viewer's own and is drawn muted. The stacker's
  rule ("own on top, other people's underneath") only knew `shared`, so a link
  feed — nobody's `shared` row — was treated as the viewer's own.
- **All-day goes to the strip.** An all-day item (the importers' convention:
  00:00–23:59) from such a feed is a chip in the all-day strip beside the
  holidays and deadlines, not a timed block. The viewer's own all-day events
  are left exactly as they were.

No Qt here, so the layout tests and the views can both import it.
"""
from __future__ import annotations

ALL_DAY_START = "00:00"
ALL_DAY_ENDS = ("23:59", "24:00")

#: `events.source` of a row from a read-only link subscription
FEED_SOURCE = "ics"


def behind(event: dict) -> bool:
    """True for an event that is not the viewer's own to arrange: a row another
    person shared, or one from a read-only link feed."""
    return bool(event.get("shared")) or event.get("source") == FEED_SOURCE


def is_all_day(event: dict) -> bool:
    return event.get("start_time") == ALL_DAY_START and event.get("end_time") in ALL_DAY_ENDS


def split_all_day(events: list[dict]) -> tuple[list[dict], list[dict]]:
    """(timed, all-day chips). Only events that sit BEHIND move to the strip;
    your own all-day events keep their block."""
    timed: list[dict] = []
    chips: list[dict] = []
    for ev in events:
        (chips if behind(ev) and is_all_day(ev) else timed).append(ev)
    return timed, chips


def muted(color: str, alpha: float = 0.55) -> str:  # MUTE_ALPHA, defined below the helpers that use it
    """`#rrggbb` as an `rgba()` the style sheet can paint translucent; anything
    else comes back unchanged rather than guessed at."""
    c = (color or "").strip()
    if len(c) == 7 and c.startswith("#"):
        try:
            r, g, b = int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)
        except ValueError:
            return color
        return f"rgba({r},{g},{b},{alpha})"
    return color


#: how much of its own colour a block behind shows through
MUTE_ALPHA = 0.55


def blend(fg: str, bg: str, alpha: float = MUTE_ALPHA) -> str:
    """`fg` painted at `alpha` over `bg`, as `#rrggbb` — the colour a muted
    block really shows. Anything that is not `#rrggbb` returns `fg`."""
    try:
        f = [int(fg[i:i + 2], 16) for i in (1, 3, 5)]
        b = [int(bg[i:i + 2], 16) for i in (1, 3, 5)]
    except (ValueError, IndexError, TypeError):
        return fg
    return "#" + "".join(f"{round(a * alpha + c * (1 - alpha)):02x}" for a, c in zip(f, b))


def ink(event: dict, color: str, on_color, dark: bool) -> str:
    """The text colour for an event's block. A block behind is TRANSLUCENT, so
    white-on-green chosen from the opaque green went faint on a light grid
    (seen in the light-theme render, 2026-12-13): the choice is made against the
    colour that is actually shown."""
    if not behind(event):
        return on_color(color)
    from assistant.calendar_ui import styles
    return on_color(blend(color, styles.D_GRAY_BG if dark else styles.GRAY_BG))


def how_it_is_shown(event: dict) -> str:
    """The tooltip's last line: why this one cannot be changed here."""
    if event.get("shared") and event.get("owner_name"):
        return f"Shared by {event['owner_name']} · view only"
    if event.get("source") == FEED_SOURCE:
        return "From a calendar link · view only"
    return "Shared · view only"
