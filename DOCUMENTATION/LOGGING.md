# Reading the server log

The API server (`python -m assistant.api`) narrates every command. The log is
**colour-coded by event kind** so a skim shows the flow — a command arriving,
the work in the middle, the answer going back, and any problem in red — rather
than a wall of grey. Implemented in `assistant/api/log_color.py`.

## The legend

| Colour | Band | What it is |
|---|---|---|
| **cyan** | in | a command / transcript / audio arriving (`Text command`, `Transcript:`, `Audio received`, a queued retry) |
| _(plain)_ | processing | the middle you skim past — rule/LLM/validate/execute chatter |
| **green** | out | the answer going back (`Response: … \| refresh=… \| parse=…`) |
| **magenta** | learn | the assistant learned something (vocabulary alias, whitelisted word, memory, device location) |
| **yellow** | warn | warnings, warm-up, retry-loop notices |
| **red** | error | a parse or action failure, an unknown intent, a queue error |

So one command reads as **cyan → (plain) → green**; a broken one ends **red**.
No emoji anywhere (DEVQA Q84); which device did something is the device's own
name (`assistant/device_identity.py`).

## The line format

Every line is English and says what happened, with its key values as fields:

    2026-11-28 22:00:28,731  INFO      assistant.http — GET /devices answered 200 in 3 ms (from 127.0.0.1)
    <date time,ms>           <LEVEL>   <logger>       — <what happened, in words>

- **One line per HTTP request**, from `assistant/api/access_log.py`, replacing
  werkzeug's Apache-style line (`127.0.0.1 - - [28/Nov/2026 …] "GET …" 200 -`),
  which read as a foreign language. The path is the route only, never the
  query string, with control characters escaped so a URL cannot forge a line.
- **The level matches what happened:** a 5xx is ERROR, a 4xx WARNING, anything
  that changes something INFO. A read that worked is DEBUG, so an open window
  refreshing its tabs stays out of the log (on 2026-12-21 those were 95 of
  every 100 lines); a read slower than a second (`access_log.SLOW_MS`) is INFO.
- **A calendar sync says what changed, in words:** `Linked calendars: 2 new,
  1 changed, 1 removed`. One that found nothing new is DEBUG
  (`calendar_sync/scheduler.said`, also what the screens show).
- **Never interpolate a raw request value** (a body, a query string, a
  transcript fragment beyond what the line is about) into a log message.

## Filtering

Settings ▸ Server and the menu-bar app's "Servers & logs" show the log with two
filters: the level (info and above, warnings and errors, errors only,
everything) and the requests (all, none, or one method). They are
`GET /servers/logs?level=…&requests=…`, whose values come from fixed lists
(`host/logs.LEVELS`, `REQUEST_FILTERS`); anything else is a 400.

## When colour is on

Only when a human is watching: stderr must be a TTY and `NO_COLOR` unset. A log
redirected to a file, or CI, stays plain text — so `Launch Calendar.command`'s
terminal is coloured, but `... > server.log` is not. Set `NO_COLOR=1` to force
plain even in a terminal.
