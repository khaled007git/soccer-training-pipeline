"""Validate soccer training logs and summarize them with SQLite."""

import argparse
import csv
import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from pathlib import Path

FIELDS = ("session_id", "session_date", "category", "minutes")
CATEGORIES = {"team", "technical", "conditioning", "strength", "match"}
WEEKLY_QUERY = """
SELECT date(session_date, 'weekday 0', '-6 days') AS week_start,
       category,
       COUNT(*) AS sessions,
       SUM(minutes) AS total_minutes
FROM sessions
GROUP BY week_start, category
ORDER BY week_start, category
"""


@dataclass(frozen=True)
class Session:
    """A validated training session."""

    session_id: str
    session_date: str
    category: str
    minutes: int


def parse_session(fields):
    """Return a valid session or raise ValueError with the first issue."""
    if len(fields) != len(FIELDS):
        raise ValueError("wrong number of columns")

    session_id, raw_date, category, raw_minutes = (value.strip() for value in fields)
    if not session_id:
        raise ValueError("session_id is required")

    try:
        parsed_date = date.fromisoformat(raw_date)
    except ValueError:
        raise ValueError("invalid date; use YYYY-MM-DD") from None
    if parsed_date.isoformat() != raw_date:
        raise ValueError("invalid date; use YYYY-MM-DD")

    category = category.lower()
    if category not in CATEGORIES:
        raise ValueError("unknown category")

    if not raw_minutes.isascii() or not raw_minutes.isdecimal():
        raise ValueError("minutes must be a positive whole number")
    # Check length first so even oversized integer strings are handled as rejects.
    if len(raw_minutes.lstrip("0")) > 3:
        raise ValueError("minutes must be from 1 to 360")
    minutes = int(raw_minutes.lstrip("0") or "0")
    if not 1 <= minutes <= 360:
        raise ValueError("minutes must be from 1 to 360")

    return Session(session_id, raw_date, category, minutes)


def read_sessions(input_path):
    """Return valid sessions and rejected rows with their starting line numbers."""
    sessions = []
    rejects = []
    accepted_ids = set()
    with input_path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.reader(source, strict=True)
        if next(reader, None) != list(FIELDS):
            raise ValueError(f"expected header: {','.join(FIELDS)}")
        while True:
            line_number = reader.line_num + 1
            row = next(reader, None)
            if row is None:
                break
            try:
                session = parse_session(row)
                if session.session_id in accepted_ids:
                    raise ValueError("duplicate session_id")
            except ValueError as error:
                rejects.append((line_number, str(error), json.dumps(row)))
            else:
                accepted_ids.add(session.session_id)
                sessions.append(session)

    return sessions, rejects


def write_database(database_path, sessions):
    """Replace the sessions table contents and return the weekly report rows."""
    with closing(sqlite3.connect(database_path)) as connection, connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY NOT NULL,
                session_date TEXT NOT NULL,
                category TEXT NOT NULL,
                minutes INTEGER NOT NULL CHECK (minutes BETWEEN 1 AND 360)
            )
        """)
        connection.execute("DELETE FROM sessions")
        connection.executemany(
            "INSERT INTO sessions VALUES (?, ?, ?, ?)",
            (
                (session.session_id, session.session_date, session.category, session.minutes)
                for session in sessions
            ),
        )
        return connection.execute(WEEKLY_QUERY).fetchall()


def write_csv(path, header, rows):
    """Write one header and zero or more rows as UTF-8 CSV."""
    with path.open("w", encoding="utf-8", newline="") as target:
        writer = csv.writer(target)
        writer.writerow(header)
        writer.writerows(rows)


def run(input_path, output_dir):
    """Build a SQLite snapshot, a weekly report and a reject log."""
    database = output_dir / "training.sqlite"
    weekly_report = output_dir / "weekly_report.csv"
    reject_log = output_dir / "rejects.csv"
    for output in (database, weekly_report, reject_log):
        if input_path.resolve() == output.resolve():
            raise ValueError("input CSV must be separate from the generated files")

    # Read before creating outputs so a malformed source does not clear a snapshot.
    sessions, rejects = read_sessions(input_path)
    output_dir.mkdir(parents=True, exist_ok=True)
    weekly_rows = write_database(database, sessions)
    write_csv(weekly_report, ("week_start", "category", "sessions", "total_minutes"), weekly_rows)
    write_csv(reject_log, ("line_number", "reason", "raw_row"), rejects)
    return len(sessions), len(rejects)


def main():
    """Read command-line options and build a training snapshot."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_csv", type=Path, help="training log to import")
    parser.add_argument("--output", type=Path, default=Path("output"), help="generated files folder")
    args = parser.parse_args()
    try:
        accepted, rejected = run(args.input_csv, args.output)
    except (OSError, ValueError, csv.Error, sqlite3.Error) as error:
        parser.error(str(error))
    print(f"Accepted {accepted} | Rejected {rejected}")
    print(f"SQLite database, weekly report and reject log: {args.output}")


if __name__ == "__main__":
    main()
