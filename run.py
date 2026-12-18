"""BloodBridge donor coordination portal."""

import os, re, secrets, sqlite3, time
from pathlib import Path
from contextlib import closing
from datetime import datetime, timedelta, timezone, date
from flask import Flask, abort, flash, g, redirect, render_template, request, session
from werkzeug.security import generate_password_hash, check_password_hash
from inventory_demo import SCHEMA, GROUPS, move

IST = timezone(timedelta(hours=5, minutes=30))
CENTRES = {
    "Jayanagar": "Southside Blood Centre",
    "Indiranagar": "Eastview Hospital",
    "Whitefield": "Lakefield Medical Centre",
    "Hebbal": "North Park Hospital",
    "Koramangala": "Grove Blood Centre",
    "Rajajinagar": "Westgate Hospital",
}
SLOTS = ("09:00", "11:00", "14:00", "16:00")
DDL = (
    SCHEMA
    + """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT UNIQUE, password TEXT, staff INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS appeals(id INTEGER PRIMARY KEY, owner INTEGER REFERENCES users, area TEXT, blood TEXT, units INTEGER, due TEXT, status TEXT, token TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS visits(id INTEGER PRIMARY KEY, donor INTEGER REFERENCES users, appeal INTEGER REFERENCES appeals, slot TEXT, state TEXT DEFAULT 'Booked');
CREATE UNIQUE INDEX IF NOT EXISTS one_booking ON visits(donor) WHERE state='Booked';
CREATE TABLE IF NOT EXISTS attempts(ip TEXT, at REAL);
CREATE TABLE IF NOT EXISTS history(actor INTEGER, event TEXT, target INTEGER, at TEXT DEFAULT CURRENT_TIMESTAMP);
"""
)


def now():
    return datetime.now(IST)


def connect(path):
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def create_app(path=None, demo=None):
    app = Flask(__name__, template_folder="portal", static_folder="portal/assets")
    demo = os.getenv("BRIDGE_MODE", "local") == "local" if demo is None else demo
    key = os.getenv("BRIDGE_SECRET") or (secrets.token_hex(32) if demo else "")
    if len(key) < 32:
        raise RuntimeError(
            "Set BRIDGE_SECRET to a random secret of at least 32 characters"
        )
    app.config.update(
        SECRET_KEY=key,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=not demo,
        MAX_CONTENT_LENGTH=16384,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
    )
    if demo:
        app.config["TRUSTED_HOSTS"] = ["127.0.0.1", "localhost", "::1"]
    path = Path(
        path
        or os.getenv("BRIDGE_DB")
        or Path(app.instance_path) / ("practice.sqlite3" if demo else "team.sqlite3")
    )
    path.parent.mkdir(exist_ok=True, parents=True)
    with closing(connect(path)) as db, db:
        db.executescript(DDL)
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS environment(mode INTEGER)")
        if not db.execute("SELECT 1 FROM environment").fetchone():
            db.execute("INSERT INTO environment VALUES(?)", (demo,))
            if demo:
                db.execute("INSERT INTO users VALUES(1,'coordinator','',1)")
                db.execute("INSERT INTO users VALUES(2,'volunteer','',0)")
                for i, area in enumerate(CENTRES):
                    db.execute(
                        "INSERT INTO appeals(owner,area,blood,units,due,status) VALUES(1,?,?,?,?,'Open')",
                        (
                            area,
                            ("O-", "B+", "A+", "AB-", "O+", "B-")[i],
                            (3, 2, 4, 2, 1, 3)[i],
                            (
                                now().date() + timedelta(days=[1, 2, 3, 4, 6, 7][i])
                            ).isoformat(),
                        ),
                    )
            else:
                pw = os.environ.get("BRIDGE_STAFF_PASSWORD", "")
                if len(pw) < 14:
                    raise RuntimeError(
                        "Set BRIDGE_STAFF_PASSWORD (14+ characters) for first boot"
                    )
                db.execute(
                    "INSERT INTO users VALUES(1,'coordinator',?,1)",
                    (generate_password_hash(pw),),
                )
        if db.execute("SELECT mode FROM environment").fetchone()[0] != demo:
            raise RuntimeError("Use separate databases for practice and team mode")

    @app.before_request
    def start():
        if request.endpoint == "static":
            return
        if request.method == "POST" and (
            not session.get("csrf") or request.form.get("csrf") != session["csrf"]
        ):
            abort(400, "Session changed. Reload the page and try again.")
        session.setdefault("csrf", secrets.token_hex(24))
        g.db = connect(path)
        g.user = g.db.execute(
            "SELECT id,name,staff FROM users WHERE id=?", (session.get("uid"),)
        ).fetchone()

    @app.teardown_request
    def finish(error):
        if "db" in g:
            g.db.close()

    @app.after_request
    def headers(response):
        response.headers.update(
            {
                "Content-Security-Policy": "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Cache-Control": "private, no-store",
            }
        )
        return response

    @app.get("/")
    def home():
        page = request.args.get("page", "home")
        if page not in ("home", "activity", "desk"):
            abort(404)
        staff = g.user and g.user["staff"]
        if page == "desk" and not staff:
            abort(403)
        if page == "activity" and not g.user:
            return redirect("/")
        db = g.db
        today = now().date()
        stamp = now().strftime("%Y-%m-%d %H:%M")
        data = {}
        if page == "home":
            data["cards"] = db.execute(
                """SELECT a.*, (SELECT COUNT(*) FROM visits WHERE appeal=a.id AND state='Booked' AND slot>?) booked
                FROM appeals a WHERE status='Open' AND due>=? ORDER BY due,id""",
                (stamp, today.isoformat()),
            ).fetchall()
            full = {area: [] for area in CENTRES}
            for row in db.execute(
                """SELECT a.area,v.slot FROM visits v JOIN appeals a ON a.id=v.appeal
                  WHERE v.state='Booked' AND v.slot>? GROUP BY a.area,v.slot HAVING COUNT(*)>=3""",
                (stamp,),
            ):
                full[row["area"]].append(row["slot"])
            data["full"] = full
            data["slots"] = [
                f"{today + timedelta(days=i)} {h}"
                for i in range(31)
                for h in SLOTS
                if f"{today + timedelta(days=i)} {h}" > stamp
            ]
        else:
            args = () if page == "desk" else (g.user["id"],)
            data["requests"] = db.execute(
                "SELECT a.*,name FROM appeals a JOIN users ON users.id=a.owner "
                + ("WHERE owner=?" if args else "")
                + " ORDER BY a.id DESC",
                args,
            ).fetchall()
            data["visits"] = db.execute(
                "SELECT v.*,a.blood,a.area,u.name FROM visits v JOIN appeals a ON a.id=v.appeal JOIN users u ON u.id=v.donor "
                + ("WHERE donor=?" if args else "")
                + " ORDER BY v.id DESC",
                args,
            ).fetchall()
            if page == "desk":
                data["lots"] = db.execute(
                    "SELECT * FROM lots WHERE units>0 ORDER BY expires"
                ).fetchall()
                data["log"] = db.execute(
                    "SELECT m.*,l.blood FROM movements m JOIN lots l ON m.lot=l.id ORDER BY m.id DESC LIMIT 30"
                ).fetchall()
        return render_template(
            "board.html",
            page=page,
            demo=demo,
            centres=CENTRES,
            groups=GROUPS,
            today=str(today),
            stamp=stamp,
            soon=str(today + timedelta(days=2)),
            week=str(today + timedelta(days=7)),
            limit=str(today + timedelta(days=30)),
            token=secrets.token_hex(16),
            **data,
        )

    @app.post("/account")
    def account():
        f = request.form
        action = f.get("action")
        uid = None
        if action == "logout":
            session.clear()
            return redirect("/")
        if demo and action in ("staff", "donor"):
            uid = 1 if action == "staff" else 2
        else:
            name = f.get("name", "").strip().lower()
            pw = f.get("password", "")
            db = g.db
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("DELETE FROM attempts WHERE at<?", (time.time() - 300,))
                if (
                    db.execute(
                        "SELECT COUNT(*) FROM attempts WHERE ip=?",
                        (request.remote_addr,),
                    ).fetchone()[0]
                    >= 20
                ):
                    abort(429)
                db.execute(
                    "INSERT INTO attempts VALUES(?,?)",
                    (request.remote_addr, time.time()),
                )
            if action == "register":
                if (
                    not re.fullmatch("[a-z0-9_]{3,24}", name)
                    or not 12 <= len(pw) <= 128
                ):
                    flash(
                        "Use 3–24 letters, numbers or underscores and a password of 12–128 characters.",
                        "error",
                    )
                else:
                    try:
                        with db:
                            uid = db.execute(
                                "INSERT INTO users(name,password) VALUES(?,?)",
                                (name, generate_password_hash(pw)),
                            ).lastrowid
                    except sqlite3.IntegrityError:
                        flash("That username is taken.", "error")
            else:
                row = db.execute("SELECT * FROM users WHERE name=?", (name,)).fetchone()
                if row and row["password"] and check_password_hash(row["password"], pw):
                    uid = row["id"]
                else:
                    flash("Check your username and password.", "error")
        if uid:
            session.clear()
            session.permanent = True
            session["uid"] = uid
            if uid == 1:
                return redirect("/?page=desk")
            if f.get("next") == "request":
                return redirect("/?start=request")
            if re.fullmatch(r"[0-9]{1,9}", f.get("next", "")):
                return redirect("/?start=" + str(int(f["next"][:9])))
        return redirect("/")

    @app.post("/change")
    def change():
        if not g.user:
            abort(403)
        f = request.form
        action = f["action"]
        staff = g.user["staff"]
        uid = g.user["id"]
        db = g.db
        dest = "/?page=desk" if staff and f.get("desk") else "/?page=activity"
        today = now().date()
        stamp = now().strftime("%Y-%m-%d %H:%M")
        try:
            if action in ("receive", "issue"):
                if not staff:
                    abort(403)
                msg = move(
                    db,
                    f"{uid}:{f['token']}",
                    action,
                    f["blood"],
                    int(f["units"]),
                    f.get("expiry", ""),
                    today,
                )
            else:
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    target = f.get("id", type=int)
                    if action == "request":
                        if (
                            f["area"] not in CENTRES
                            or f["blood"] not in GROUPS
                            or not 1 <= int(f["units"]) <= 20
                            or not today
                            <= date.fromisoformat(f["due"])
                            <= today + timedelta(days=30)
                        ):
                            raise ValueError(
                                "Check the centre, group, quantity and date."
                            )
                        target = db.execute(
                            "INSERT INTO appeals(owner,area,blood,units,due,status,token) VALUES(?,?,?,?,?,'Pending',?)",
                            (
                                uid,
                                f["area"],
                                f["blood"],
                                int(f["units"]),
                                date.fromisoformat(f["due"]).isoformat(),
                                f["token"],
                            ),
                        ).lastrowid
                        msg = "Sent for staff review. Track the decision here."
                    elif action in ("cancel", "complete", "missed"):
                        v = db.execute(
                            "SELECT * FROM visits WHERE id=?", (target,)
                        ).fetchone()
                        if not v or (
                            not staff and (v["donor"] != uid or action != "cancel")
                        ):
                            abort(403)
                        if v["state"] != "Booked" or (
                            action != "cancel" and v["slot"] > stamp
                        ):
                            raise ValueError(
                                "This visit cannot be updated yet or is already closed."
                            )
                        db.execute(
                            "UPDATE visits SET state=? WHERE id=?",
                            (
                                {
                                    "cancel": "Cancelled",
                                    "complete": "Attended",
                                    "missed": "Missed",
                                }[action],
                                target,
                            ),
                        )
                        msg = "Visit updated."
                    else:
                        a = db.execute(
                            "SELECT * FROM appeals WHERE id=?", (target,)
                        ).fetchone()
                        if not a:
                            abort(404)
                        if action == "book":
                            slot = f["slot"]
                            if (
                                a["status"] != "Open"
                                or slot <= stamp
                                or slot[:10] > a["due"]
                                or slot[11:] not in SLOTS
                                or datetime.strptime(slot, "%Y-%m-%d %H:%M").strftime(
                                    "%Y-%m-%d %H:%M"
                                )
                                != slot
                            ):
                                raise ValueError(
                                    "Choose an available future time before the deadline."
                                )
                            if (
                                db.execute(
                                    "SELECT COUNT(*) FROM visits v JOIN appeals a ON a.id=v.appeal WHERE area=? AND slot=? AND state='Booked'",
                                    (a["area"], slot),
                                ).fetchone()[0]
                                >= 3
                            ):
                                raise ValueError("That time is full. Choose another.")
                            if db.execute(
                                "SELECT 1 FROM visits WHERE donor=? AND state='Booked'",
                                (uid,),
                            ).fetchone():
                                raise ValueError(
                                    "You already have a visit. Cancel it first or ask staff to close it."
                                )
                            db.execute(
                                "INSERT INTO visits(donor,appeal,slot) VALUES(?,?,?)",
                                (uid, target, slot),
                            )
                            msg = (
                                "Visit booked. You can find the time and centre below."
                            )
                        else:
                            if not staff and (action != "close" or a["owner"] != uid):
                                abort(403)
                            if action not in ("approve", "decline", "close"):
                                abort(400)
                            if (
                                a["status"] not in ("Pending", "Open")
                                or (action != "close" and a["status"] != "Pending")
                                or (action == "approve" and a["due"] < str(today))
                            ):
                                raise ValueError(
                                    "This request is no longer available for that action."
                                )
                            state = {
                                "approve": "Open",
                                "decline": "Declined",
                                "close": "Closed",
                            }[action]
                            db.execute(
                                "UPDATE appeals SET status=? WHERE id=?",
                                (state, target),
                            )
                            if action == "close":
                                db.execute(
                                    "UPDATE visits SET state='Cancelled' WHERE appeal=? AND state='Booked' AND slot>?",
                                    (target, stamp),
                                )
                            msg = "Request updated."
                    db.execute(
                        "INSERT INTO history(actor,event,target) VALUES(?,?,?)",
                        (uid, action, target),
                    )
            flash(msg)
        except (ValueError, sqlite3.IntegrityError) as exc:
            flash(
                "Already submitted. Check your activity."
                if isinstance(exc, sqlite3.IntegrityError)
                else str(exc)[:120],
                "error",
            )
        return redirect(dest)

    @app.template_filter("pretty")
    def pretty(value):
        return date.fromisoformat(value).strftime("%d %b")

    return app


if __name__ == "__main__":
    from waitress import serve

    print("Open http://127.0.0.1:5000", flush=True)
    serve(create_app(), host="127.0.0.1", port=5000)
