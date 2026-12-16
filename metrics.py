"""Layer 1: deterministic metric engine.

Computes every number the model receives, from stored bars only.
Uses data up to and including the chosen date. Nothing after it is read.

Direction rule: a session's direction is read from its close against the
previous candle's close: above -> advanced, below -> declined, equal -> unchanged.

Usage:
    python metrics.py SBIN 2026-09-24            # prints JSON
    python metrics.py SBIN 2026-09-24 --compare  # also checks against app.compute
"""
import json
import sqlite3
import sys

import pandas as pd

DB = "vsa.db"
N = 20              # rolling baseline length (sessions or weeks)
MIN_WEEK_SESSIONS = 3


def _none(x):
    """Convert NaN/None/inf to None so the output is clean JSON."""
    if x is None:
        return None
    try:
        if pd.isna(x) or x in (float("inf"), float("-inf")):
            return None
    except (TypeError, ValueError):
        return x
    return float(x) if isinstance(x, (int, float)) else x


def _ratio(value, base):
    if _none(value) is None or _none(base) is None or base == 0:
        return None
    return float(value) / float(base)


def _week_start(d):
    ts = pd.Timestamp(d)
    return (ts - pd.Timedelta(days=ts.weekday())).strftime("%Y-%m-%d")


def load_bars(symbol, day, db=DB):
    with sqlite3.connect(db) as c:
        c.row_factory = sqlite3.Row
        rows = c.execute(
            "SELECT * FROM bars WHERE symbol=? AND date<=? ORDER BY date", (symbol, day)
        ).fetchall()
    df = pd.DataFrame([dict(r) for r in rows])
    if df.empty or df.iloc[-1]["date"] != day:
        raise ValueError(f"no stored session for {symbol} on {day}")
    for col in ["prev_close", "open", "high", "low", "close", "volume", "deliv_qty", "deliv_pct"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["special"] = pd.to_datetime(df["date"]).dt.day_of_week >= 5   # Muhurat / weekend sessions
    df["range"] = df["high"] - df["low"]
    df["dq_pct"] = df["deliv_qty"] / df["volume"].where(df["volume"] > 0) * 100
    return df.reset_index(drop=True)


def _direction(today_close, prev_close):
    if _none(today_close) is None or _none(prev_close) is None:
        return None
    if today_close > prev_close:
        return "advanced"
    if today_close < prev_close:
        return "declined"
    return "unchanged"


def _prior_normal(df, idx, n=N):
    """Last n normal sessions strictly before row idx."""
    hist = df.iloc[:idx]
    return hist[~hist["special"]].tail(n)


def daily_metrics(df):
    idx = len(df) - 1
    t = df.iloc[idx]
    base = _prior_normal(df, idx)
    enough = len(base) >= N

    # previous NORMAL session: Muhurat and weekend sessions are excluded
    prior_rows = df.iloc[:idx]
    normal_prior = prior_rows[~prior_rows["special"]]
    if len(normal_prior):
        prev_n = normal_prior.iloc[-1]
        prev_n_close = prev_n["close"]
        prev_n_date = prev_n["date"]
    else:
        prev_n_close, prev_n_date = None, None

    rng = t["range"]
    m = {
        "date": t["date"],
        "special_session": bool(t["special"]),
        "open": _none(t["open"]), "high": _none(t["high"]),
        "low": _none(t["low"]), "close": _none(t["close"]),
        "prev_close_field": _none(t["prev_close"]),
        "previous_normal_session": prev_n_date,
        "previous_normal_close": _none(prev_n_close),
        "direction": _direction(t["close"], prev_n_close),
        "close_to_close_pct": _none((t["close"] - prev_n_close) / prev_n_close * 100)
        if _none(prev_n_close) is not None else None,
        "gap_pct": _none((t["open"] - prev_n_close) / prev_n_close * 100)
        if _none(prev_n_close) is not None else None,
        "open_to_close_pct": _none((t["close"] - t["open"]) / t["open"] * 100)
        if _none(t["open"]) else None,
        "close_location_pct": _none((t["close"] - t["low"]) / rng * 100) if rng > 0 else None,
    }

    if enough:
        m["spread_ratio"] = _ratio(rng, base["range"].mean())
        m["volume_ratio"] = _ratio(t["volume"], base["volume"].mean())
        m["dly_qty_ratio"] = _ratio(t["deliv_qty"], base["deliv_qty"].mean())
        dq_mean = base["dq_pct"].mean()
        dq_std = base["dq_pct"].std(ddof=1)
        m["dly_pct"] = _none(t["dq_pct"])
        m["dly_pct_median_20"] = _none(base["dq_pct"].median())
        m["dly_pct_zscore"] = _none((t["dq_pct"] - dq_mean) / dq_std) if dq_std and dq_std > 0 else None
        # rolling 20-bar structure, prior sessions only
        hi20, lo20 = base["high"].max(), base["low"].min()
        m["rolling_20_high"] = _none(hi20)
        m["rolling_20_low"] = _none(lo20)
        m["broke_20_high"] = bool(t["high"] > hi20)
        m["broke_20_low"] = bool(t["low"] < lo20)
        m["closed_above_20_high"] = bool(t["close"] > hi20)
        m["closed_below_20_low"] = bool(t["close"] < lo20)
    else:
        for k in ["spread_ratio", "volume_ratio", "dly_qty_ratio", "dly_pct", "dly_pct_median_20",
                  "dly_pct_zscore", "rolling_20_high", "rolling_20_low", "broke_20_high",
                  "broke_20_low", "closed_above_20_high", "closed_below_20_low"]:
            m[k] = None
    m["baseline_sessions_used"] = len(base)
    return m


def weekly_metrics(df, holidays=frozenset()):
    today = df.iloc[-1]["date"]
    cur_week = _week_start(today)
    d = df[~df["special"]].copy()
    d["week"] = d["date"].apply(_week_start)

    weeks = []
    for wk, g in d.groupby("week", sort=True):
        g = g.sort_values("date")
        vol = g["volume"].sum()
        dq = g["deliv_qty"].sum() if g["deliv_qty"].notna().all() else None
        weeks.append({
            "week": wk, "n": len(g),
            "high": g["high"].max(), "low": g["low"].min(),
            "close": g["close"].iloc[-1], "prev_close": g["prev_close"].iloc[0],
            "range": g["high"].max() - g["low"].min(), "volume": vol, "deliv_qty": dq,
            "dly_pct": dq / vol * 100 if (dq is not None and vol > 0) else None,
        })
    wt = pd.DataFrame(weeks)
    cur = wt[wt["week"] == cur_week]
    if cur.empty:
        return {"week_start": cur_week, "week_status": "unavailable"}
    cur = cur.iloc[0]

    # complete = the week's Friday has passed, or every remaining weekday is a marked holiday
    tday = pd.Timestamp(today)
    friday = pd.Timestamp(cur_week) + pd.Timedelta(days=4)
    if tday >= friday:
        status = "complete"
    else:
        rest = pd.bdate_range(tday + pd.Timedelta(days=1), friday)
        status = ("complete" if len(rest) and all(x.strftime("%Y-%m-%d") in holidays for x in rest)
                  else "week to date")
    partial = status == "week to date"

    prior_all = wt[(wt["week"] < cur_week) & (wt["n"] >= MIN_WEEK_SESSIONS)]
    prior = prior_all.tail(N)
    enough = len(prior) >= N
    prev = prior.iloc[-1] if len(prior) else None

    rng = cur["range"]
    w = {
        "week_start": cur_week,
        "week_status": status,
        "week_sessions": int(cur["n"]),
        "week_high": _none(cur["high"]), "week_low": _none(cur["low"]),
        "week_close": _none(cur["close"]),
        "week_result_pct": _none((cur["close"] - cur["prev_close"]) / cur["prev_close"] * 100),
        "week_close_location_pct": _none((cur["close"] - cur["low"]) / rng * 100) if rng > 0 else None,
        "week_dly_pct": _none(cur["dly_pct"]),
        "prior_weeks_used": len(prior),
    }
    if enough and not partial:
        # complete week: week total against the prior 20 week totals
        w["week_range_ratio"] = _ratio(rng, prior["range"].mean())
        w["week_volume_ratio"] = _ratio(cur["volume"], prior["volume"].mean())
        w["week_dly_qty_ratio"] = _ratio(cur["deliv_qty"], prior["deliv_qty"].mean())
        w["week_ratio_basis"] = "week total vs prior 20 week totals"
    elif enough and partial:
        # week to date: average per session against the prior 20 weeks' average per session
        n = cur["n"]
        w["week_range_ratio"] = None   # a partial week's range is not comparable with a full week's
        w["week_volume_ratio"] = _ratio(cur["volume"] / n, (prior["volume"] / prior["n"]).mean())
        w["week_dly_qty_ratio"] = _ratio(cur["deliv_qty"] / n, (prior["deliv_qty"] / prior["n"]).mean())
        w["week_ratio_basis"] = "average per session vs prior 20 weeks' average per session (week to date)"
    else:
        for k in ["week_range_ratio", "week_volume_ratio", "week_dly_qty_ratio"]:
            w[k] = None
        w["week_ratio_basis"] = "Unavailable: fewer than 20 prior comparable weeks"
    w["week_dly_pct_median_20"] = _none(prior["dly_pct"].median()) if enough else None

    if prev is not None:
        w["prior_week_high"] = _none(prev["high"])
        w["prior_week_low"] = _none(prev["low"])
        w["breached_prior_week_high"] = bool(cur["high"] > prev["high"])
        w["breached_prior_week_low"] = bool(cur["low"] < prev["low"])
        w["closed_above_prior_week_low"] = bool(cur["close"] > prev["low"])
        w["closed_below_prior_week_low"] = bool(cur["close"] < prev["low"])
        w["week_high_vs_prior"] = ("higher" if cur["high"] > prev["high"]
                                   else "lower" if cur["high"] < prev["high"] else "equal")
        w["week_low_vs_prior"] = ("higher" if cur["low"] > prev["low"]
                                  else "lower" if cur["low"] < prev["low"] else "equal")
    else:
        for k in ["prior_week_high", "prior_week_low", "breached_prior_week_high", "breached_prior_week_low",
                  "closed_above_prior_week_low", "closed_below_prior_week_low", "week_high_vs_prior",
                  "week_low_vs_prior"]:
            w[k] = None

    w["week_direction"] = _direction(cur["close"], prev["close"]) if prev is not None else None
    return w


def compute_layer1(symbol, day, db=DB):
    df = load_bars(symbol, day, db)
    try:
        with sqlite3.connect(db) as c:
            hol = frozenset(r[0] for r in c.execute("SELECT date FROM holidays"))
    except sqlite3.OperationalError:
        hol = frozenset()   # no holidays table yet
    return {"symbol": symbol, "daily": daily_metrics(df), "weekly": weekly_metrics(df, hol)}


def compare_with_app(symbol, day):
    """Check Layer 1 against the existing app's compute for the shared ratios."""
    import app  # existing app.py in the same folder
    a = app.compute(symbol, day)
    m = compute_layer1(symbol, day)
    d, w = m["daily"], m["weekly"]
    pairs = [
        ("spread_ratio", d.get("spread_ratio"), a.get("spread_ratio")),
        ("volume_ratio", d.get("volume_ratio"), a.get("volume_ratio")),
        ("close_location_pct", d.get("close_location_pct"), a.get("close_loc_pct")),
        ("gap_pct", d.get("gap_pct"), a.get("gap_pct")),
        ("dly_pct", d.get("dly_pct"), a.get("delivery_pct")),
        ("dly_pct_median_20", d.get("dly_pct_median_20"), a.get("delivery_pct_median_20")),
        ("week_range_ratio", w.get("week_range_ratio"), a.get("wk_range_ratio")),
        ("week_volume_ratio", w.get("week_volume_ratio"), a.get("wk_volume_ratio")),
    ]
    rows = []
    for name, mine, theirs in pairs:
        ok = (mine is None and theirs is None) or (
            mine is not None and theirs is not None and abs(float(mine) - float(theirs)) < 0.01)
        rows.append({"metric": name, "layer1": mine, "app": theirs, "match": ok})
    return rows


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("usage: python metrics.py SYMBOL YYYY-MM-DD [--compare]")
        sys.exit(1)
    sym, dte = sys.argv[1], sys.argv[2]
    print(json.dumps(compute_layer1(sym, dte), indent=2, default=str))
    if "--compare" in sys.argv:
        print(json.dumps(compare_with_app(sym, dte), indent=2, default=str))
