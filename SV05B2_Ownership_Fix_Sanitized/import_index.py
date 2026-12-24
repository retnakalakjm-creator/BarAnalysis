"""Load an NSE index history CSV into the index_bars table of vsa.db.

Usage (Command Prompt, from the folder containing vsa.db):
    python import_index.py "NIFTY_50-12-09-2026-to-12-12-2026.csv"
    python import_index.py "NIFTY_50-....csv" --name "NIFTY 50" --db "C:\\Users\\User\\vsa\\vsa.db"

Accepts the NSE download format: a header row with Date, Open, High, Low, Close (extra
columns and stray spaces are ignored), dates like 11-DEC-2026, newest row first.
Re-running with the same file replaces the same rows, so nothing is duplicated.
"""
import argparse
import sqlite3
import sys

import pandas as pd


def read_index_csv(path):
    df = pd.read_csv(path, encoding="utf-8-sig", dtype=str)
    df.columns = [c.strip() for c in df.columns]
    for c in df.columns:
        df[c] = df[c].str.strip()
    if "Date" not in df.columns or "Close" not in df.columns:
        sys.exit(f"Expected Date and Close columns. Found: {list(df.columns)}")
    dates = pd.to_datetime(df["Date"], format="%d-%b-%Y", errors="coerce")
    closes = pd.to_numeric(df["Close"].str.replace(",", ""), errors="coerce")
    bad = dates.isna() | closes.isna()
    if bad.any():
        print("Skipping rows with unreadable date or close:")
        print(df.loc[bad, ["Date", "Close"]].to_string())
    out = pd.DataFrame({"date": dates.dt.strftime("%Y-%m-%d"), "close": closes})[~bad]
    dupes = out["date"].duplicated()
    if dupes.any():
        sys.exit(f"Duplicate dates in the file: {sorted(out.loc[dupes, 'date'])}")
    return out.sort_values("date").reset_index(drop=True)


def store(db, name, rows):
    with sqlite3.connect(db) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS index_bars (
                         name TEXT, date TEXT, close REAL, PRIMARY KEY (name, date))""")
        c.executemany("INSERT OR REPLACE INTO index_bars (name, date, close) VALUES (?,?,?)",
                      [(name, d, float(v)) for d, v in rows])
        c.commit()


def overlap_report(db, dates):
    """Compare index dates with the stock bars in the same window, if bars exist."""
    with sqlite3.connect(db) as c:
        has_bars = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='bars'").fetchone()
        if not has_bars:
            print("No bars table found, so the date overlap was not checked.")
            return
        lo, hi = min(dates), max(dates)
        stock = {r[0] for r in c.execute(
            "SELECT DISTINCT date FROM bars WHERE date BETWEEN ? AND ?", (lo, hi))}
    idx = set(dates)
    only_index = sorted(idx - stock)
    only_stock = sorted(stock - idx)
    print(f"Stock sessions in the window: {len(stock)}; index sessions: {len(idx)}")
    if only_index:
        print(f"Index dates with no stock bar ({len(only_index)}): {only_index}")
        print("  Expected when the stock data ends before these dates.")
    if only_stock:
        print(f"Stock sessions with no index close ({len(only_stock)}): {only_stock}")
        print("  These sessions cannot take part in the beta or the excess return.")


def main():
    ap = argparse.ArgumentParser(description="Import an NSE index history CSV into vsa.db")
    ap.add_argument("csv", help="path to the downloaded index CSV")
    ap.add_argument("--name", default="NIFTY 50", help='index name stored with the rows (default "NIFTY 50")')
    ap.add_argument("--db", default="vsa.db", help="path to vsa.db")
    args = ap.parse_args()

    rows = read_index_csv(args.csv)
    if rows.empty:
        sys.exit("No readable rows in the file.")
    store(args.db, args.name, rows[["date", "close"]].itertuples(index=False))
    print(f"Stored {len(rows)} rows for '{args.name}' from {rows['date'].iloc[0]} to {rows['date'].iloc[-1]}.")
    overlap_report(args.db, list(rows["date"]))


if __name__ == "__main__":
    main()
