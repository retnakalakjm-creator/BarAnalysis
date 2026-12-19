"""Read-only coverage audit: evidence for choosing the v2 universe and T0/T1/T2 dates.

It reads the database and reports, per symbol: the stored date range, the expected trading sessions from
the calendar, missing expected sessions, unclean stored sessions, usable sessions (the protocol's rule),
delivery coverage, and index coverage. It writes nothing and acquires no data.

Usage:
    python universe_audit.py --db "C:\\Users\\User\\vsa\\vsa.db" --start 2026-01-01 --end 2026-12-08 [--index "NIFTY 50"]
"""
import argparse
import json
import sqlite3

import metrics_v2 as M


def expected_sessions(db, start, end):
    """Trading sessions the calendar expects between start and end: weekdays that are not holidays,
    plus recognised special sessions. Uses the same calendar the engine uses."""
    import pandas as pd
    holidays, _, _ = M._calendar(db, [])
    days = [d for d in pd.bdate_range(start, end).strftime("%Y-%m-%d") if d not in holidays]
    days += [s for s in M.SPECIAL_SESSIONS if start <= s <= end and s not in days]
    return sorted(days)


def audit_symbol(db, symbol, start, end, expected, index_dates):
    # This symbol's latest stored date within the audit window. The common audit end is not used
    # for loading, because a symbol may stop earlier than the window end.
    with sqlite3.connect(db) as c:
        row = c.execute("SELECT MAX(date) FROM bars WHERE symbol = ? AND date <= ?", (symbol, end)).fetchone()
    last_date = row[0] if row else None

    if last_date is None:
        window = None
    else:
        # load_bars still performs the normal calendar and quality checks for this symbol's own last date
        # coverage audit: deliberately reads EVERY stored row (all series) so that non-EQ coverage stays visible
        df = M.load_bars(symbol, last_date, db, primary_scope="ALL")
        window = df[(df["date"] >= start) & (df["date"] <= end)]

    if window is None:
        stored, n = set(), 0
        first_stored = last_stored = None
        unclean_count = usable_count = delivery_count = 0
    else:
        stored = set(window["date"])
        n = len(window)
        first_stored = window["date"].min() if n else None
        last_stored = window["date"].max() if n else None
        unclean_count = int((~window["clean"]).sum())
        usable_count = int(((~window["special"]) & window["clean"]).sum())
        delivery_count = int(window["deliv_qty"].notna().sum())

    missing = [d for d in expected if d not in stored]
    # missing sessions counted only from the symbol's first stored date: sessions before a listing are
    # not counted as gaps. Listing and suspension periods still need the owner's confirmation.
    missing_after_listing = [d for d in missing if first_stored is not None and d >= first_stored]
    # gaps strictly inside the symbol's own stored span: excludes sessions after a delisting or suspension
    # and sessions before a listing. These are the interior gaps that need a decision (data gap or no trade).
    interior = [d for d in missing if first_stored is not None and last_stored is not None
                and first_stored <= d <= last_stored]

    index_coverage = (
        round(100.0 * len([d for d in expected if d in index_dates]) / len(expected), 2)
        if index_dates is not None and expected else None
    )

    return {
        "symbol": symbol,
        "stored_sessions": int(n),
        "first_stored": first_stored,
        "last_stored": last_stored,
        "expected_sessions": len(expected),
        "missing_expected": len(missing),
        "missing_after_first_stored": len(missing_after_listing),
        "interior_gaps": len(interior),
        "interior_gap_dates_sample": interior[:10],
        "missing_dates_sample": missing_after_listing[:10],
        "unclean_sessions": unclean_count,
        "usable_sessions": usable_count,
        "delivery_coverage_pct": round(100.0 * delivery_count / n, 2) if n else None,
        "index_coverage_of_expected_pct": index_coverage,
    }


def run(db, start, end, index_name=None):
    symbols = [r[0] for r in sqlite3.connect(db).execute("SELECT DISTINCT symbol FROM bars ORDER BY symbol")]
    # Expected sessions stop at the latest session in the store, not at the requested end. Otherwise
    # future dates (for example 15 to 31 December when the store ends on 14 December) count as missing.
    with sqlite3.connect(db) as c:
        latest = c.execute("SELECT MAX(date) FROM bars WHERE date <= ?", (end,)).fetchone()[0]
    expected_end = min(end, latest) if latest else end
    expected = expected_sessions(db, start, expected_end)
    index_dates = None
    if index_name:
        with sqlite3.connect(db) as c:
            index_dates = {r[0] for r in c.execute(
                "SELECT date FROM index_bars WHERE name=? AND date BETWEEN ? AND ?", (index_name, start, end))}
    rows = [audit_symbol(db, s, start, end, expected, index_dates) for s in symbols]
    return {"read_only": True, "window": [start, end], "expected_window_end": expected_end,
            "expected_sessions_in_window": len(expected),
            "index": index_name, "symbols": rows}


def main():
    ap = argparse.ArgumentParser(description="Read-only coverage audit for choosing the v2 universe and dates")
    ap.add_argument("--db", required=True)
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--index", default=None)
    args = ap.parse_args()
    print(json.dumps(run(args.db, args.start, args.end, args.index), indent=2, default=str))


if __name__ == "__main__":
    main()
