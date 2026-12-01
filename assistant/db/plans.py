"""Saved plans and their applications: the store half (local plan T17).
Every plan in and out goes through `plans.model.SavedPlan`."""
from __future__ import annotations

import json
import time
import uuid


class PlansMixin:
    def plans(self) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM saved_plans ORDER BY name COLLATE NOCASE").fetchall()
        return [p for p in (self._plan_out(dict(r)) for r in rows) if p]

    def plan(self, plan_id: str) -> dict | None:
        with self._conn() as conn:
            r = conn.execute("SELECT * FROM saved_plans WHERE id = ?", (plan_id,)).fetchone()
        return self._plan_out(dict(r)) if r else None

    @staticmethod
    def _plan_out(row: dict) -> dict | None:
        from pydantic import ValidationError

        from assistant.plans.model import SavedPlan
        try:
            row["items"] = json.loads(row.get("items") or "[]")
            p = SavedPlan.model_validate(row)
        except (ValueError, ValidationError):
            return None                      # never hand a broken row to a client
        out = p.model_dump()
        out.update(created_at=row.get("created_at"), updated_at=row.get("updated_at"))
        return out

    def save_plan(self, plan) -> dict:
        """Insert or replace one plan (a validated `SavedPlan`)."""
        now = time.time()
        pid = plan.id or ("p-" + uuid.uuid4().hex[:10])
        with self._conn() as conn:
            old = conn.execute("SELECT created_at FROM saved_plans WHERE id = ?", (pid,)).fetchone()
            conn.execute(
                "INSERT INTO saved_plans (id, name, kind, span, span_days, items, notes, repeat,"
                " anchor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(id) DO UPDATE SET name = excluded.name, kind = excluded.kind,"
                " span = excluded.span, span_days = excluded.span_days, items = excluded.items,"
                " notes = excluded.notes, repeat = excluded.repeat, anchor = excluded.anchor,"
                " updated_at = excluded.updated_at",
                (pid, plan.name, plan.kind, plan.span, plan.span_days,
                 json.dumps([i.model_dump() for i in plan.items], ensure_ascii=False),
                 plan.notes, plan.repeat, None if plan.anchor is None else str(plan.anchor),
                 old[0] if old else now, now))
        return self.plan(pid)

    def delete_plan(self, plan_id: str) -> bool:
        with self._conn() as conn:
            return conn.execute("DELETE FROM saved_plans WHERE id = ?", (plan_id,)).rowcount > 0

    def add_plan_application(self, plan: dict, start_date: str, repeat: int,
                             made: list[tuple[int | None, int | None]]) -> str:
        aid = "a-" + uuid.uuid4().hex[:10]
        with self._conn() as conn:
            conn.execute("INSERT INTO plan_applications (id, plan_id, plan_name, start_date, repeat,"
                         " created_at) VALUES (?, ?, ?, ?, ?, ?)",
                         (aid, plan["id"], plan["name"], start_date, repeat, time.time()))
            for eid, tid in made:
                conn.execute("INSERT INTO plan_application_items (application_id, event_id, todo_id)"
                             " VALUES (?, ?, ?)", (aid, eid, tid))
        return aid

    def plan_applications(self) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT a.*, (SELECT count(*) FROM plan_application_items i"
                " WHERE i.application_id = a.id AND i.event_id IS NOT NULL) AS events"
                " FROM plan_applications a ORDER BY a.created_at DESC").fetchall()
        return [dict(r) for r in rows]

    def plan_application_items(self, application_id: str) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute("SELECT event_id, todo_id FROM plan_application_items"
                                " WHERE application_id = ?", (application_id,)).fetchall()
        return [dict(r) for r in rows]

    def add_plan_application_items(self, application_id: str,
                                   made: list[tuple[int | None, int | None]]) -> None:
        with self._conn() as conn:
            for eid, tid in made:
                conn.execute("INSERT INTO plan_application_items (application_id, event_id, todo_id)"
                             " VALUES (?, ?, ?)", (application_id, eid, tid))

    def drop_plan_application_items(self, application_id: str, event_ids: list[int]) -> None:
        with self._conn() as conn:
            for eid in event_ids:
                conn.execute("DELETE FROM plan_application_items WHERE application_id = ?"
                             " AND event_id = ?", (application_id, eid))

    def forget_plan_application(self, application_id: str) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM plan_application_items WHERE application_id = ?", (application_id,))
            conn.execute("DELETE FROM plan_applications WHERE id = ?", (application_id,))
