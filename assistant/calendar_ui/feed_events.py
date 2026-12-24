"""Which events are somebody else's, and how the day and week views treat them.

Gil, 2026-12-13, with a team calendar connected: its all-day items came in as
12a–11:59p timed events, drew as full-height green slabs, covered his own
events, and stretched the visible hours to a full 24. Two rules, here once so
the day and week views cannot drift:

- **Behind.** An event from a read-only link feed, or from someone who shared
  their calendar, sits UNDER the viewer's own and is drawn muted. The stacker's
  rule ("own on top, other people's underneath") only knew `shared`, so a link
  feed — nobody's `shared` row — was treated as the viewer's own.
- **It goes to the strip.** Every item from such a calendar is a chip in the
  all-day strip beside the holidays and deadlines, its title showing, not a
  block on the hours (Gil, 2026-12-15: "a small square with the title showing
  not tied to hour", for the team calendar). Its time is in the tooltip and
  the chips run in time order. Until then only its all-day items (the
  importers' 00:00–23:59) moved, and its timed ones still covered the grid.
  The viewer's own events stay on the hours: a day's first all-day one is a
  full block, and any further ones are chips near the top of the grid itself,
  never in the strip (`own_all_day`; Gil, 2026-12-24).
- **Unless you say it is yours.** One event of a linked calendar can be shown
  as a normal event (`on_hours`, a switch on its edit page, off by default;
  Gil, 2026-12-24): it takes its place on the hours, drawn like your own. An all-day one has no hours to go on and
  stays a chip.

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
    if event.get("shared"):
        return True
    return event.get("source") == FEED_SOURCE and (not event.get("on_hours") or is_all_day(event))


def is_all_day(event: dict) -> bool:
    return event.get("start_time") == ALL_DAY_START and event.get("end_time") in ALL_DAY_ENDS


def split_all_day(events: list[dict]) -> tuple[list[dict], list[dict]]:
    """(on the hours, chips). Every event that sits BEHIND is a chip, all-day
    ones first, then by start; your own events keep their blocks."""
    timed: list[dict] = []
    chips: list[dict] = []
    for ev in events:
        (chips if behind(ev) else timed).append(ev)
    chips.sort(key=lambda e: (not is_all_day(e), e.get("start_time") or ""))
    return timed, chips


def own_all_day(events: list[dict]) -> tuple[list[dict], list[dict]]:
    """(blocks, chips) of one day's events on the hours: the first all-day
    event keeps its block, every further one is a chip on the grid. The first is
    the one made first, so a day does not reshuffle when an event is edited."""
    days = sorted((e for e in events if is_all_day(e) and not behind(e)), key=lambda e: e.get("id") or 0)
    chips = days[1:]
    return [e for e in events if not any(e is c for c in chips)], chips


def when(event: dict) -> str:
    """"All day", or "10:00–11:00": a chip is not on the hours, so it says them."""
    if is_all_day(event) or not event.get("start_time"):
        return "All day"
    end = event.get("end_time") or ""
    return event["start_time"] + (f"–{end}" if end and end != event["start_time"] else "")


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


#: a chip on the grid is outlined, so it shows on a block of its own colour
CHIP_EDGE = "border: 1px solid rgba(255,255,255,0.55);"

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
