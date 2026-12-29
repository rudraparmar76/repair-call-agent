"""PostgreSQL access. Each scheduling change runs inside one transaction."""

import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import psycopg
from psycopg.rows import dict_row

from .config import ROOT, SLOTS

LOCAL_TZ = ZoneInfo("Asia/Kolkata")


def tomorrow():
    return datetime.now(LOCAL_TZ).date() + timedelta(days=1)


class Database:
    def __init__(self, url: str):
        self.conn = psycopg.connect(url, autocommit=True, row_factory=dict_row, connect_timeout=5)
        self.conn.execute("SET TIME ZONE 'Asia/Kolkata'")
        self.conn.execute((ROOT / "db" / "schema.sql").read_text(encoding="utf-8"))

    def close(self):
        self.conn.close()

    def _all(self, sql, params=()):
        return self.conn.execute(sql, params).fetchall()

    def _one(self, sql, params=()):
        return self.conn.execute(sql, params).fetchone()

    # ---------- setup ----------

    def is_seeded_for_tomorrow(self) -> bool:
        return self._one("SELECT 1 FROM visits WHERE visit_date = %s LIMIT 1", (tomorrow(),)) is not None

    def reset(self):
        """Wipe everything and load the mock data again."""
        data = json.loads((ROOT / "data" / "mock_data.json").read_text(encoding="utf-8"))
        day = tomorrow()
        with self.conn.transaction():
            self.conn.execute(
                "TRUNCATE customers, technicians, time_slots, visits, waitlist, "
                "call_responses, final_schedule RESTART IDENTITY CASCADE"
            )
            for code, label in SLOTS.items():
                self.conn.execute("INSERT INTO time_slots VALUES (%s, %s, %s)", (code, label, code[:5]))
            for tech in data["technicians"]:
                self.conn.execute("INSERT INTO technicians (name, phone) VALUES (%s, %s)", (tech["name"], tech["phone"]))

            phone_no = 0

            def add_customer(row):
                nonlocal phone_no
                phone_no += 1
                return self._one(
                    "INSERT INTO customers (name, phone, address) VALUES (%s, %s, %s) RETURNING id",
                    (row["customer"], f"+91-00000-{phone_no + 200:05d}", row["address"]),
                )["id"]

            for row in data["visits"]:
                cid = add_customer(row)
                vid = self._one(
                    "INSERT INTO visits (customer_id, technician_id, visit_date, slot, appliance) "
                    "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                    (cid, row["tech"], day, row["slot"], row["appliance"]),
                )["id"]
                self.conn.execute(
                    "INSERT INTO final_schedule (technician_id, visit_date, slot, customer_id, visit_id, appliance, status, reason) "
                    "VALUES (%s, %s, %s, %s, %s, %s, 'pending', 'Not called yet.')",
                    (row["tech"], day, row["slot"], cid, vid, row["appliance"]),
                )
            for row in data["waitlist"]:
                cid = add_customer(row)
                added = datetime.now(timezone.utc) - timedelta(days=row["days_waiting"])
                self.conn.execute(
                    "INSERT INTO waitlist (customer_id, appliance, appliance_problem, preferred_slot, added_at) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (cid, row["appliance"], row["problem"], row["slot"], added),
                )

    # ---------- reads ----------

    _VISIT = (
        "SELECT v.*, c.name, c.phone, c.address, c.do_not_call, t.name AS technician "
        "FROM visits v JOIN customers c ON c.id = v.customer_id JOIN technicians t ON t.id = v.technician_id "
    )

    def visit(self, visit_id: int):
        return self._one(self._VISIT + "WHERE v.id = %s", (visit_id,))

    def visits(self):
        return self._all(self._VISIT + "ORDER BY v.id")

    def technicians(self):
        return self._all("SELECT * FROM technicians ORDER BY id")

    def schedule(self):
        """Runs the same SQL file that is shown in the demo."""
        return self._all((ROOT / "db" / "schedule_by_technician.sql").read_text(encoding="utf-8"))

    def board(self):
        return self._all(
            "SELECT f.*, c.name AS customer FROM final_schedule f JOIN customers c ON c.id = f.customer_id ORDER BY f.id"
        )

    def waitlist(self):
        return self._all(
            "SELECT w.*, c.name FROM waitlist w JOIN customers c ON c.id = w.customer_id ORDER BY w.added_at"
        )

    def responses(self, call_id: str):
        return self._all("SELECT * FROM call_responses WHERE call_id = %s ORDER BY id", (call_id,))

    def free_slots(self, visit_id: int) -> list[str]:
        """Slots (other than the current one) where at least one technician is free."""
        rows = self._all(
            "SELECT s.code FROM time_slots s, visits v WHERE v.id = %s AND s.code <> v.slot "
            "AND (SELECT count(*) FROM final_schedule f WHERE f.visit_date = v.visit_date AND f.slot = s.code) "
            "< (SELECT count(*) FROM technicians) ORDER BY s.start_time",
            (visit_id,),
        )
        return [r["code"] for r in rows]

    # ---------- writes ----------

    def save_response(self, visit_id, call_id, attempt, stage, raw_input, response):
        self.conn.execute(
            "INSERT INTO call_responses (visit_id, call_id, attempt, stage, raw_input, response) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (visit_id, call_id, attempt, stage, raw_input, response),
        )

    def mark_do_not_call(self, customer_id: int):
        self.conn.execute("UPDATE customers SET do_not_call = TRUE WHERE id = %s", (customer_id,))

    def save_details(self, visit_id: int, problem, landmark):
        self.conn.execute(
            "UPDATE visits SET appliance_problem = %s, landmark = %s WHERE id = %s", (problem, landmark, visit_id)
        )

    def keep(self, visit_id: int, visit_status: str, schedule_status: str, reason: str):
        with self.conn.transaction():
            self.conn.execute("UPDATE visits SET status = %s WHERE id = %s", (visit_status, visit_id))
            self.conn.execute(
                "UPDATE final_schedule SET status = %s, reason = %s WHERE visit_id = %s",
                (schedule_status, reason, visit_id),
            )

    def cancel(self, visit_id: int):
        """Free the slot and give it to the waitlist. Returns the filled entry or None."""
        with self.conn.transaction():
            self.conn.execute("UPDATE visits SET status = 'cancelled' WHERE id = %s", (visit_id,))
            old = self._one("DELETE FROM final_schedule WHERE visit_id = %s RETURNING *", (visit_id,))
            return self._fill_from_waitlist(old)

    def move(self, visit_id: int, new_slot: str, reason: str):
        """Move a visit to another slot. Returns (technician name, waitlist fill) or None if full."""
        v = self.visit(visit_id)
        candidates = self._all(
            "SELECT t.* FROM technicians t WHERE NOT EXISTS (SELECT 1 FROM final_schedule f "
            "WHERE f.technician_id = t.id AND f.visit_date = %s AND f.slot = %s) "
            "ORDER BY (t.id = %s) DESC, t.id",  # prefer the same technician
            (v["visit_date"], new_slot, v["technician_id"]),
        )
        for tech in candidates:
            try:
                with self.conn.transaction():
                    old = self._one("DELETE FROM final_schedule WHERE visit_id = %s RETURNING *", (visit_id,))
                    self.conn.execute(
                        "INSERT INTO final_schedule (technician_id, visit_date, slot, customer_id, visit_id, "
                        "appliance, status, reason) VALUES (%s, %s, %s, %s, %s, %s, 'rescheduled', %s)",
                        (tech["id"], v["visit_date"], new_slot, v["customer_id"], visit_id, v["appliance"], reason),
                    )
                    self.conn.execute("UPDATE visits SET status = 'rescheduled' WHERE id = %s", (visit_id,))
                    return tech["name"], self._fill_from_waitlist(old)
            except psycopg.errors.UniqueViolation:
                continue  # someone took this slot a moment ago; try the next technician
        return None

    def _fill_from_waitlist(self, freed):
        entry = self._one(
            "SELECT w.*, c.name FROM waitlist w JOIN customers c ON c.id = w.customer_id "
            "WHERE w.status = 'waiting' AND NOT c.do_not_call "
            "AND (w.preferred_slot IS NULL OR w.preferred_slot = %s) "
            "ORDER BY w.added_at LIMIT 1 FOR UPDATE OF w SKIP LOCKED",
            (freed["slot"],),
        )
        if entry is None:
            return None
        reason = f"{entry['name']} waited longest among those who accept {SLOTS[freed['slot']]}."
        self.conn.execute(
            "INSERT INTO final_schedule (technician_id, visit_date, slot, customer_id, waitlist_id, "
            "appliance, status, reason) VALUES (%s, %s, %s, %s, %s, %s, 'from_waitlist', %s)",
            (freed["technician_id"], freed["visit_date"], freed["slot"], entry["customer_id"],
             entry["id"], entry["appliance"], reason),
        )
        self.conn.execute("UPDATE waitlist SET status = 'assigned' WHERE id = %s", (entry["id"],))
        return {"name": entry["name"], "waitlist_id": entry["id"], "slot": freed["slot"], "reason": reason}
