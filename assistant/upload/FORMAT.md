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
`reminder_minutes` (0-10080), `color` (#RRGGBB), `id`.

**To-dos.** Required: `title`. Optional: `notes`, `list_name` (default
today), `due_date`, `priority` (none | low | medium | high), `tags` (a list),
`quantity` (1-999), `id`.

**Forgiving.** A file as people and other apps write it is read too: a plain list of items (each an event when it has a date and a start, else a to-do), `tasks` or `items` for the lists, other common names (`name`, `start`, `end`, `day`, `due`, `notes`, `repeat`), times like `9:30`, `9am` or `21:00:00`, a date-time in one field, no end (an hour, or `duration` minutes), no `version`, a ```json fence and curly quotes from a paste. Unknown fields are left out and named back in `ignored_fields`. Every value is then checked as strictly as above.

**Any other field is an error for that item.** Text is trimmed, control
characters are removed, and lengths are capped (titles 200 characters).

**The answer** lists every item: `created` (with its id; for a repeating event
also `instances`, how many events its series made, and `already_there`, how
many of its days were skipped as already on the calendar), `skipped` (with
the existing id and `why`), or `error` (which field and why). One bad item
never stops the others.

**Each item is an object, and uploading it again updates it.** Give an item
an `id` (any text or number you choose, kept the same in later files; also
read as `uid`, `key` or `client_token`): the same `id` is the same event or
to-do, so a file with a changed field updates it (the answer says `updated`
and names the fields in `changed`), and an unchanged one comes back `skipped`
as `unchanged`. A repeating event with an `id` updates its series (a new
`date` moves where it starts).

Without an `id`, an event is the same object as one of the same title on the
same day that an earlier upload made (the same start first), so a changed
time or place updates it rather than adding a copy; a to-do is the same as an
open one of the same title in the same list that an upload made. An event you
made in the app is never changed by a file without ids: one of the same
title, day and start is skipped as already on the calendar. Two items of one
title on one day in the same file stay two. A repeating event without an `id`
is checked day by day, so only its new days are added. Uploading the same
file twice changes nothing the second time.