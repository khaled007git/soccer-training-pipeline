# Soccer Training Data Pipeline

A small Python data pipeline that takes a soccer training log, checks its rows,
and creates a SQLite database and a weekly breakdown. It answers one question:
**How many minutes did I spend on each type of training this week?**

## Run the demo

Requires Python 3.10 or later. No packages or accounts are needed. Open a
terminal in this folder (the one containing pipeline.py), then run:

    python pipeline.py data/sessions.csv
    python -m unittest -v

If your terminal uses python3 instead of python, substitute python3. On
Windows, py also works in place of python.

The included log is synthetic and deliberately contains three bad rows.
The demo reports **10 accepted, 3 rejected**. For the week starting August 31,
2026, the two team sessions add up to **165 minutes**.

## What the pipeline does

1. **Read:** Open a UTF-8 CSV with the exact header shown below.
2. **Validate:** Keep the first valid row for each session ID. Record invalid
   rows separately with the starting line number, reason, and original field
   values as a JSON array.
3. **Load:** Save the valid rows to a SQLite sessions table.
4. **Summarize:** Use SQL to count sessions and sum minutes by category for each
   week (Monday through Sunday).

    session_id,session_date,category,minutes
    S001,2026-08-31,technical,45

Dates use YYYY-MM-DD. Categories are team, technical, conditioning, strength,
or match. Minutes must be a whole number from 1 to 360. Surrounding spaces are
trimmed; categories are case-insensitive. A malformed CSV or incorrect header
stops the run rather than creating misleading outputs.

## Output

The default folder is output/. Use the --output option to choose a different
folder. Use a dedicated folder: rerunning the pipeline replaces the previous
snapshot there rather than adding rows to it.

| File | Contents |
| --- | --- |
| training.sqlite | Valid sessions, one row per unique ID |
| weekly_report.csv | Monday date, category, session count, and total minutes |
| rejects.csv | Rejected CSV rows with line number and explanation |

## Project notes

This is a local batch pipeline. The weekly query is in pipeline.py. It finds
each session's week by taking the upcoming Sunday (or the same day if it is
already Sunday) and subtracting six days. The tests cover that rule across a
year boundary, duplicate IDs, and repeat imports.

A useful next feature would be a command that compares two weeks and reports
which category changed the most.
