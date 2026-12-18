# BloodBridge

A Bengaluru blood donation coordination app built with Python, Flask, SQLite and vanilla JavaScript. Donors can browse open requests without publishing contact details. Staff review requests, manage visits and record inventory movements.

**Practice environment only.** All six centres are fictional. Use sample data. A booking is a visit, never a guarantee of blood availability, eligibility or compatibility. No messages are sent to donors or hospitals.

![BloodBridge request board](docs/board.png)

## Run on Windows

Install Python 3.11 or 3.12, extract the ZIP and double-click **Start-BloodBridge.cmd**. First launch downloads dependencies into a local environment. Keep the window open while using the app. Press Ctrl+C to stop.

On macOS or Linux, run these commands from the project folder.

~~~sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python run.py
~~~

Open http://127.0.0.1:5000. The practice server binds to loopback. Never expose it through a tunnel. The local role buttons intentionally give access without passwords.

## Walk through both roles

1. Choose **Request blood → Try as donor**. Pick a centre, group, quantity and a future date. Submit and check the pending request under **My activity**.
2. Sign out. Choose **Sign in → Try as staff**. Review the request, approve it and open the home page to see it on the board.
3. Sign out. Choose a card, **Book a visit → Try as donor**, and confirm a time. Check or cancel it in **My activity**. To test independent users, create separate accounts with fictional usernames.
4. At the **Staff desk**, mark past visits as attended or missed. Closing a request cancels its future visits. Pending and expired requests stay off the public board.
5. Receive two lots of O+ with different expiry dates, then issue units. Inspect **Recent movements**. Stock uses the earliest unexpired lot first. An insufficient balance rolls back the whole issue.

Dates use India time. The demo schedule has four times per day with three seats per centre per time and one outstanding booking per donor. These are configurable code defaults for testing. Staff must record stock separately. The ledger represents a single shared store.

## Engineering and tests

~~~sh
python -m unittest -v test_portal test_inventory_demo
~~~

- run.py owns the portal, access checks and SQLite transactions. portal/ holds the templates, locally hosted Manrope font (OFL) and original generated illustration.
- The public board shows totals only. Account passwords use Werkzeug password hashing. Forms require session tokens. Team mode requires secure cookies. Login attempts are limited by source address.
- Booking writes serialize capacity checks with BEGIN IMMEDIATE. Unique indexes protect active visits and request replays. inventory_demo.py provides the transactional lot ledger.
- Local data lives in instance/practice.sqlite3 and survives restarts. For a fresh simulation stop the app and move that file to a backup location. The original instance/demo.sqlite3 remains separate. Older MySQL scripts and templates are historical and unused by the portal.
- The browser preview is a separate, local-storage walkthrough. This Python build is the multi-user version.

## Private team testing

Use team:app behind an HTTPS reverse proxy with a persistent SQLite volume and a single deployment instance. The Dockerfile runs Waitress on port 8000 as an unprivileged user. Inject BRIDGE_SECRET (random, at least 32 characters) and BRIDGE_STAFF_PASSWORD (at least 14 characters, required on initial startup) through a secret manager. The initial username is coordinator. Changing the environment password after setup does not rotate the stored hash. Team mode starts without sample requests and refuses a local practice database.

~~~sh
docker build -t bloodbridge .
docker run --rm -p 127.0.0.1:8000:8000 -v bridge-data:/data -e BRIDGE_SECRET -e BRIDGE_STAFF_PASSWORD bloodbridge
~~~

Keep the proxy private. Secure cookies require browser-facing HTTPS. Apply rate limits at the proxy as well. This project has no verified centre integration, identity verification, external notifications, account recovery or clinical screening. Before any real-world pilot, involve a licensed blood centre, validate schedules and operations, and review privacy, consent, retention, backups, monitoring and security. Do not use it for emergency dispatch or transfusion decisions.
