"""Take a consistent SQLite snapshot without copying live WAL files."""

import argparse
import os
import sqlite3
from tempfile import TemporaryDirectory
from contextlib import closing
from pathlib import Path


def snapshot(source: Path, target: Path):
    with closing(
        sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
    ) as live:
        live.execute("SELECT mode FROM environment").fetchone()
        # Keep incomplete copies and SQLite sidecars inside a private directory.
        # Stage on the destination filesystem so publication is a single link.
        with TemporaryDirectory(dir=target.parent, prefix=".snapshot-") as folder:
            staged = Path(folder) / "backup.db"
            staged.touch(mode=0o600, exist_ok=False)
            with closing(sqlite3.connect(staged)) as backup:
                live.backup(backup)
                backup.execute("PRAGMA journal_mode=DELETE")
                backup.execute("PRAGMA secure_delete=ON")
                with backup:
                    backup.execute("DELETE FROM logins")
                    backup.execute("DELETE FROM attempts")
                if (
                    backup.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
                    or backup.execute("PRAGMA foreign_key_check").fetchone()
                ):
                    raise RuntimeError("Snapshot failed verification")
            # Never replace a concurrent writer's verified snapshot.
            os.link(staged, target)


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("source", type=Path)
    args.add_argument("target", type=Path)
    options = args.parse_args()
    snapshot(options.source, options.target)
    print("Snapshot verified")
