# NammaPulse

A Bengaluru blood donation coordination app built with Python, Flask, SQLite and vanilla JavaScript. Donors can browse open requests without publishing contact details. Staff review requests, manage visits and record inventory movements.

**Practice environment only.** All six centres are fictional. Use sample data. A booking is a visit, never a guarantee of blood availability, eligibility or compatibility. No messages are sent to donors or hospitals.

![NammaPulse request board](docs/board.jpg)

## Run a donation camp

Select **Sign in → Try as staff → Camps → New camp**. Choose a host name, neighbourhood, future date and seats per hour. Use **Copy camp link** to try an invitation in a separate browser session. The four hourly arrival times run from 09:00 to 12:00 IST. The server serializes bookings and rejects full or expired slots.

A signed-in participant can reserve one arrival time per camp and cancel before it starts. To reschedule, choose **Move to** beside a free future time and confirm. The server checks ownership, the original slot and capacity in one transaction. If someone takes the last seat first, your existing booking stays intact. A successful move keeps the same check-in code.

On camp day a staff member enters the participant's one-use ticket. **Export CSV** gives hourly capacity, registrations, arrivals and remaining check-ins. Tickets, account names and blood groups are excluded. A check-in never credits inventory.

The hosted browser walkthrough uses fictional numbers and local storage. Its simulated morning clock lets reviewers try both roles any time. Use the Python build to test concurrent users. Each installation serves one organisation with a shared staff role. Keep organisations on separate deployments. The camp schedule and general request board have independent capacity, so do not offer the same resources in both. Review access, venue logistics, privacy and cancellation procedures with a licensed partner before real use.

## Run on Windows

Install Python 3.11 or 3.12, extract the ZIP and double-click **Start-NammaPulse.cmd**. First launch downloads dependencies into a local environment. Keep the window open while using the app. Press Ctrl+C to stop.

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
python -m unittest -v test_portal test_inventory_demo test_camps
~~~

- run.py owns the portal, access checks and SQLite transactions. portal/ holds the templates, locally hosted Manrope font (OFL) and hand-coded Bengaluru SVG with a reduced-motion setting.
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

## Operations for a single-host pilot

Use a restricted network for evaluation. Configure DNS and supply HOSTNAME_PUBLIC, BRIDGE_SECRET and BRIDGE_STAFF_PASSWORD outside source control. Run `docker compose up --build -d --wait` to start Caddy and one Waitress container. Caddy terminates HTTPS and overwrites the client IP header. Keep the application port internal with PULSE_CADDY enabled. Public certificate issuance requires reachable DNS and ports 80 and 443. Use a firewall or upstream access control to restrict pilot access. Never use the practice launcher as the server.

- **Availability.** Check /healthz for process health and /readyz for database access and write lock availability. Monitor HTTP 503s. The SQLite WAL files require a local persistent volume. Do not scale this configuration to multiple hosts.
- **Centre configuration.** To replace samples before the first team launch, mount a UTF-8 JSON object mapping neighbourhood names to reviewed centre names and set PULSE_CENTRES to the mounted path inside the container. One centre per area is supported. A change to existing identities requires a reviewed data migration. The copy and demo labelling deliberately remain in practice mode pending partner approval.
- **Scheduling.** Choose Staff desk → Manage times to stop new bookings without cancelling existing appointments. The server checks paused times again when saving. Visit records and recent changes are visible to staff.
- **Recovery.** Run `docker compose exec portal python backup.py /data/team.sqlite3 /data/snapshot-001.sqlite3` with a new filename each time. Snapshots exclude active sessions and login attempts. Move verified snapshots to encrypted off-host storage. For a restore, stop writes, preserve the volume including WAL files, then point a new instance at the restored snapshot on a fresh volume. Verify readiness and record counts before switching traffic. Never remove the data volume during an upgrade.
- **Session handling.** Signing out invalidates the server-side session. Sessions expire after eight hours. Keep keys out of logs and rotate them after a suspected compromise.
- **User experience.** Explore areas lists current groups per neighbourhood. Saved areas and layout choices stay in the browser. The time picker excludes full and paused appointments.

The GitHub workflow runs unit and concurrency tests, validates the HTTPS configuration, starts a clean team container and takes a verified snapshot. The CI volume is disposable. The browser demonstration and the server have independent data stores.
