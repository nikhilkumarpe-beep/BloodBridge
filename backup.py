"""Take a consistent SQLite snapshot without copying live WAL files."""

import argparse
import os
import sqlite3
from contextlib import closing
from pathlib import Path


def snapshot(source: Path, target: Path):
    with closing(
        sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
    ) as live:
        live.execute("SELECT mode FROM environment").fetchone()
        os.close(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        try:
            with closing(sqlite3.connect(target)) as backup:
                live.backup(backup)
                backup.execute("PRAGMA journal_mode=DELETE")
                with backup:
                    backup.execute("DELETE FROM logins")
                    backup.execute("DELETE FROM attempts")
                if (
                    backup.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
                    or backup.execute("PRAGMA foreign_key_check").fetchone()
                ):
                    raise RuntimeError("Snapshot failed verification")
        except Exception:
            target.unlink(missing_ok=True)
            raise


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("source", type=Path)
    args.add_argument("target", type=Path)
    options = args.parse_args()
    snapshot(options.source, options.target)
    print("Snapshot verified")
