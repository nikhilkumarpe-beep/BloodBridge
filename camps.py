"""Single-organisation camp scheduling. Attendance never changes stock."""

from datetime import date, timedelta
import re
import secrets

from flask import abort, g, request, session

SCHEMA = """
CREATE TABLE IF NOT EXISTS camps(
 id TEXT PRIMARY KEY, name TEXT NOT NULL, area TEXT NOT NULL, day TEXT NOT NULL,
 capacity INTEGER NOT NULL CHECK(capacity BETWEEN 1 AND 100),
 closed INTEGER DEFAULT 0 CHECK(closed IN (0,1)), UNIQUE(name,area,day)
);
CREATE TABLE IF NOT EXISTS tickets(
 code TEXT PRIMARY KEY, camp TEXT NOT NULL REFERENCES camps(id),
 uid INTEGER NOT NULL REFERENCES users(id), slot TEXT NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('Booked','Arrived','Cancelled'))
);
CREATE UNIQUE INDEX IF NOT EXISTS one_per_camp ON tickets(camp,uid) WHERE state!='Cancelled';
CREATE INDEX IF NOT EXISTS active_by_donor ON tickets(uid,camp) WHERE state!='Cancelled';
CREATE INDEX IF NOT EXISTS camp_counts ON tickets(camp,slot,state);
CREATE TABLE IF NOT EXISTS camp_events(
 actor INTEGER REFERENCES users(id), camp TEXT REFERENCES camps(id),
 action TEXT NOT NULL, at TEXT DEFAULT CURRENT_TIMESTAMP
);
"""
HOURS = ("09:00", "10:00", "11:00", "12:00")


def require(condition, message, status=409):
    if not condition:
        abort(status, description=message)


def install(app, centres, now):
    @app.get("/camps.html")
    def camps_page():
        return app.send_static_file("camps.html")

    @app.get("/api/camps")
    def overview():
        db = g.db
        db.execute("BEGIN")
        uid = g.user["id"] if g.user else None
        staff = bool(g.user and g.user["staff"])
        clock = now()
        records = []
        # Keep all three reads in the same snapshot, regardless of camp count.
        totals = {}
        for camp_id, slot, n, arrived in db.execute(
            """SELECT camp,slot,count(*),sum(state='Arrived') FROM tickets
            WHERE state!='Cancelled' GROUP BY camp,slot"""
        ):
            totals[camp_id, slot] = [n, arrived if staff else 0]
        tickets = {
            row["camp"]: {key: row[key] for key in ("code", "slot", "state")}
            for row in db.execute(
                """SELECT camp,code,slot,state FROM tickets
                WHERE uid=? AND state!='Cancelled'""", (uid,)
            )
        } if uid is not None else {}
        for row in db.execute("SELECT * FROM camps ORDER BY closed,day,name"):
            camp = dict(row)
            camp["counts"] = {
                slot: totals.get((row["id"], slot), [0, 0]) for slot in HOURS
            }
            camp["ticket"] = tickets.get(row["id"])
            records.append(camp)
        return dict(
            camps=records,
            areas=list(centres),
            today=str(clock.date()),
            current=clock.strftime("%H:%M"),
            csrf=session["csrf"],
            staff=staff,
            signed=uid is not None,
        )

    @app.post("/api/camps")
    def edit():
        import sqlite3

        require(g.user, "Sign in to continue.", 403)
        f = request.form
        action = f.get("action")
        uid = g.user["id"]
        if action in ("create", "close", "arrive"):
            require(g.user["staff"], "Staff access required.", 403)
        elif action not in ("book", "cancel", "move"):
            abort(400)
        db = g.db
        with db:
            db.execute("BEGIN IMMEDIATE")
            clock = now()
            today = clock.date()
            if action == "create":
                name = f.get("name", "").strip()
                require(
                    re.fullmatch(r"[\w][\w .&'()-]{2,64}", name)
                    and f.get("area") in centres,
                    "Check the camp name and area.",
                    400,
                )
                try:
                    day = date.fromisoformat(f.get("day", ""))
                    capacity = int(f.get("capacity", ""))
                except ValueError:
                    abort(400)
                require(
                    today <= day <= today + timedelta(days=180)
                    and 1 <= capacity <= 100,
                    "Choose a date within 180 days and 1–100 seats per hour.",
                    400,
                )
                require(
                    day > today or clock.hour < 12, "Choose a later camp date.", 400
                )
                key = secrets.token_hex(8)
                try:
                    db.execute(
                        "INSERT INTO camps(id,name,area,day,capacity) VALUES(?,?,?,?,?)",
                        (key, name, f["area"], str(day), capacity),
                    )
                except sqlite3.IntegrityError:
                    abort(409, description="Camp already exists.")
            else:
                key = f.get("id")
                c = db.execute("SELECT * FROM camps WHERE id=?", (key,)).fetchone()
                require(c, "Camp not found.", 404)
                require(not c["closed"], "This camp is closed.")
                if action in ("book", "move"):
                    slot = f.get("slot")
                    require(slot in HOURS, "Invalid arrival time.", 400)
                    require(
                        (c["day"], slot) > (str(today), clock.strftime("%H:%M")),
                        "Choose a future arrival time.",
                    )
                    count = db.execute(
                        "SELECT count(*) FROM tickets WHERE camp=? AND slot=? AND state!='Cancelled'",
                        (key, slot),
                    ).fetchone()[0]
                    require(count < c["capacity"], "That time is full. Choose another.")
                    if action == "move":
                        # Compare the original slot too, so a stale tab cannot undo a move.
                        original = f.get("original")
                        require(original in HOURS and original != slot, "Choose a different time.", 400)
                        require(
                            db.execute(
                                """UPDATE tickets SET slot=? WHERE camp=? AND uid=?
                                AND code=? AND state='Booked' AND slot=?
                                AND ?||' '||slot>?""",
                                (slot, key, uid, f.get("code"), original, c["day"],
                                 clock.strftime("%Y-%m-%d %H:%M")),
                            ).rowcount,
                            "Visit changed or started. Refresh your ticket.",
                        )
                    else:
                        try:
                            db.execute(
                                "INSERT INTO tickets VALUES(?,?,?,?,'Booked')",
                                (secrets.token_hex(5).upper(), key, uid, slot),
                            )
                        except sqlite3.IntegrityError:
                            abort(
                                409, description="You already have a ticket for this camp."
                            )
                elif action == "cancel":
                    require(
                        db.execute(
                            """UPDATE tickets SET state='Cancelled' WHERE camp=? AND uid=?
                        AND code=? AND state='Booked' AND ?||' '||slot>?""",
                            (
                                key,
                                uid,
                                f.get("code"),
                                c["day"],
                                clock.strftime("%Y-%m-%d %H:%M"),
                            ),
                        ).rowcount,
                        "Ticket cannot be cancelled.",
                    )
                elif action == "arrive":
                    require(c["day"] == str(today), "Check-in opens on the camp date.")
                    require(
                        db.execute(
                            "UPDATE tickets SET state='Arrived' WHERE camp=? AND code=? AND state='Booked'",
                            (key, f.get("code", "").strip().upper()),
                        ).rowcount,
                        "Invalid or already used ticket.",
                    )
                else:
                    require(
                        c["day"] <= str(today), "Close the camp on or after its date."
                    )
                    db.execute("UPDATE camps SET closed=1 WHERE id=?", (key,))
            db.execute(
                "INSERT INTO camp_events(actor,camp,action) VALUES(?,?,?)",
                (uid, key, action),
            )
        return {"id": key}
