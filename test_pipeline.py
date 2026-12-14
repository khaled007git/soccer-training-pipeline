"""Tests for row validation, weekly grouping and repeat imports."""

import csv
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from pipeline import parse_session, run


class ParseSessionTests(unittest.TestCase):
    def test_normalizes_category_and_validates_leap_day(self):
        session = parse_session([" T1 ", "2024-02-29", " Technical ", "030"])
        self.assertEqual((session.session_id, session.category, session.minutes), ("T1", "technical", 30))

    def test_invalid_rows(self):
        cases = [
            (["T1", "2026-01-05"], "wrong number of columns"),
            (["", "2026-01-05", "team", "30"], "session_id"),
            (["T1", "2026-02-30", "team", "30"], "invalid date"),
            (["T1", "20260105", "team", "30"], "invalid date"),
            (["T1", "2026-01-05", "other", "30"], "unknown category"),
            (["T1", "2026-01-05", "team", "3.5"], "whole number"),
            (["T1", "2026-01-05", "team", "0"], "1 to 360"),
            (["T1", "2026-01-05", "team", "361"], "1 to 360"),
        ]
        for row, message in cases:
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, message):
                parse_session(row)


class PipelineTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source = Path(folder.name) / "sessions.csv"
        self.output = Path(folder.name) / "output"

    def write_source(self, rows, header="session_id,session_date,category,minutes"):
        self.source.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")

    def output_csv(self, name):
        with (self.output / name).open(encoding="utf-8", newline="") as output:
            return list(csv.DictReader(output))

    def test_weekly_totals_handle_sunday_monday_and_year_boundary(self):
        self.write_source([
            "S1,2025-12-31,team,60",
            "S2,2026-01-04,team,45",
            "S3,2026-01-04,strength,30",
            "S4,2026-01-05,team,75",
        ])
        self.assertEqual(run(self.source, self.output), (4, 0))
        groups = self.output_csv("weekly_report.csv")
        self.assertEqual(
            [(r["week_start"], r["category"], r["sessions"], r["total_minutes"]) for r in groups],
            [("2025-12-29", "strength", "1", "30"), ("2025-12-29", "team", "2", "105"),
             ("2026-01-05", "team", "1", "75")],
        )

    def test_logs_rejections_including_duplicate_and_keeps_only_valid_rows(self):
        self.write_source([
            "S1,2026-01-05,team,40",
            "S1,2026-01-06,team,50",
            "S2,2026-01-06,team,0",
            "S2,2026-01-07,team,60",
            "S3,2026-01-07,team",
        ])
        self.assertEqual(run(self.source, self.output), (2, 3))
        rejects = self.output_csv("rejects.csv")
        self.assertEqual([entry["line_number"] for entry in rejects], ["3", "4", "6"])
        self.assertEqual(rejects[0]["reason"], "duplicate session_id")
        self.assertEqual(json.loads(rejects[2]["raw_row"]), ["S3", "2026-01-07", "team"])
        with closing(sqlite3.connect(self.output / "training.sqlite")) as connection:
            rows = connection.execute("SELECT session_id, minutes FROM sessions ORDER BY session_id")
            self.assertEqual(rows.fetchall(), [("S1", 40), ("S2", 60)])

    def test_second_run_replaces_snapshot_instead_of_appending(self):
        self.write_source(["S1,2026-01-05,team,40", "S2,2026-01-06,team,50"])
        self.assertEqual(run(self.source, self.output), (2, 0))
        self.write_source(["S3,2026-01-05,team,30"])
        self.assertEqual(run(self.source, self.output), (1, 0))
        self.assertEqual(self.output_csv("weekly_report.csv")[0]["total_minutes"], "30")

    def test_bad_header_leaves_existing_report_untouched(self):
        self.write_source(["S1,2026-01-05,team,40"])
        run(self.source, self.output)
        original = (self.output / "weekly_report.csv").read_bytes()
        self.write_source([], header="invalid")
        with self.assertRaisesRegex(ValueError, "expected header"):
            run(self.source, self.output)
        self.assertEqual((self.output / "weekly_report.csv").read_bytes(), original)

    def test_rejects_input_matching_output(self):
        self.output.mkdir()
        collision = self.output / "weekly_report.csv"
        collision.write_text("preserve me", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "must be separate"):
            run(collision, self.output)
        self.assertEqual(collision.read_text(encoding="utf-8"), "preserve me")

    def test_header_only_input_produces_empty_report(self):
        self.write_source([])
        self.assertEqual(run(self.source, self.output), (0, 0))
        self.assertEqual(self.output_csv("weekly_report.csv"), [])
        self.assertEqual(self.output_csv("rejects.csv"), [])


if __name__ == "__main__":
    unittest.main()
