"""The shape of a saved plan, as pydantic models: what the editor, the JSON
import and the store all go through. A plan that does not validate is refused
with the reason, never stored."""
from __future__ import annotations

import re

from pydantic import BaseModel, Field, field_validator, model_validator

WEEKDAYS = ("sun", "mon", "tue", "wed", "thu", "fri", "sat")
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
SPANS = ("week", "month", "days")
MAX_ITEMS = 200


def _text(v, limit: int) -> str:
    """One line of plain text: no control characters, trimmed, capped."""
    return " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", str(v or "")).split())[:limit]


class PlanItem(BaseModel):
    #: a weekday ("sun"…"sat", or a full name) for a week; a day of the month
    #: (1-31) for a month; an offset (0…span_days-1) for N days
    day: str | int
    start: str | None = None           # "HH:MM"; None = all day
    end: str | None = None             # "HH:MM"; else `minutes`
    minutes: int | None = None
    title: str
    category: str = ""
    location: str = ""
    notes: str = ""
    also_todo: bool = False

    @field_validator("title")
    @classmethod
    def _title(cls, v):
        v = _text(v, 120)
        if not v:
            raise ValueError("every item needs a title")
        return v

    @field_validator("category", "location")
    @classmethod
    def _short(cls, v):
        return _text(v, 80)

    @field_validator("notes")
    @classmethod
    def _notes(cls, v):
        return str(v or "")[:1000]

    @field_validator("start", "end")
    @classmethod
    def _time(cls, v):
        if v in (None, ""):
            return None
        v = str(v).strip()
        if len(v) == 4 and v[1] == ":":
            v = "0" + v
        if not _HHMM.match(v):
            raise ValueError("times are HH:MM, like 06:30")
        return v

    @field_validator("minutes")
    @classmethod
    def _minutes(cls, v):
        if v is not None and not 5 <= int(v) <= 24 * 60:
            raise ValueError("minutes is 5 to 1440")
        return v

    @field_validator("day")
    @classmethod
    def _day(cls, v):
        if isinstance(v, bool):
            raise ValueError("day is a weekday or a number")
        if isinstance(v, str) and not v.strip().lstrip("-").isdigit():
            w = v.strip().lower()[:3]
            if w not in WEEKDAYS:
                raise ValueError("a weekday is sun, mon, tue, wed, thu, fri or sat")
            return w
        return int(v)

    @model_validator(mode="after")
    def _ends_after_start(self):
        if self.start and self.end and self.end <= self.start:
            raise ValueError(f"{self.title}: the end must come after the start")
        return self


class SavedPlan(BaseModel):
    id: str | None = None
    name: str
    kind: str = ""
    span: str = "week"
    span_days: int | None = None
    items: list[PlanItem] = Field(default_factory=list)
    notes: str = ""
    #: how many periods one use fills, decided when the plan is made (Gil,
    #: 2026-12-01: "default just one"); a use may still say otherwise
    repeat: int = 1
    #: where a cycle starts (Gil, 2026-12-01: "every 15th of the month … each
    #: week the cycle starts sunday to sunday or tuesday to tuesday"): a
    #: weekday for a week plan (default sun), a day of the month for a month
    #: plan (default 1; a day a short month lacks falls on its last day)
    anchor: str | int | None = None

    @field_validator("repeat")
    @classmethod
    def _repeat(cls, v):
        v = int(v or 1)
        if not 1 <= v <= 52:
            raise ValueError("repeat is 1 to 52")
        return v

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        v = _text(v, 80)
        if not v:
            raise ValueError("a plan needs a name")
        return v

    @field_validator("kind")
    @classmethod
    def _kind(cls, v):
        return _text(v, 40).lower()

    @field_validator("span")
    @classmethod
    def _span(cls, v):
        v = str(v or "week").lower()
        if v not in SPANS:
            raise ValueError("span is week, month or days")
        return v

    @field_validator("items")
    @classmethod
    def _items(cls, v):
        if len(v) > MAX_ITEMS:
            raise ValueError(f"at most {MAX_ITEMS} items")
        return v

    @model_validator(mode="after")
    def _anchor_fits_the_span(self):
        if self.span == "week":
            a = str(self.anchor or "sun").strip().lower()[:3]
            if a not in WEEKDAYS:
                raise ValueError("a week plan starts on a weekday (sun … sat)")
            self.anchor = a
        elif self.span == "month":
            try:
                a = int(self.anchor or 1)
            except (TypeError, ValueError):
                raise ValueError("a month plan starts on a day of the month, 1-31") from None
            if not 1 <= a <= 31:
                raise ValueError("a month plan starts on a day of the month, 1-31")
            self.anchor = a
        else:
            self.anchor = None
        return self

    @model_validator(mode="after")
    def _days_fit_the_span(self):
        if self.span == "days" and not (self.span_days and 1 <= self.span_days <= 366):
            raise ValueError("a 'days' plan says how many days (span_days, 1-366)")
        for it in self.items:
            if self.span == "week" and not isinstance(it.day, str):
                raise ValueError(f"{it.title}: a week plan names a weekday")
            if self.span == "month" and not (isinstance(it.day, int) and 1 <= it.day <= 31):
                raise ValueError(f"{it.title}: a month plan names a day of the month, 1-31")
            if self.span == "days" and not (isinstance(it.day, int) and 0 <= it.day < self.span_days):
                raise ValueError(f"{it.title}: day is 0 to {self.span_days - 1}")
        return self
