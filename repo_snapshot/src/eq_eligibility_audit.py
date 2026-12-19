"""EQ eligibility audit: point-in-time, read-only. DIAGNOSTIC ONLY.

This is not a gate. The analysis engine does not call it and does not reject stocks on its output. It describes
the stocks the owner has chosen, so a report can state the sample's characteristics. Its labels describe diagnostic
thresholds, not whether a stock can be analysed. Calibration v2 membership is set by the owner's addendum.

Data quality comes from the engine itself: load_bars() supplies the clean, special, ohlc_valid, volume_valid and
prev_mismatch flags. This audit does not keep a weaker second definition of clean data.

Stages (point-in-time: only data on or before T0 is used):
  1  Series and instrument from the security master. Missing series or instrument is UNVERIFIED.
  2  Last clean, normal close on or before T0 is strictly above 100. No clean close is UNVERIFIED.
  3  Liquidity over the previous 60 normal sessions. Traded value is volume x close, an approximation. A session
     with no stored bar may be a no-trade day or a data gap, and this audit cannot tell which. So while any lookback
     session is absent or unclean, the stage is UNVERIFIED and the approximate figures are for information only.
     Counting absent sessions as zero is not a basis for PASS or FAIL. Source-confirmed no-trade days would be needed.
  4a Restriction from the master. Explicit NONE passes. A blank restriction is UNVERIFIED, never a pass.
     PCA, BE, BZ, GSM and ESM give a threshold-not-met diagnostic; ASM is flagged for review.
  4b Full-session circuit locks, from the price-band file and the engine's ohlc_valid bars. A lock needs a band
     record and a valid OHLC bar on that session. PASS needs both for every lookback session, and no lock. A lock found
     on valid evidence is reported whatever the coverage. A missing or invalid band record or OHLC bar, with no lock
     found, gives UNVERIFIED, and the counts are reported.
  5  Coverage: every normal lookback session has a clean bar with delivery present. Otherwise UNVERIFIED.
  6  Identity: an ISIN is needed. Two stored symbols sharing an ISIN are flagged for consolidation.

Overall labels (diagnostic only):
  DIAGNOSTIC_THRESHOLD_NOT_MET  a stage failed its diagnostic threshold
  DIAGNOSTIC_UNVERIFIED         no failure, but at least one stage lacks the data to decide
  DIAGNOSTIC_REVIEW_FLAG        no failure or gap, but at least one stage flags for review
  DIAGNOSTIC_CLEAR              every stage passed

Usage:
    python eq_eligibility_audit.py --db vsa.db --t0 2026-12-08 [--master master.csv] [--bands bands.csv]
Master CSV columns: symbol,isin,series,instrument,restriction    (restriction: NONE, PCA, BE, BZ, GSM, ESM, ASM)
Bands CSV columns:  symbol,date,lower_limit,upper_limit
"""
import argparse
import csv
import json
import sqlite3
import statistics
from collections import defaultdict

import metrics_v2 as M

LOOKBACK = 60
MIN_TRADED_SESSIONS = 54          # 90% of 60
MIN_AVG_TRADED_VALUE = 1.0e7      # 1 crore
MIN_MEDIAN_TRADED_VALUE = 5.0e6   # 50 lakh
MIN_PRICE_EXCLUSIVE = 100.0
LOCK_TOLERANCE = 0.05
PASS, FAIL, FLAG, UNVERIFIED = "PASS", "FAIL", "FLAG", "UNVERIFIED"
THRESHOLD_RESTRICTIONS = {"PCA", "BE", "BZ", "GSM", "ESM"}   # diagnostic threshold not met
REVIEW_RESTRICTIONS = {"ASM"}                                 # flagged for review


def normal_sessions_upto(db, t0, count):
    """The last `count` normal (non-special, non-holiday) weekdays on or before t0, from the engine calendar."""
    import pandas as pd
    holidays, _, _ = M._calendar(db, [])
    start = (pd.Timestamp(t0) - pd.Timedelta(days=count * 2 + 30)).strftime("%Y-%m-%d")
    days = [d for d in pd.bdate_range(start, t0).strftime("%Y-%m-%d")
            if d not in holidays and d not in M.SPECIAL_SESSIONS]
    return days[-count:]


def load_master(path, snapshot):
    """Blank fields stay None. Nothing is defaulted, because a default would turn missing data into a pass."""
    if not path:
        return None, ["no security master supplied: stages 1, 4a and 6 are UNVERIFIED"]
    rows = {}
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            def field(name):
                v = (r.get(name) or "").strip()
                return v or None
            rows[r["symbol"].strip()] = {
                "isin": field("isin"),
                "series": (field("series") or "").upper() or None,
                "instrument": (field("instrument") or "").lower() or None,
                "restriction": (field("restriction") or "").upper() or None,
            }
    notes = []
    if snapshot:
        notes.append("security master is a single snapshot: classifications are not effective-dated for this run")
    return rows, notes


def load_bands(path):
    if not path:
        return None
    bands = defaultdict(dict)
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            bands[r["symbol"].strip()][r["date"].strip()] = (float(r["lower_limit"]), float(r["upper_limit"]))
    return bands


def load_point_in_time(db, symbol, t0):
    """The engine's bars for this symbol, up to its last stored date on or before t0. The engine's own
    clean, special and quality flags come from load_bars; nothing is recomputed here."""
    with sqlite3.connect(db) as c:
        row = c.execute("SELECT MAX(date) FROM bars WHERE symbol = ? AND date <= ?", (symbol, t0)).fetchone()
    last = row[0] if row else None
    if last is None:
        return None
    # diagnostic audit: reads every stored row so that series and quality are judged, not assumed
    df = M.load_bars(symbol, last, db, primary_scope="ALL")
    return df[df["date"] <= t0]


def lock_kind(bar, limits):
    """'upper', 'lower' or None: a full-session lock needs open, high, low and close at the same limit."""
    if limits is None:
        return None
    lower, upper = limits
    prices = (bar["open"], bar["high"], bar["low"], bar["close"])
    if all(abs(p - upper) <= LOCK_TOLERANCE for p in prices):
        return "upper"
    if all(abs(p - lower) <= LOCK_TOLERANCE for p in prices):
        return "lower"
    return None


def classify(db, symbol, t0, master, bands, lookback_sessions):
    out = {"symbol": symbol, "t0": t0, "stages": {}, "reasons": [], "metrics": {}}
    df = load_point_in_time(db, symbol, t0)
    bars = {} if df is None else {r["date"]: r for r in df.to_dict("records")}

    # Stages 1, 4a and 6: security master. Missing reference data is UNVERIFIED, never a pass.
    if master is None:
        m = None
        out["reasons"].append("no security master supplied")
    else:
        m = master.get(symbol)
        if m is None:
            out["reasons"].append("symbol absent from supplied security master")
    if m is None:
        out["stages"]["1_series_instrument"] = UNVERIFIED
        out["stages"]["4a_restriction"] = UNVERIFIED
        out["stages"]["6_identity"] = UNVERIFIED
    else:
        if m["series"] is None or m["instrument"] is None:
            out["stages"]["1_series_instrument"] = UNVERIFIED
            out["reasons"].append("series or instrument missing from master")
        else:
            ok = m["series"] == "EQ" and m["instrument"] in ("equity", "ordinary equity", "ordinary_equity")
            out["stages"]["1_series_instrument"] = PASS if ok else FAIL
            if not ok:
                out["reasons"].append(f"series {m['series']} instrument {m['instrument']} is not ordinary EQ")
        r = m["restriction"]
        if r is None:
            out["stages"]["4a_restriction"] = UNVERIFIED
            out["reasons"].append("restriction missing from master: not treated as unrestricted")
        elif r == "NONE":
            out["stages"]["4a_restriction"] = PASS
        elif r in THRESHOLD_RESTRICTIONS:
            out["stages"]["4a_restriction"] = FAIL
            out["reasons"].append(f"restriction {r}: diagnostic threshold not met")
        elif r in REVIEW_RESTRICTIONS:
            out["stages"]["4a_restriction"] = FLAG
            out["reasons"].append("ASM: flagged for review")
        else:
            out["stages"]["4a_restriction"] = UNVERIFIED
            out["reasons"].append(f"unrecognised restriction code {r}")
        out["stages"]["6_identity"] = PASS if m["isin"] else UNVERIFIED

    # Stage 2: last clean normal close on or before t0 (engine's clean flag; special sessions excluded)
    usable = sorted((b for b in bars.values() if b["clean"] and not b["special"]), key=lambda b: b["date"])
    if not usable:
        out["stages"]["2_price"] = UNVERIFIED
        out["reasons"].append("no clean normal close on or before T0")
    else:
        last = usable[-1]
        out["metrics"].update({"last_close": last["close"], "last_close_date": last["date"]})
        out["stages"]["2_price"] = PASS if last["close"] > MIN_PRICE_EXCLUSIVE else FAIL
        if out["stages"]["2_price"] == FAIL:
            out["reasons"].append(f"close {last['close']} is not above {MIN_PRICE_EXCLUSIVE}")

    # Stages 3 and 5: lookback. Absent bar = no trade (counted as zero, may also be a data gap).
    # Unclean bar = data not verified, so the liquidity stage is UNVERIFIED rather than FAIL.
    values, traded, unclean_days, absent_days, delivery_missing = [], 0, [], [], []
    for d in lookback_sessions:
        b = bars.get(d)
        if b is None:
            absent_days.append(d)
            values.append(0.0)
            continue
        if not b["clean"]:
            unclean_days.append(d)
            continue
        if b["deliv_qty"] is None or b["deliv_qty"] != b["deliv_qty"]:     # None or NaN
            delivery_missing.append(d)
        if b["volume"] and b["volume"] > 0:
            traded += 1
            values.append(float(b["volume"]) * float(b["close"]))
        else:
            values.append(0.0)
    avg = statistics.mean(values) if values else 0.0
    med = statistics.median(values) if values else 0.0
    out["metrics"].update({"avg_traded_value_approx": round(avg, 2), "median_traded_value_approx": round(med, 2),
                           "traded_sessions": traded, "lookback_sessions": len(lookback_sessions),
                           "absent_sessions": len(absent_days), "unclean_sessions": len(unclean_days),
                           "delivery_missing_sessions": len(delivery_missing)})
    if unclean_days or absent_days:
        out["stages"]["3_liquidity"] = UNVERIFIED
        if absent_days:
            out["reasons"].append(f"{len(absent_days)} absent session(s) in lookback: may be no-trade or a data gap; "
                                  "liquidity not verified")
        if unclean_days:
            out["reasons"].append(f"{len(unclean_days)} unclean session(s) in lookback: liquidity not verified")
    else:
        liquid = (avg >= MIN_AVG_TRADED_VALUE and med >= MIN_MEDIAN_TRADED_VALUE and traded >= MIN_TRADED_SESSIONS)
        out["stages"]["3_liquidity"] = PASS if liquid else FAIL
        if not liquid:
            out["reasons"].append("liquidity below diagnostic threshold (approximate traded value)")

    # Stage 4b: circuit locks, from clean bars and the band history
    # Stage 4b. A lock is a price event, so it is judged from the engine's ohlc_valid flag on the session's bar,
    # not the broader clean flag (which also needs valid volume and no previous-close mismatch). A band record alone
    # cannot show that no lock occurred: PASS needs a band record AND a valid OHLC bar for every lookback session.
    # A lock found on valid evidence is reported whatever the coverage.
    # The OHLC count is a fact about the bars, so it is computed whether or not a band file exists.
    ohlc_bad = [d for d in lookback_sessions if d not in bars or not bars[d]["ohlc_valid"]]
    if bands is None:
        out["stages"]["4b_circuit_locks"] = UNVERIFIED
        out["metrics"].update({"band_records_missing": len(lookback_sessions),
                               "ohlc_missing_or_invalid": len(ohlc_bad),
                               "full_session_locks": None})
    else:
        sym_bands = bands.get(symbol, {})
        band_missing = [d for d in lookback_sessions if d not in sym_bands]
        locks = sum(1 for d in lookback_sessions
                    if d in bars and bars[d]["ohlc_valid"] and d in sym_bands and lock_kind(bars[d], sym_bands[d]))
        out["metrics"].update({"full_session_locks": locks, "band_records_missing": len(band_missing),
                               "ohlc_missing_or_invalid": len(ohlc_bad)})
        if locks >= 2:
            out["stages"]["4b_circuit_locks"] = FAIL
            out["reasons"].append(f"{locks} full-session circuit locks in lookback: diagnostic threshold not met")
        elif locks == 1:
            out["stages"]["4b_circuit_locks"] = FLAG
            out["reasons"].append("one full-session circuit lock: review")
        elif band_missing or ohlc_bad:
            out["stages"]["4b_circuit_locks"] = UNVERIFIED
            out["reasons"].append(f"lock check incomplete: {len(band_missing)} band record(s) and "
                                  f"{len(ohlc_bad)} OHLC bar(s) missing or invalid; absence of locks not established")
        else:
            out["stages"]["4b_circuit_locks"] = PASS

    # Stage 5: coverage. Absence, unclean bars or missing delivery in the lookback mean UNVERIFIED.
    cov_ok = not absent_days and not unclean_days and not delivery_missing
    out["stages"]["5_coverage"] = PASS if cov_ok else UNVERIFIED
    if not cov_ok:
        out["reasons"].append("lookback coverage incomplete: absent, unclean or delivery-missing sessions")

    out["overall"] = overall(out["stages"])
    return out


def overall(stages):
    values = list(stages.values())
    if FAIL in values:
        return "DIAGNOSTIC_THRESHOLD_NOT_MET"
    if UNVERIFIED in values:
        return "DIAGNOSTIC_UNVERIFIED"
    if FLAG in values:
        return "DIAGNOSTIC_REVIEW_FLAG"
    return "DIAGNOSTIC_CLEAR"


def run(db, t0, master_path=None, bands_path=None, master_is_snapshot=False, symbols=None):
    master, notes = load_master(master_path, master_is_snapshot)
    bands = load_bands(bands_path)
    if bands is None:
        notes.append("no price-band history supplied: stage 4b (circuit locks) is UNVERIFIED")
    notes.append("stage 4b PASS requires a band record for every lookback session; a found lock is reported regardless")
    lookback = normal_sessions_upto(db, t0, LOOKBACK)
    if symbols is None:
        with sqlite3.connect(db) as c:
            symbols = [r[0] for r in c.execute("SELECT DISTINCT symbol FROM bars ORDER BY symbol")]
    results = [classify(db, s, t0, master, bands, lookback) for s in symbols]

    # Stage 6: two stored symbols sharing one ISIN are one security across a ticker change.
    if master:
        by_isin = defaultdict(list)
        for r in results:
            m = master.get(r["symbol"])
            if m and m["isin"]:
                by_isin[m["isin"]].append(r["symbol"])
        for r in results:
            m = master.get(r["symbol"])
            if m and m["isin"] and len(by_isin[m["isin"]]) > 1:
                r["stages"]["6_identity"] = FLAG
                r["reasons"].append("shares ISIN with " + ", ".join(s for s in by_isin[m["isin"]] if s != r["symbol"])
                                    + ": consolidate as one security")
                r["overall"] = overall(r["stages"])

    summary = defaultdict(int)
    for r in results:
        summary[r["overall"]] += 1
    notes.append("diagnostic only: these labels do not decide whether a stock can be analysed")
    return {"read_only": True, "t0": t0, "lookback_window": [lookback[0], lookback[-1]] if lookback else None,
            "caveats": notes, "summary": dict(summary), "symbols": results}


def main():
    ap = argparse.ArgumentParser(description="Point-in-time EQ diagnostic audit (read-only, not a gate)")
    ap.add_argument("--db", required=True)
    ap.add_argument("--t0", required=True, help="selection date; only data on or before it is used")
    ap.add_argument("--master", default=None)
    ap.add_argument("--bands", default=None)
    ap.add_argument("--master-is-snapshot", action="store_true")
    ap.add_argument("--symbols", nargs="*", default=None)
    args = ap.parse_args()
    print(json.dumps(run(args.db, args.t0, args.master, args.bands, args.master_is_snapshot, args.symbols),
                     indent=2, default=str))


if __name__ == "__main__":
    main()
