"""Local, synthetic stock ledger. No patient or donor information."""

import secrets
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

from flask import Flask, abort, flash, redirect, render_template, request, session

GROUPS = ("O+", "O-", "A+", "A-", "B+", "B-", "AB+", "AB-")
SCHEMA = """
CREATE TABLE IF NOT EXISTS lots(
 id INTEGER PRIMARY KEY, blood TEXT NOT NULL, expires TEXT NOT NULL,
 units INTEGER NOT NULL CHECK(units >= 0)
);
CREATE TABLE IF NOT EXISTS movements(
 id INTEGER PRIMARY KEY, operation TEXT NOT NULL, lot INTEGER NOT NULL REFERENCES lots(id),
 change INTEGER NOT NULL, recorded TEXT DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(operation,lot)
);
"""


def move(db, operation, action, blood, units, expiry, today):
    if (
        blood not in GROUPS
        or action not in ("receive", "issue")
        or type(units) is not int
        or not 1 <= units <= 500
    ):
        raise ValueError("Choose a group and 1–500 whole units.")
    expires = None
    if action == "receive":
        try:
            expires = date.fromisoformat(expiry)
        except (TypeError, ValueError):
            raise ValueError("Enter a valid expiry date.") from None
    with db:
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute(
            """SELECT l.blood, l.expires, m.change
            FROM movements m JOIN lots l ON l.id=m.lot
            WHERE m.operation=?""",
            (operation,),
        ).fetchall()
        if previous:
            expected = units if action == "receive" else -units
            if (
                sum(row[2] for row in previous) == expected
                and all(row[0] == blood for row in previous)
                and (
                    action == "issue" and all(row[2] < 0 for row in previous)
                    or action == "receive" and len(previous) == 1
                    and previous[0][1] == expires.isoformat()
                )
            ):
                return "Already recorded. Stock unchanged."
            raise ValueError("Transaction ID already used for different stock details. Reload and try again.")
        if action == "receive":
            if expires < today:
                raise ValueError("Cannot receive an expired lot.")
            lot = db.execute(
                "INSERT INTO lots(blood,expires,units) VALUES(?,?,?)",
                (blood, expires.isoformat(), units),
            ).lastrowid
            changes = [(operation, lot, units)]
        else:
            changes = []
            remaining = units
            lots = db.execute(
                """SELECT id, units FROM lots
                WHERE blood=? AND expires>=? AND units>0 ORDER BY expires,id""",
                (blood, today.isoformat()),
            ).fetchall()
            for lot, available in lots:
                count = min(remaining, available)
                db.execute("UPDATE lots SET units=units-? WHERE id=?", (count, lot))
                changes.append((operation, lot, -count))
                remaining -= count
                if not remaining:
                    break
            if remaining:
                raise ValueError(f"Short by {remaining} units. No stock changed.")
        db.executemany(
            "INSERT INTO movements(operation,lot,change) VALUES(?,?,?)", changes
        )
    return f"Recorded {units} units of {blood} across {len(changes)} lot(s)."


def create_demo(database=None):
    app = Flask(__name__, static_folder=None)
    app.config.update(
        SECRET_KEY=secrets.token_hex(32),
        SESSION_COOKIE_SAMESITE="Strict",
        MAX_CONTENT_LENGTH=8192,
    )
    if database is None:
        Path(app.instance_path).mkdir(exist_ok=True)
        database = Path(app.instance_path) / "demo.sqlite3"
    with closing(sqlite3.connect(database)) as db:
        db.executescript(SCHEMA)

    @app.route("/", methods=["GET", "POST"])
    def inventory():
        today = date.today()
        token = session.setdefault("csrf", secrets.token_hex(32))
        with closing(sqlite3.connect(database)) as db:
            db.row_factory = sqlite3.Row
            if request.method == "POST":
                form = request.form
                if form.get("csrf") != token or not form.get("operation"):
                    abort(400)
                try:
                    n = form.get("units", type=int)
                    if n is None:
                        raise ValueError("Enter whole units.")
                    flash(
                        move(
                            db,
                            form["operation"],
                            form["action"],
                            form["blood"],
                            n,
                            form.get("expiry", ""),
                            today,
                        )
                    )
                except ValueError as error:
                    flash(str(error))
                return redirect("/", code=303)
            lots = db.execute(
                "SELECT * FROM lots WHERE units>0 ORDER BY expires,id"
            ).fetchall()
            events = db.execute("""SELECT m.*, l.blood FROM movements m JOIN lots l
                ON l.id=m.lot ORDER BY m.id DESC LIMIT 20""").fetchall()
            totals = dict.fromkeys(GROUPS, 0)
            for lot in lots:
                if lot["expires"] >= today.isoformat():
                    totals[lot["blood"]] += lot["units"]
            return render_template(
                "stock_demo.html",
                totals=totals,
                lots=lots,
                events=events,
                today=today.isoformat(),
                soon=(today + timedelta(days=7)).isoformat(),
                csrf=token,
                operation=secrets.token_hex(16),
            )

    return app
