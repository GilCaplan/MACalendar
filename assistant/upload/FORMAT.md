# Uploading events and to-dos as JSON

`POST /upload` with the JSON as the request body, or as a file field named
`file`. At most 1 MB and 500 items per file.

```json
{
  "version": 1,
  "events": [
    {"title": "Team lunch", "date": "2026-12-03", "start_time": "12:30", "end_time": "13:30",
     "location": "Cafe", "attendees": ["Dana", "Lee"], "reminder_minutes": 15},
    {"title": "Run", "date": "2026-12-06", "start_time": "07:00", "end_time": "08:00",
     "recurrence": "weekly", "recur_days": ["sunday", "wednesday"], "recurrence_end": "2027-01-31"}
  ],
  "todos": [
    {"title": "Buy milk", "list_name": "today", "priority": "low"},
    {"title": "Submit report", "due_date": "2026-12-10", "notes": "Two pages", "tags": ["work"]}
  ]
}
```

**Events.** Required: `title`, `date` (YYYY-MM-DD), `start_time` and `end_time`
(HH:MM, end after start). Optional: `location`, `description`, `category`,
`attendees` (a list or a comma list), `recurrence` (daily | weekly | monthly |
yearly), `recurrence_end`, `recur_days` (weekday names, weekly only),
`reminder_minutes` (0-10080), `color` (#RRGGBB), `client_token`.

**To-dos.** Required: `title`. Optional: `notes`, `list_name` (default
today), `due_date`, `priority` (none | low | medium | high), `tags` (a list),
`quantity` (1-999), `client_token`.

**Any other field is an error for that item.** Text is trimmed, control
characters are removed, and lengths are capped (titles 200 characters).

**The answer** lists every item: `created` (with its id; for a repeating event
also `instances`, how many events its series made, and `already_there`, how
many of its days were skipped as already on the calendar), `skipped` (with
the existing id and `why`), or `error` (which field and why). One bad item
never stops the others.

**Nothing already there is added again.** An event is skipped when the
calendar already has one with the same title (capitals and spacing ignored),
on the same day, at the same start time; a repeating event is checked day by
day, so only its new days are added. A to-do is skipped when an open one has
the same title, list and due date. So uploading the same file twice creates
nothing the second time, and a changed file adds only what is new.
