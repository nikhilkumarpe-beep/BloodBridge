# BloodBridge

BloodBridge is a student web application for donor registration, blood requests, in-app donor notifications, donation scheduling, and inventory views. It uses Flask, SQLAlchemy and Jinja.

## Local demo

From the repository root, with Python 3.11 or 3.12:

```sh
python -m venv .venv
```

Activate the environment with `source .venv/bin/activate` on macOS or Linux, or `.venv\Scripts\Activate.ps1` on Windows PowerShell. Then run:

```sh
python -m pip install -r requirements.txt
python run.py
```

Open http://127.0.0.1:5000. The launcher creates the local SQLite schema and inventory rows. Create a demo account on the signup page. Use synthetic names and contact details.

## Configuration

The default database is `instance/bloodbridge.db`. For an existing compatible database, set `DATABASE_URL` in the environment. MySQL is optional. Set a stable `SECRET_KEY` to keep sessions valid between restarts. For a separate schema setup step, run `python -m flask --app run init-db`.

## Demo workflow

Register and sign in, submit a blood request, schedule a donation, then check the dashboard and donation history. A second account with a matching blood type and donor opt-in can see the request notification. Scheduling is stored locally and does not book appointments with real blood banks. The contact form does not send external messages.

Run the workflow regression test with `python -m unittest discover -s tests`.
