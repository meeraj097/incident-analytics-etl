"""Load a versioned incident export into a local analytics warehouse."""
import argparse
import csv
import hashlib
import io
import json
import logging
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COLUMNS = ["ticket", "site", "service", "opened", "resolved", "updated"]
UPSERT = """
INSERT INTO incidents VALUES (?, ?, ?, ?, ?, ?)
ON CONFLICT(ticket) DO UPDATE SET site=excluded.site, service=excluded.service,
opened=excluded.opened, resolved=excluded.resolved, updated=excluded.updated
WHERE excluded.updated > incidents.updated
"""


def utc(value):
    timestamp = datetime.fromisoformat(value)
    if timestamp.utcoffset() is None or timestamp.microsecond:
        raise ValueError("Expected timezone-aware timestamp at whole-second precision")
    return timestamp.astimezone(timezone.utc).isoformat(timespec="seconds")


def normalize(row):
    if None in row or any(value is None for value in row.values()):
        raise ValueError("Wrong field count")
    ticket, site, service, opened, resolved, updated = [row[key].strip() for key in COLUMNS]
    if not all((ticket, site, service)):
        raise ValueError("Missing ticket, site or service")
    opened, updated = utc(opened), utc(updated)
    resolved = utc(resolved) if resolved else None
    if updated < opened or (resolved and not opened <= resolved <= updated):
        raise ValueError("Inconsistent event chronology")
    return ticket, site.upper(), service.lower(), opened, resolved, updated


def load(source, destination):
    # Hash and parse the same byte snapshot, even if the input path changes.
    raw = Path(source).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    rows = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    if rows.fieldnames != COLUMNS:
        raise ValueError(f"Expected CSV header {','.join(COLUMNS)}")
    with closing(sqlite3.connect(destination, timeout=30)) as db, db:
        db.executescript((ROOT / "sql/schema.sql").read_text())
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM batches WHERE digest=?", (digest,)).fetchone():
            return {"status": "already_loaded", "digest": digest}
        seen = rejected = 0
        for row in rows:
            seen += 1
            try:
                values = normalize(row)
                existing = db.execute("SELECT * FROM incidents WHERE ticket=?", (values[0],)).fetchone()
                if existing and existing[-1] == values[-1] and existing != values:
                    raise ValueError("Conflicting payload at the same source version")
                db.execute(UPSERT, values)
            except (ValueError, OverflowError) as exc:
                rejected += 1
                db.execute("INSERT INTO quarantine VALUES (?,?,?,?)", (digest, rows.line_num, str(exc), json.dumps(row)))
        db.execute("INSERT INTO batches(digest,rows_seen,rejected) VALUES (?,?,?)", (digest, seen, rejected))
    return {"status": "loaded", "rows_seen": seen, "rejected": rejected, "digest": digest}


def report(destination):
    with closing(sqlite3.connect(destination)) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute("SELECT * FROM daily_service ORDER BY 1,2,3")]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--db", default="incidents.db")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        logging.info("%s", json.dumps(load(args.source, args.db)))
        print(json.dumps(report(args.db), indent=2))
    except (OSError, sqlite3.Error, ValueError, csv.Error) as exc:
        parser.exit(1, f"Load failed: {exc}\n")
