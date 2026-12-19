"""NammaPulse donor coordination portal."""

import ipaddress, json, hashlib, os, re, secrets, sqlite3, time
from pathlib import Path
from contextlib import closing
from datetime import datetime, timedelta, timezone, date
from flask import Flask, abort, flash, g, redirect, render_template, request, session
from werkzeug.security import generate_password_hash, check_password_hash
import camps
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
CREATE TABLE IF NOT EXISTS logins(digest TEXT PRIMARY KEY, uid INTEGER NOT NULL REFERENCES users, expires REAL NOT NULL);
CREATE INDEX IF NOT EXISTS login_expiry ON logins(expires);
CREATE INDEX IF NOT EXISTS visit_slots ON visits(slot, state, appeal);
CREATE INDEX IF NOT EXISTS visit_totals ON visits(appeal, state, slot);
CREATE INDEX IF NOT EXISTS board_by_date ON appeals(status, due);
CREATE INDEX IF NOT EXISTS user_requests ON appeals(owner);
CREATE INDEX IF NOT EXISTS login_attempts ON attempts(ip,at);
CREATE INDEX IF NOT EXISTS attempts_expiry ON attempts(at);
CREATE TABLE IF NOT EXISTS pauses(id INTEGER PRIMARY KEY,area TEXT NOT NULL,slot TEXT NOT NULL,UNIQUE(area,slot));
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


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def create_app(path=None, demo=None):
    app = Flask(__name__, template_folder="portal", static_folder="portal/assets")
    demo = os.getenv("BRIDGE_MODE", "local") == "local" if demo is None else demo
    centres = CENTRES
    settings = os.getenv("PULSE_CENTRES")
    if not demo and settings:
        centres = json.loads(Path(settings).read_text(encoding="utf-8"))
        if (
            not isinstance(centres, dict)
            or not 1 <= len(centres) <= 100
            or not all(
                isinstance(x, str) and x.strip() == x and 1 <= len(x) <= 100
                for pair in centres.items()
                for x in pair
            )
        ):
            raise RuntimeError("PULSE_CENTRES must map area names to centre names.")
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
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(DDL + camps.SCHEMA)
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS environment(mode INTEGER)")
        db.execute(
            "CREATE TABLE IF NOT EXISTS directory(area TEXT PRIMARY KEY,centre TEXT NOT NULL)"
        )
        old = dict(db.execute("SELECT area,centre FROM directory").fetchall())
        if not old and db.execute("SELECT 1 FROM appeals").fetchone():
            old = CENTRES
        if any(centres.get(area) != name for area, name in old.items()):
            raise RuntimeError(
                "Changing existing centre identities requires a reviewed data migration."
            )
        db.executemany("INSERT OR IGNORE INTO directory VALUES(?,?)", centres.items())
        if not db.execute("SELECT 1 FROM environment").fetchone():
            db.execute("INSERT INTO environment VALUES(?)", (demo,))
            if demo:
                db.execute("INSERT INTO users VALUES(1,'coordinator','',1)")
                db.execute("INSERT INTO users VALUES(2,'volunteer','',0)")
                for i, area in enumerate(centres):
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

    @app.get("/healthz")
    def health():
        return {"status": "ok"}

    @app.get("/readyz")
    def ready():
        with closing(connect(path)) as db:
            db.execute("SELECT id FROM appeals LIMIT 1")
            db.execute("BEGIN IMMEDIATE")
            db.rollback()
        return {"status": "ready"}

    @app.errorhandler(sqlite3.OperationalError)
    def busy(error):
        app.logger.exception("Storage unavailable")
        return "Storage unavailable. Retry shortly.", 503, {"Retry-After": "5"}

    @app.before_request
    def start():
        if request.endpoint in ("static", "health", "ready"):
            return
        if request.method == "POST" and (
            not session.get("csrf") or request.form.get("csrf") != session["csrf"]
        ):
            abort(400, "Session changed. Reload the page and try again.")
        session.setdefault("csrf", secrets.token_hex(24))
        g.db = connect(path)
        g.sid = digest(session.get("sid", ""))
        g.user = g.db.execute(
            """SELECT id,name,staff FROM users JOIN logins ON users.id=logins.uid
               WHERE logins.digest=? AND logins.expires>?""",
            (g.sid, time.time()),
        ).fetchone()
        if session.get("sid") and not g.user:
            session.clear()
            session["csrf"] = secrets.token_hex(24)
            if request.method == "POST":
                abort(403)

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
                "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
                "X-Frame-Options": "DENY",
                "Cache-Control": "private, no-store",
            }
        )
        if not demo:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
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
            full = {area: [] for area in centres}
            for row in db.execute(
                """SELECT a.area,v.slot FROM visits v JOIN appeals a ON a.id=v.appeal
                  WHERE v.state='Booked' AND v.slot>? GROUP BY a.area,v.slot HAVING COUNT(*)>=3""",
                (stamp,),
            ):
                full[row["area"]].append(row["slot"])
            for row in db.execute(
                "SELECT area,slot FROM pauses WHERE slot>?", (stamp,)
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
                data["pauses"] = db.execute(
                    "SELECT * FROM pauses WHERE slot>? ORDER BY slot", (stamp,)
                ).fetchall()
                data["hours"] = SLOTS
                data["history"] = db.execute(
                    "SELECT h.*,u.name FROM history h JOIN users u ON h.actor=u.id ORDER BY h.rowid DESC LIMIT 30"
                ).fetchall()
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
            centres=centres,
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
            with g.db:
                g.db.execute("DELETE FROM logins WHERE digest=?", (g.sid,))
            session.clear()
            return redirect("/")
        if action not in ("login", "register", "staff", "donor"):
            abort(400)
        if not demo and action in ("staff", "donor"):
            return redirect("/")
        if demo and action in ("staff", "donor"):
            uid = 1 if action == "staff" else 2
        else:
            name = f.get("name", "").strip().lower()
            pw = f.get("password", "")
            client_ip = request.remote_addr
            if not demo and os.getenv("PULSE_CADDY") == "1":
                try:
                    client_ip = str(
                        ipaddress.ip_address(request.headers.get("X-Pulse-Client", ""))
                    )
                except ValueError:
                    abort(400)
            if len(pw) > 128 or len(name) > 24:
                abort(400)
            db = g.db
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("DELETE FROM attempts WHERE at<?", (time.time() - 300,))
                if (
                    db.execute(
                        "SELECT COUNT(*) FROM attempts WHERE ip=?",
                        (client_ip,),
                    ).fetchone()[0]
                    >= 20
                ):
                    abort(429)
                db.execute(
                    "INSERT INTO attempts VALUES(?,?)",
                    (client_ip, time.time()),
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
            session["sid"] = secrets.token_urlsafe(32)
            with g.db:
                g.db.execute(
                    "DELETE FROM logins WHERE digest=? OR expires<=?",
                    (g.sid, time.time()),
                )
                g.db.execute(
                    "INSERT INTO logins VALUES(?,?,?)",
                    (digest(session["sid"]), uid, time.time() + 28800),
                )
            if re.fullmatch(r"camp-[a-f0-9]{16}", f.get("next", "")):
                return redirect("/camps.html#" + f["next"][5:])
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
        if action in ("receive", "issue", "request") and not re.fullmatch(
            r"[a-zA-Z0-9_-]{1,80}", f.get("token", "")
        ):
            if action in ("receive", "issue") and not staff:
                abort(403)
            abort(400)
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
                    if action in ("pause", "resume"):
                        if not staff:
                            abort(403)
                        if action == "pause":
                            day = date.fromisoformat(f["day"])
                            slot = f"{day} {f['hour']}"
                            if (
                                f["area"] not in centres
                                or f["hour"] not in SLOTS
                                or slot <= stamp
                                or day > today + timedelta(days=30)
                            ):
                                raise ValueError(
                                    "Pick a future time in the next 30 days."
                                )
                            target = db.execute(
                                "INSERT INTO pauses(area,slot) VALUES(?,?)",
                                (f["area"], slot),
                            ).lastrowid
                            msg = (
                                "New bookings paused. Existing visits remain scheduled."
                            )
                        else:
                            if not db.execute(
                                "DELETE FROM pauses WHERE id=?", (target,)
                            ).rowcount:
                                abort(404)
                            msg = "Time reopened."
                    elif action == "request":
                        if (
                            db.execute(
                                "SELECT COUNT(*) FROM appeals WHERE owner=? AND status='Pending' AND due>=?",
                                (uid, str(today)),
                            ).fetchone()[0]
                            >= 5
                        ):
                            raise ValueError(
                                "You already have five requests awaiting review."
                            )
                        if (
                            f["area"] not in centres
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
                            if db.execute(
                                "SELECT 1 FROM pauses WHERE area=? AND slot=?",
                                (a["area"], slot),
                            ).fetchone():
                                raise ValueError(
                                    "This centre paused bookings for that time. Pick another time."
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

    camps.install(app, centres, now)
    return app


if __name__ == "__main__":
    from waitress import serve

    print("Open http://127.0.0.1:5000", flush=True)
    serve(create_app(), host="127.0.0.1", port=5000)
