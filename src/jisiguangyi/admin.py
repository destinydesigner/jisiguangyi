"""Inspect feedback locally through a read-only SQLite connection."""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from .config import database_path, read_config
from .store import TIMESTAMPS


def describe(row: sqlite3.Row, detail: bool = False) -> dict:
    payload = json.loads(row["payload"])
    record = {
        "request_id": row["id"],
        "source": row["owner"],
        "kind": row["kind"],
        "summary": payload["summary"],
        "delivery": row["delivery"],
        "delivery_attempts": row["attempts"],
        "review": "pending" if row["reply"] is None else "responded",
        **{name: row[name] if name in row.keys() else None for name in TIMESTAMPS},
    }
    if detail:
        record.update(payload=payload, response=row["reply"])
    return record


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("path", help="Print the absolute database path")
    listing = commands.add_parser("list", help="List recent requests")
    listing.add_argument("--limit", type=int, default=20)
    commands.add_parser("show", help="Show one request and its reply").add_argument("request_id")
    commands.add_parser("stats", help="Count requests by kind, delivery, and review state")
    args = parser.parse_args()

    try:
        path = database_path(args.config, read_config(args.config))
        if args.command == "path":
            print(path)
            return
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            if args.command == "list":
                if not 1 <= args.limit <= 1000:
                    parser.error("--limit must be between 1 and 1000")
                result = [
                    describe(row) for row in db.execute(
                        "SELECT * FROM requests ORDER BY rowid DESC LIMIT ?", (args.limit,),
                    )
                ]
            elif args.command == "show":
                row = db.execute("SELECT * FROM requests WHERE id = ?", (args.request_id,)).fetchone()
                if row is None:
                    parser.exit(1, "Request not found.\n")
                result = describe(row, detail=True)
            else:
                counts = [
                    dict(row) for row in db.execute("""
                        SELECT kind, delivery,
                               CASE WHEN reply IS NULL THEN 'pending' ELSE 'responded' END AS review,
                               COUNT(*) AS count
                        FROM requests GROUP BY kind, delivery, review ORDER BY kind, delivery, review
                    """)
                ]
                result = {"total": sum(row["count"] for row in counts), "counts": counts}
    except (OSError, sqlite3.Error, ValueError, TypeError):
        parser.exit(1, "Unable to read the database. Check the configuration and database path.\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
