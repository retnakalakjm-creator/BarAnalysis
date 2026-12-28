"""Validate MP-03 against the supplied SBIN EQ CSV in a disposable database.

The CSV is converted to the existing COMBINED import shape. The derived
records retain the original row number, file digest and original tokens.
This is a replay validation, not independent verification of the source.
"""
import argparse
import csv
from contextlib import closing
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile

import app
import market_story_interpretive as I
import milestone1 as M
import state_engine as S

DAYS = ("2026-05-08", "2026-05-11", "2026-05-12")
EXPECTED = (
    ("2026-05-08-heavy-down-weak-close", "2026-05-08", "CANDIDATE", 1010.9),
    ("2026-05-08-heavy-down-weak-close", "2026-05-11", "FAILED", 1010.9),
    ("2026-05-11-heavy-down-weak-close", "2026-05-11", "CANDIDATE", 971.1),
    ("2026-05-11-heavy-down-weak-close", "2026-05-12", "CONFIRMED", 971.1),
)
KEYS = ("candidate_id", "event_date", "status", "level")


def derive(src, target):
    digest = hashlib.sha256(src.read_bytes()).hexdigest()
    rows = []
    with src.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for number, raw in enumerate(reader, 2):
            r = {k.strip(): v.strip() for k, v in raw.items()}
            day = datetime.strptime(r["Date"], "%d-%b-%Y").date()
            if day.isoformat() > DAYS[-1]:
                continue
            if r["Symbol"] != "SBIN" or r["Series"] != "EQ":
                raise ValueError("expected SBIN EQ source")
            num = lambda k: r[k].replace(",", "")
            rows.append([r["Symbol"], r["Series"], day.strftime("%d-%b-%Y"),
                         num("Prev Close"), num("Open Price"), num("High Price"),
                         num("Low Price"), num("Close Price"), num("Average Price"),
                         num("Total Traded Quantity"), num("Deliverable Qty"),
                         num("% Dly Qt to Traded Qty"), str(number), digest,
                         json.dumps(raw, ensure_ascii=False)])
    if not rows:
        raise ValueError("empty source")
    with target.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["SYMBOL", "SERIES", "DATE1", "PREV_CLOSE", "OPEN_PRICE",
                    "HIGH_PRICE", "LOW_PRICE", "CLOSE_PRICE", "AVG_PRICE",
                    "TTL_TRD_QNTY", "DELIV_QTY", "DELIV_PER", "ORIGINAL_RECORD",
                    "ORIGINAL_FILE_SHA256", "ORIGINAL_TOKENS"])
        w.writerows(rows)
    return digest, len(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", required=True, type=Path)
    parser.add_argument("--stories", action="store_true", help="print Daily and Weekly previews")
    args = parser.parse_args()
    src = args.csv.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="mp03_sbin_") as folder:
        root = Path(folder)
        derived = root / "SBIN_EQ_derived_through_2026-05-12.csv"
        digest, count = derive(src, derived)
        db = root / "working.db"
        with closing(sqlite3.connect(db)) as c, c:
            c.execute("""CREATE TABLE bars (symbol TEXT,date TEXT,prev_close REAL,open REAL,
                high REAL,low REAL,close REAL,volume REAL,deliv_qty REAL,deliv_pct REAL,
                PRIMARY KEY(symbol,date))""")
        M.migrate_schema(db)
        imported = M.ingest_file(db, derived, "SBIN_DERIVED_PREVIEW", primary_scope="EQ")
        print("Original SHA256", digest, "derived rows", count, "import", imported, flush=True)
        for day in DAYS:
            _, events = S.replay(db, "SBIN", day, primary_scope="EQ")
            actual = tuple(tuple(e[k] for k in KEYS) for e in events)
            expected = tuple(e for e in EXPECTED if e[1] <= day)
            if actual != expected:
                raise AssertionError(f"{day}: unexpected lifecycle {actual!r}")
            first = S.persist_event_run(db, "SBIN", day, events)
            repeat = S.persist_event_run(db, "SBIN", day, events)
            if repeat["event_run"] != "unchanged":
                raise AssertionError(f"{day}: repeated journal write changed")
            with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as c:
                c.row_factory = sqlite3.Row
                c.execute("BEGIN")
                S.verify_active_replay(c, "SBIN", day, events)
                facts = app.capture_story_on(c, "SBIN", day)
                for view in ("daily", "weekly"):
                    text = I.render(facts, view)
                    I.validate(text, facts, view)
                    if args.stories:
                        print(f"\\n{day} {view}\\n{text}", flush=True)
                if c.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise AssertionError("database integrity check failed")
                c.rollback()
            print(day, "PASS", "events", len(events), "journal", first["event_run"],
                  "repeat", repeat["event_run"], flush=True)
    print("PASS: real SBIN replay, journal parity, repeat and cutoff checks.")


if __name__ == "__main__":
    main()
