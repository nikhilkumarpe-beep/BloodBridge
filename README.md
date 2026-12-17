# BloodBridge

A local inventory simulator built with Flask and SQLite. It records receipts and issues by blood group and lot, with an activity log for each stock change. Use synthetic data only. This single-user demo has no access control, clinical compatibility checks or patient records.

## Run the inventory desk

From the repository root with Python 3.11 or 3.12, use a virtual environment and run:

```sh
python -m pip install "Flask>=3.0,<4"
python run.py
```

Open http://127.0.0.1:5000. No database server or credentials are needed. Stock persists in the Git-ignored file `instance/demo.sqlite3`. Keep the server on loopback.

## Try a stock reconciliation

1. Receive 5 O+ units expiring next month, then 2 more expiring tomorrow.
2. Issue 3 O+ units. The desk uses the nearer expiry first. The activity table shows two deductions and 4 units remain.
3. Try issuing 5 units. The transaction rolls back and the balance stays at 4.

Lots expiring within seven days are highlighted. Expiry dates are inclusive using the server's local date. Expired lots remain visible but cannot be issued. The activity panel displays the latest 20 lot changes in UTC.

## Reliability checks

SQLite acquires a write lock before reading available stock. The operation identifier prevents a repeated form submission from applying the same movement twice. A new form starts a separate operation. Run the isolated tests with `python -m unittest -v test_inventory_demo`. They use temporary databases.

## Legacy project files

The original MySQL application is incomplete in this checkout. Its user model and several registered blueprints are missing. The old launcher is preserved as `legacy_run.py` for reference. The inventory desk uses `inventory_demo.py` and `templates/stock_demo.html` independently of those modules. Donor accounts, requests and notifications are outside this demo.
