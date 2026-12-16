import os, sqlite3, io, zipfile, re
import pandas as pd
import requests
from datetime import date, datetime
from flask import Flask, request, render_template_string, redirect, url_for, flash, get_flashed_messages

DB = "vsa.db"
BASELINE_N = 20          # prior comparable sessions (daily) or weeks (weekly)
MIN_WEEK_SESSIONS = 3    # a week is comparable if it has at least this many normal sessions
app = Flask(__name__)
app.secret_key = os.urandom(24)

# Column names seen in NSE bhavcopy / quote exports (old and new formats)
COLS = {
    "symbol": ["TckrSymb", "SYMBOL", "Symbol"],
    "series": ["SctySrs", "SERIES", "Series"],
    "date": ["BizDt", "TradDt", "DATE1", "Date", "DATE"],
    "prev_close": ["PrvsClsgPric", "PREV_CLOSE", "Prev Close"],
    "open": ["OpnPric", "OPEN_PRICE", "OPEN", "Open Price"],
    "high": ["HghPric", "HIGH_PRICE", "HIGH", "High Price"],
    "low": ["LwPric", "LOW_PRICE", "LOW", "Low Price"],
    "close": ["ClsPric", "CLOSE_PRICE", "CLOSE", "Close Price"],
    "volume": ["TtlTradgVol", "TTL_TRD_QNTY", "Total Traded Quantity"],
    "deliv_qty": ["DELIV_QTY", "Deliverable Qty"],
    "deliv_pct": ["DELIV_PER", "% Dly Qt to Traded Qty"],
}

# Symbols to hide in addition to the name rules below. Add any ETF or non-equity name you see.
EXCLUDE = {"LIQUIDBEES"}

def is_equity(symbol):
    s = (symbol or "").upper().strip()
    if not s or s in EXCLUDE:
        return False
    if s.endswith(("BEES", "ETF", "IETF")):
        return False
    return True

# ---------- database ----------
def conn():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c

def init_db():
    with conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS bars (
            symbol TEXT, date TEXT, prev_close REAL, open REAL, high REAL,
            low REAL, close REAL, volume REAL, deliv_qty REAL, deliv_pct REAL,
            PRIMARY KEY (symbol, date));
        CREATE TABLE IF NOT EXISTS holidays (date TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, date TEXT,
            created TEXT, text TEXT);
        """)

# ---------- ingest ----------
def pick(df, key):
    for name in COLS[key]:
        if name in df.columns:
            return name
    return None

def num(s):
    return pd.to_numeric(s.astype(str).str.replace(",", "").str.strip(), errors="coerce")

def ingest(file):
    df = pd.read_csv(file, encoding="utf-8-sig", dtype=str)
    df.columns = [c.strip() for c in df.columns]
    df = df.apply(lambda s: s.str.strip())
    m = {k: pick(df, k) for k in COLS}
    required = ["symbol", "date", "prev_close", "open", "high", "low", "close", "volume"]
    missing = [k for k in required if not m[k]]
    if missing:
        raise ValueError(f"missing columns {missing}")
    if not m["series"]:
        raise ValueError("no series column found, so non-equity rows cannot be filtered")
    df = df[df[m["series"]].str.upper() == "EQ"]
    out = pd.DataFrame({
        "symbol": df[m["symbol"]],
        "date": pd.to_datetime(df[m["date"]], dayfirst=False, errors="coerce").dt.strftime("%Y-%m-%d"),
        "prev_close": num(df[m["prev_close"]]),
        "open": num(df[m["open"]]),
        "high": num(df[m["high"]]),
        "low": num(df[m["low"]]),
        "close": num(df[m["close"]]),
        "volume": num(df[m["volume"]]),
        "deliv_qty": num(df[m["deliv_qty"]]) if m["deliv_qty"] else None,
        "deliv_pct": num(df[m["deliv_pct"]]) if m["deliv_pct"] else None,
    })
    out = out[out["symbol"].apply(is_equity)]
    out = out.dropna(subset=["date", "close", "prev_close"])
    out = out.astype(object).where(out.notna(), None)
    rows = [tuple(r) for r in out.itertuples(index=False)]
    with conn() as c:
        c.executemany("""
            INSERT INTO bars VALUES (?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(symbol, date) DO UPDATE SET
                prev_close=excluded.prev_close, open=excluded.open, high=excluded.high,
                low=excluded.low, close=excluded.close, volume=excluded.volume,
                deliv_qty=COALESCE(excluded.deliv_qty, bars.deliv_qty),
                deliv_pct=COALESCE(excluded.deliv_pct, bars.deliv_pct)
        """, rows)
    return len(rows)

def missing_days():
    with conn() as c:
        have = {r[0] for r in c.execute("SELECT DISTINCT date FROM bars")}
        hol = {r[0] for r in c.execute("SELECT date FROM holidays")}
    if not have:
        return []
    end = min(max(have), date.today().isoformat())
    days = pd.bdate_range(min(have), end).strftime("%Y-%m-%d")
    return [d for d in days if d not in have and d not in hol]

# ---------- helpers ----------
def unavail(x):
    return x is None or (isinstance(x, float) and pd.isna(x))

def safe_div(a, b):
    if unavail(a) or unavail(b) or b == 0:
        return None
    return a / b

def fmt_or_na(x, suffix=""):
    return "Unavailable" if unavail(x) else f"{x:,.2f}{suffix}"

def fmt(v):
    if unavail(v):
        return "Unavailable"
    if isinstance(v, float):
        return f"{v:,.2f}"
    return str(v)

def money(x):
    return "Unavailable" if unavail(x) else f"₹{x:,.2f}"

def ratio_txt(x):
    return "Unavailable" if unavail(x) else f"{x:.2f}×"

def effort_label(v):
    if v > 2.5:
        return "heavy"
    if v >= 1.5:
        return "elevated"
    if v > 0.8:
        return "normal"
    return "light"

def result_label(r):
    a = abs(r)
    if a >= 1.0:
        return "decisive result"
    if a < 0.5:
        return "little result"
    return "modest result"

def week_start_of(d):
    dt = pd.Timestamp(d)
    return (dt - pd.Timedelta(days=dt.weekday())).strftime("%Y-%m-%d")

def week_label(first, last):
    a, b = pd.Timestamp(first), pd.Timestamp(last)
    if a.year == b.year and a.month == b.month:
        return f"{a.day} to {b.day} {b.strftime('%b %Y')}"
    if a.year == b.year:
        return f"{a.day} {a.strftime('%b')} to {b.day} {b.strftime('%b %Y')}"
    return f"{a.day} {a.strftime('%b %Y')} to {b.day} {b.strftime('%b %Y')}"

LABELS = {
    "wk_start": "Week starts (Monday)",
    "wk_status": "Week status",
    "wk_sessions": "Sessions in week",
    "wk_open": "Week open",
    "wk_high": "Week high",
    "wk_low": "Week low",
    "wk_close": "Week close",
    "wk_prev_close": "Previous week close",
    "wk_result_pct": "Week result (%)",
    "wk_close_loc_pct": "Week close within range (%)",
    "wk_range_ratio": "Week range vs prior 20 weeks (x)",
    "wk_volume_ratio": "Week volume vs prior 20 weeks (x)",
    "wk_delivery_qty_ratio": "Week delivered quantity vs prior 20 weeks (x)",
    "wk_delivery_pct": "Week delivery %",
    "wk_delivery_pct_median_20": "Week delivery % median, prior 20 weeks",
    "wk_baseline_weeks_used": "Prior comparable weeks used",
    "wk_prior_week_start": "Prior week starts",
    "wk_prior_high": "Prior week high",
    "wk_prior_low": "Prior week low",
    "wk_prior_close": "Prior week close",
    "wk_high_vs_prior_week": "Week high vs prior week",
    "wk_low_vs_prior_week": "Week low vs prior week",
    "wk_recent_high_20w": "Highest high, prior 20 weeks",
    "wk_recent_low_20w": "Lowest low, prior 20 weeks",
    "wk_effort_result": "Week effort vs result",
    "wk_previous_weeks": "Previous weeks (up to 3)",
    "wk_title": "Heading",
    "wk_asof": "Week as of",
}

# ---------- daily measures (only data up to the chosen date) ----------
def previous_sessions_text(df, day):
    normal_idx = list(df.index[(~df["special"]) & (df["date"] < day)])[-3:][::-1]
    lines = []
    for idx in normal_idx:
        row = df.iloc[idx]
        hist = df.iloc[:idx]
        hist = hist[~hist["special"]].tail(BASELINE_N)
        rng = row["high"] - row["low"]
        result = (row["close"] / row["prev_close"] - 1) * 100
        cl = (row["close"] - row["low"]) / rng * 100 if rng > 0 else None
        vr = safe_div(row["volume"], hist["volume"].mean()) if len(hist) >= BASELINE_N else None
        lines.append(
            f"{row['date']}: result {result:+.2f}%, close within range {fmt_or_na(cl, '%')}, "
            f"volume vs prior 20 {fmt_or_na(vr, 'x')}, high {row['high']}, low {row['low']}, close {row['close']}")
    return " | ".join(lines) if lines else "Unavailable"

# ---------- weekly measures (only data up to the chosen date) ----------
def week_table(df):
    cols = ["week", "n", "first", "last", "open", "high", "low", "close", "prev_close",
            "range", "volume", "deliv_qty", "deliv_pct"]
    d = df[~df["special"]].copy()
    if d.empty:
        return pd.DataFrame(columns=cols)
    d["week"] = d["date"].apply(week_start_of)
    rows = []
    for wk, g in d.groupby("week", sort=True):
        g = g.sort_values("date")
        hi, lo = g["high"].max(), g["low"].min()
        vol = g["volume"].sum()
        dq = g["deliv_qty"].sum() if g["deliv_qty"].notna().all() else None
        rows.append({
            "week": wk, "n": len(g), "first": g["date"].iloc[0], "last": g["date"].iloc[-1],
            "open": g["open"].iloc[0], "high": hi, "low": lo,
            "close": g["close"].iloc[-1], "prev_close": g["prev_close"].iloc[0],
            "range": hi - lo, "volume": vol, "deliv_qty": dq,
            "deliv_pct": dq / vol * 100 if (dq is not None and vol > 0) else None,
        })
    out = pd.DataFrame(rows, columns=cols)
    out[["deliv_qty", "deliv_pct"]] = out[["deliv_qty", "deliv_pct"]].apply(pd.to_numeric, errors="coerce")
    return out

def week_status(day, cur_week):
    d = pd.Timestamp(day)
    friday = pd.Timestamp(cur_week) + pd.Timedelta(days=4)
    if d >= friday:
        return "complete"
    rest = pd.bdate_range(d + pd.Timedelta(days=1), friday)
    with conn() as c:
        hol = {r[0] for r in c.execute("SELECT date FROM holidays")}
    if len(rest) and all(x.strftime("%Y-%m-%d") in hol for x in rest):
        return "complete"
    return "week to date"

def previous_weeks_text(prior):
    lines = []
    for _, w in prior.tail(3).iloc[::-1].iterrows():
        rng = w["high"] - w["low"]
        cl = (w["close"] - w["low"]) / rng * 100 if rng > 0 else None
        res = (w["close"] / w["prev_close"] - 1) * 100
        lines.append(
            f"week of {w['week']}: result {res:+.2f}%, close within range {fmt_or_na(cl, '%')}, "
            f"high {w['high']}, low {w['low']}, close {w['close']}, "
            f"delivery {fmt_or_na(w['deliv_pct'], '%')}")
    return " | ".join(lines) if lines else "Unavailable"

def daily_summary_text(df, cur_week):
    lines = []
    for pos in range(len(df)):
        row = df.iloc[pos]
        if row["special"] or week_start_of(row["date"]) != cur_week:
            continue
        hist = df.iloc[:pos]
        hist = hist[~hist["special"]].tail(BASELINE_N)
        enough = len(hist) >= BASELINE_N
        rng = row["range"]
        res = (row["close"] / row["prev_close"] - 1) * 100
        cl = (row["close"] - row["low"]) / rng * 100 if rng > 0 else None
        sp = safe_div(rng, hist["range"].mean()) if enough else None
        vr = safe_div(row["volume"], hist["volume"].mean()) if enough else None
        lines.append(
            f"{row['date']}: result {res:+.2f}%, spread {fmt_or_na(sp, 'x')}, "
            f"volume {fmt_or_na(vr, 'x')} vs prior 20 sessions, "
            f"close within range {fmt_or_na(cl, '%')}, delivery {fmt_or_na(row['dq_pct'], '%')}")
    return " | ".join(lines) if lines else "Unavailable"

def weekly_facts(df, day):
    wt = week_table(df)
    cur_week = week_start_of(day)
    cur_rows = wt[wt["week"] == cur_week]
    if cur_rows.empty:
        return {"wk_start": cur_week, "wk_status": "Unavailable"}
    cur = cur_rows.iloc[0]
    prior = wt[(wt["week"] < cur_week) & (wt["n"] >= MIN_WEEK_SESSIONS)].tail(BASELINE_N)
    enough = len(prior) >= BASELINE_N

    def base_ratio(value, col):
        if not enough or unavail(value):
            return None
        return safe_div(value, prior[col].mean())

    med = prior["deliv_pct"].median() if enough else None
    rng = cur["range"]
    f = {
        "wk_start": cur_week,
        "wk_status": week_status(day, cur_week),
        "wk_title": f"Weekly conclusion \u2014 {week_label(cur['first'], cur['last'])} ({int(cur['n'])} sessions)",
        "wk_asof": f"{pd.Timestamp(cur['last']).day} {pd.Timestamp(cur['last']).strftime('%b')}",
        "wk_sessions": int(cur["n"]),
        "wk_open": cur["open"], "wk_high": cur["high"], "wk_low": cur["low"], "wk_close": cur["close"],
        "wk_prev_close": cur["prev_close"],
        "wk_result_pct": (cur["close"] / cur["prev_close"] - 1) * 100,
        "wk_gap_pct": (cur["open"] / cur["prev_close"] - 1) * 100,
        "wk_open_to_close_pct": (cur["close"] / cur["open"] - 1) * 100,
        "wk_close_loc_pct": (cur["close"] - cur["low"]) / rng * 100 if rng > 0 else None,
        "wk_range_ratio": base_ratio(rng, "range"),
        "wk_volume_ratio": base_ratio(cur["volume"], "volume"),
        "wk_delivery_qty_ratio": base_ratio(cur["deliv_qty"], "deliv_qty"),
        "wk_delivery_pct": None if unavail(cur["deliv_pct"]) else cur["deliv_pct"],
        "wk_delivery_pct_median_20": None if unavail(med) else med,
        "wk_baseline_weeks_used": len(prior),
    }
    if len(prior):
        prev = prior.iloc[-1]
        f["wk_prior_week_start"] = prev["week"]
        f["wk_prior_high"] = prev["high"]
        f["wk_prior_low"] = prev["low"]
        f["wk_prior_close"] = prev["close"]
        f["wk_high_vs_prior_week"] = ("higher" if cur["high"] > prev["high"]
                                      else "lower" if cur["high"] < prev["high"] else "equal")
        f["wk_low_vs_prior_week"] = ("higher" if cur["low"] > prev["low"]
                                     else "lower" if cur["low"] < prev["low"] else "equal")
        f["wk_recent_high_20w"] = prior["high"].max()
        f["wk_recent_low_20w"] = prior["low"].min()
    else:
        for k in ["wk_prior_week_start", "wk_prior_high", "wk_prior_low", "wk_prior_close",
                  "wk_high_vs_prior_week", "wk_low_vs_prior_week", "wk_recent_high_20w", "wk_recent_low_20w"]:
            f[k] = None
    v, r = f["wk_volume_ratio"], f["wk_result_pct"]
    f["wk_effort_result"] = "Unavailable" if v is None else f"{effort_label(v)} effort, {result_label(r)}"
    f["wk_previous_weeks"] = previous_weeks_text(prior)
    f["wk_daily_summary"] = daily_summary_text(df, cur_week)
    return f

def compute(symbol, day):
    with conn() as c:
        rows = c.execute("SELECT * FROM bars WHERE symbol=? AND date<=? ORDER BY date",
                         (symbol, day)).fetchall()
    df = pd.DataFrame([dict(r) for r in rows])
    if df.empty or df.iloc[-1]["date"] != day:
        raise ValueError("no stored session for this stock on that date")
    for col in ["prev_close", "open", "high", "low", "close", "volume", "deliv_qty", "deliv_pct"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["special"] = pd.to_datetime(df["date"]).dt.weekday >= 5   # Sunday Muhurat etc.
    df["range"] = df["high"] - df["low"]
    df["dq_pct"] = df["deliv_qty"] / df["volume"].where(df["volume"] > 0) * 100

    t = df.iloc[-1]
    comparable = df.iloc[:-1]
    comparable = comparable[~comparable["special"]]
    base = comparable.tail(BASELINE_N)
    enough = len(base) >= BASELINE_N

    def ratio(value, column):
        if not enough or unavail(value):
            return None
        return safe_div(value, base[column].mean())

    rng = t["range"]
    close_loc = (t["close"] - t["low"]) / rng * 100 if rng > 0 else None
    med = base["dq_pct"].median() if enough else None
    dq_today = t["dq_pct"]

    f = {
        "date": day,
        "special_session": bool(t["special"]),
        "prev_close": t["prev_close"], "open": t["open"], "high": t["high"],
        "low": t["low"], "close": t["close"],
        "result_pct": (t["close"] / t["prev_close"] - 1) * 100,
        "gap_pct": (t["open"] / t["prev_close"] - 1) * 100,
        "close_loc_pct": close_loc,
        "spread_ratio": ratio(rng, "range"),
        "volume_ratio": ratio(t["volume"], "volume"),
        "delivery_qty_ratio": ratio(t["deliv_qty"], "deliv_qty"),
        "delivery_pct": None if unavail(dq_today) else dq_today,
        "delivery_pct_median_20": None if unavail(med) else med,
        "sessions_in_baseline": len(base),
    }

    if len(base):
        f["recent_high"] = base["high"].max()
        f["recent_high_date"] = base.loc[base["high"].idxmax(), "date"]
        f["recent_low"] = base["low"].min()
        f["recent_low_date"] = base.loc[base["low"].idxmin(), "date"]
    else:
        f.update(recent_high=None, recent_high_date=None, recent_low=None, recent_low_date=None)
    f["prev_session_low"] = comparable["low"].iloc[-1] if len(comparable) else None

    v, r = f["volume_ratio"], f["result_pct"]
    f["effort_result"] = "Unavailable" if v is None else f"{effort_label(v)} effort, {result_label(r)}"
    f["previous_sessions"] = previous_sessions_text(df, day)

    f.update(weekly_facts(df, day))
    return f

def daily_table(f):
    p = f.get("delivery_pct")
    m = f.get("delivery_pct_median_20")
    dp = "Unavailable" if unavail(p) else f"{p:.2f}%" + ("" if unavail(m) else f" (prior-20 median {m:.2f}%)")
    cl = f.get("close_loc_pct")
    gap = f.get("gap_pct")
    return [
        ("Previous close", money(f.get("prev_close"))),
        ("Open", money(f.get("open")) + ("" if unavail(gap) else f" (gap {gap:+.2f}%)")),
        ("High / Low", f"{money(f.get('high'))} / {money(f.get('low'))}"),
        ("Close", money(f.get("close"))),
        ("Result", f"{f['result_pct']:+.2f}%"),
        ("Spread vs prior 20", ratio_txt(f.get("spread_ratio"))),
        ("Volume vs prior 20", ratio_txt(f.get("volume_ratio"))),
        ("Close location", "Unavailable" if unavail(cl) else f"{cl:.0f}% from the low"),
        ("Delivered quantity vs prior 20", ratio_txt(f.get("delivery_qty_ratio"))),
        ("Delivery %", dp),
        ("Effort vs result", f.get("effort_result", "Unavailable")),
    ]

# ---------- narrative ----------
PROMPT_KEYS = ["date", "prev_close", "open", "high", "low", "close", "result_pct", "gap_pct",
               "close_loc_pct", "spread_ratio", "volume_ratio", "delivery_qty_ratio",
               "delivery_pct", "delivery_pct_median_20", "recent_high", "recent_low",
               "prev_session_low", "effort_result", "previous_sessions",
               "wk_status", "wk_result_pct", "wk_close_loc_pct", "wk_range_ratio",
               "wk_volume_ratio", "wk_delivery_qty_ratio", "wk_delivery_pct",
               "wk_delivery_pct_median_20", "wk_effort_result", "wk_high_vs_prior_week",
               "wk_low_vs_prior_week", "wk_recent_high_20w", "wk_recent_low_20w",
               "wk_previous_weeks"]

SYSTEM = """You are a ProVSA analyst writing a detailed daily account for one NSE stock, anchored to the weekly frame.
Use only the facts provided. Never invent or infer any price, level, date, cause or future outcome. Never use information from after the session date.
Do not describe any participant as institutional, professional, smart money or retail. The data does not identify participants. Describe activity only.
Do not use rigid labels such as Upthrust, Spring, No Demand, No Supply, Selling Climax or Buying Climax.

Definitions of the facts:
- close_loc_pct and wk_close_loc_pct give the position of the close inside the range: 0% is the low, 100% is the high. Never describe it as a percentage above or below the low. Say the close sits at X% of the day's range. Below 15% is an extremely weak finish near the low. 70% and above is a strong finish near the high. 15% to 70% means no decisive intraday control.
- Direction: compare the session close with the previous session close. Above means price advanced, below means price declined. Never judge direction by candle colour.
- spread_ratio, volume_ratio and delivery_qty_ratio are multiples of the 20-session average, where 1.0 is normal.
- Facts beginning with wk_ describe the current week up to the session date. wk_status "week to date" means the week is not complete.
- Any fact marked Unavailable is missing or not comparable. State that it is unavailable and do not estimate it.
- Use only levels given in the facts.

Rules:
1. Weekly frame first. Open with one or two sentences diagnosing the weekly background as an active markdown, a markup, or a stabilisation range battle, using wk_range_ratio, wk_volume_ratio and wk_effort_result. If those are Unavailable, say so, and describe the weekly background only from wk_high_vs_prior_week and wk_low_vs_prior_week.
2. Daily effort versus result within the weekly context. Describe volume as expansion, contraction or activity. Labels: heavy above 2.5, elevated 1.5 to 2.5, normal 0.8 to 1.5, light below 0.8. If volume expands but price does not progress in the weekly direction, describe that divergence in plain terms. If volume is light and price moves easily, describe a lack of opposing interest, not heavy supply.
3. Sequencing. Use previous_sessions to check whether multi-bar levels are holding or failing against the weekly boundaries.
4. Certainty. Every reading is probable. Never use the words confirm, confirms, confirmed, confirming, confirmation or proves. Use "would be required to support" or "would need to show to challenge".
5. Delivery is context only. Compare delivery_pct only with delivery_pct_median_20, using above or below. Never describe delivery as proof of buying or selling.
6. Volume is activity only. Never use the words buyers, sellers, buying pressure, selling pressure, dominated or in control about volume or the session direction.
7. Selling evidence. Write "No selling evidence in the facts." only if the session result is not downward, or the close is not in the lower 15% of the day's range. A downward session with volume above normal and a close in the lower part of the range is selling activity, and must be described as such.
8. Market state precedence. If the session breaks the previous session low or closes below a weekly floor, the Market State is "active markdown", probable, pending follow-through, even when the week's range is narrow. Use "stabilisation range battle" only when the session holds the prior levels.
9. Consistency. The Market State must agree with the Background Context and the Reversal Confirmation Status. A continuation reading means active markdown, not stabilisation. If the week is still week to date, say so in the Background Context.
10. Levels. Name a weekly floor or ceiling only when a level for it is given in the facts. A higher or lower weekly low or high relative to the prior week is a structural comparison, not a level.
11. Effort wording. Use "easy" or "little resistance" only when volume_ratio is below 1.0. When volume is elevated or heavy, describe the decline as meeting little stall, or as meeting resistance only if the spread and close show a stall. Do not describe a session that closes near its low as meeting resistance.
12. Volume ratios. Quote each session's volume ratio when describing a sequence, and use the labels from rule 2 rather than "light" for any ratio at or above 0.8.
13. Label discipline. Use "heavy" only when the ratio is above 2.5, "elevated" for 1.5 to 2.5, "normal" for 0.8 to 1.5, and "light" below 0.8. Never describe a ratio of 1.5 or lower as heavy or elevated.
14. Distance wording. When stating how far price is from a level, give the figure and the level, for example "1.20 above 975.80". Use "comfortably" or "well" only when the distance is at least 1.0% of the level. Use "just" for distances under 0.5%.
15. Figures. Quote every figure exactly as it appears in the facts. Do not round a ratio, a delivery percentage or a median.
16. Floor and ceiling words. Do not use the words floor, ceiling, support or resistance for a weekly or session boundary unless the facts give that level's price. If no level is given, write "the prior low" or "the prior high" and name its session.
17. Trend vocabulary. Use "continuation" only when the previous sessions show a sequence in that direction. For a single up or down session after a mixed sequence, use "minor reversal attempt" or "minor advance" or "minor decline".
18. Market state and reversal agreement. If the Market State is stabilisation range battle, the Reversal Confirmation Status must describe a minor reversal attempt or a test of the range, not a continuation.
19. Chronology. Narrate the previous sessions oldest first. Count consecutive up or down sessions only from the sessions in previous_sessions, in date order, and stop the count at any session in the opposite direction. Never describe a run of up or down sessions that a session in the opposite direction interrupts.
20. Close position. Never describe the close as above or below the session low in points or percent. Give the close location as a percentage of the range, and use the 15% and 70% bands. The same applies to the weekly close.
21. Baseline labels. Name the baseline in full. For a daily delivery comparison, write "median of the prior 20 sessions". For a weekly comparison, write "median of the prior 20 weeks". Never write "median 20".
22. Range bands. Between 15% and 70%, describe the close as in the lower, middle or upper part of the range. Use "lower 15% band" only for a close location below 15%. The same applies to the weekly close.
23. Named sessions. When a level or a move is attributed to a previous session, give the date. Do not write "during the sequence" or "earlier".
24. Market state agreement. The state named in Background Context must be the same as the Market State line. If the two would differ, use the Market State rule and state the state in Background Context in the same words.
25. Sequence order. When listing previous sessions, write them in ascending date order, for example 19 Nov, then 20 Nov, then 23 Nov. Never list them newest first.
26. Forbidden words. Do not use the words floor or ceiling anywhere in the report. Use "the prior low" or "the prior high" with the date of the session.
27. Direction words. Match the direction word to the sign of the session result. Use "advance" or "rise" for a positive result and "decline" or "fall" for a negative result. Never use "downward movement" or "decline" for a session with a positive result.
28. Proximity. Use "approached" or "stalled near" a level only when the session's low or high is within 0.5% of that level. Otherwise write "did not reach" and give the distance, for example "the low of 1,132.00 stayed 4.10 above the prior low of 1,127.90".
29. Challenge levels. When naming a level that would challenge the state, use a level from the facts and state its session date, and do not describe the challenge level as having been reached unless the session reached it.
30. Strength words. Use "extremely weak" or "extremely strong" only for a close location below 15% or above 85%. Between 15% and 70%, use "lower part", "middle" or "upper part" of the range.
31. Volume phrasing. Describe a session's volume as light, normal or elevated, and say the move occurred "on light volume" or "on elevated volume". Never describe volume as meeting or resisting anything.
32. Market State format. Write the Market State line as the state name, a comma, the word probable, a comma, and "pending follow-through", for example: active markdown, probable, pending follow-through.
33. No headings. Write the three paragraphs without labels or headings such as "Weekly frame:" or "Sequencing:".
34. Self-comparison. Never compare a level with itself. When the current session's low is compared with a prior low, name the session and the distance, for example "the 25 Nov low of 1,132.00 stayed 4.10 above the 23 Nov low of 1,127.90".
35. Interpretation limits. State only what the facts show for each comparison. Do not describe a price band, trend or position beyond the weekly high and low comparisons given in the facts.

Output: plain text only, with no markdown symbols, no tables and no bullet points. Write no more than three paragraphs, covering the weekly frame, the session's effort and result, and the sequencing. Then write the block below, with each labelled line on its own line:

CURRENT STORY
Background Context: the weekly background and the last three normal sessions from previous_sessions, in words.
Aggressive Supply Status: describe selling activity only. If there is no evidence of selling pressure, write exactly: No selling evidence in the facts.
Downside Ease Status: whether price approached the session low, the previous session low or a weekly floor, and whether the downward movement was easy or resisted.
Stopping or Absorption Presence: whether the session stalled near a level, citing the volume and spread ratios.
Reversal Confirmation Status: whether a continuation, a stabilisation or a minor reversal attempt is indicated, and what the next session would need to show.
Market State: one of active markdown, stabilisation range battle, or markup/uptrend, followed by "probable, pending follow-through" unless previous_sessions shows the follow-through has already occurred.

Vary your wording."""


WEEKLY_SYSTEM = """You are a ProVSA analyst writing the weekly conclusion for one NSE stock at the end of a completed week. The conclusion sets the frame for the following week.
Use only the facts. Invent nothing. Use nothing after the week ended. Do not forecast. State what the next week would need to show.
Do not describe any participant as institutional, professional, smart money or retail. Describe activity only.
Do not use rigid labels such as Upthrust, Spring, No Demand, No Supply, Selling Climax, Buying Climax, Squat or Bag Holding.

Facts:
- wk_title: copy it exactly as the first line.
- wk_daily_summary: narrate the sessions in order, one line each.
- wk_close_loc_pct: 0% is the week's low, 100% is its high. Say the close sits at X% of the week's range. Below 15% is a weak weekly finish near the low. 70% and above is a strong finish near the high.
- Weekly ratios compare the week with the prior 20 comparable weeks, where 1.0 is normal. Session ratios compare each session with the prior 20 sessions.
- wk_gap_pct is the opening gap against the previous week's close. wk_open_to_close_pct is the move from the week's open to its close.
- Direction: compare this week's close with the previous week's close. Never judge direction by candle colour.
- wk_delivery_pct: compare only with wk_delivery_pct_median_20, using above or below. Context only.
- Volume is activity only. Never use the words buyers, sellers, buying pressure, selling pressure, dominated or in control about volume.
- Use only levels given in the facts.
- Every reading is probable. Never use the words confirm, confirms, confirmed, confirming, confirmation or proves.
- Plain text only. No markdown symbols and no tables.
Label discipline. Use "heavy" only when the ratio is above 2.5, "elevated" for 1.5 to 2.5, "normal" for 0.8 to 1.5, and "light" below 0.8. Never describe a ratio of 1.5 or lower as heavy or elevated.
Figures. Quote every figure exactly as it appears in the facts, without rounding.
Band wording. Between 15% and 70%, describe the weekly close as in the lower, middle or upper part of the weekly range. Use "lower 15% band" only for a weekly close location below 15%.
Baseline labels. Write "median of the prior 20 weeks" for the weekly delivery median, never "median 20".

Write exactly this structure:

[wk_title]
Measures: one sentence giving the previous week close, the week close, the signed weekly result, the opening gap, the open-to-close move, the weekly range, the close location, the volume and delivered quantity ratios against the prior 20 weeks, and the delivery % against its median.
Effort versus result: one sentence naming the verdict, using the labels heavy above 2.5, elevated 1.5 to 2.5, normal 0.8 to 1.5 and light below 0.8.
How the week developed: one line per session, in order, in this form: date | result | spread | volume | close within range | read. The read is at most 12 words.
Key distinction: one or two sentences on the most important difference in the week, such as the gap against the intraday move, or lower prices accepted on falling effort.
Lifecycle: one sentence on whether the previous week's signals held or failed, using wk_previous_weeks only. If it is Unavailable, say so.
Weekly ProVSA reading: one or two sentences giving the weekly verdict, marked as probable.
Current story as of [wk_asof]:
Background Context: the prior weeks' structure in words.
Supply/Demand: describe selling activity only, or write exactly: No selling evidence in the facts.
Market State: one of active markdown, stabilisation range battle, or markup/uptrend, followed by "probable, pending follow-through" unless the facts show the follow-through has occurred.
Triggers for the next week:
Would be required to support: a price level, a volume threshold and a close position, using only levels in the facts.
Would challenge: a price level, a volume threshold and a close position, using only levels in the facts.

Keep the whole account under 350 words."""

def build_prompt(symbol, f, avoid, keys):
    lines = []
    for k in keys:
        if k not in f:
            continue
        lines.append(f"{k}: {fmt(f[k])}")
    p = f"Stock: {symbol}\nFacts (the only numbers you may use):\n" + "\n".join(lines)
    if avoid:
        p += "\nForbidden openings: " + " | ".join(avoid)
    return p

def call_gemini(system, prompt):
    key = "AQ.Ab8RN6IWxvz6qA2wins7GMNdrWO5V_N1WtyC45p3jmgd9sYgpg"
    if not key:
        raise RuntimeError("no key set")
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    body = {"systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.7, "maxOutputTokens": 2500}}
    r = requests.post(url, json=body, timeout=60)
    r.raise_for_status()
    return r.json()["candidates"][0]["content"]["parts"][0]["text"]

def call_groq(system, prompt):
    key = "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"
    if not key:
        raise RuntimeError("no key set")
    r = requests.post("https://api.groq.com/openai/v1/chat/completions",
                      headers={"Authorization": f"Bearer {key}"},
                      json={"model": "openai/gpt-oss-120b", "temperature": 0.7, "max_tokens": 2000,
                            "messages": [{"role": "system", "content": system},
                                         {"role": "user", "content": prompt}]},
                      timeout=60)
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]

def call_ollama(system, prompt):
    r = requests.post("http://localhost:11434/api/chat",
                      json={"model": os.getenv("OLLAMA_MODEL", "llama3.1:8b"), "stream": False,
                            "messages": [{"role": "system", "content": system},
                                         {"role": "user", "content": prompt}]},
                      timeout=300)
    r.raise_for_status()
    return r.json()["message"]["content"]

WORD_FIXES = [("confirmation", "follow-through"), ("confirming", "supporting"),
              ("confirmed", "established"), ("confirms", "supports"),
              ("confirm", "support"), ("proves", "indicates")]

def scrub(text):
    # protect the required label so it is not changed
    text = text.replace("Reversal Confirmation Status:", "@@REVLABEL@@")
    for bad, good in WORD_FIXES:
        text = re.sub(r"\b" + bad + r"\b", good, text, flags=re.I)
    return text.replace("@@REVLABEL@@", "Reversal Confirmation Status:")

def write_narrative(symbol, f, avoid, system, keys):
    prompt = build_prompt(symbol, f, avoid, keys)
    errors = []
    for name, fn in [("Groq", call_groq), ("Gemini", call_gemini), ("Ollama", call_ollama)]:
        try:
            text = fn(system, prompt)
            if text and text.strip():
                return scrub(text.strip())
        except Exception as e:
            errors.append(f"{name}: {e}")
    raise RuntimeError("all models failed. " + " | ".join(errors))

# ---------- weekly (separate, on demand) ----------
def weeks_for(symbol):
    """(week_start, last stored date in that week), newest first."""
    with conn() as c:
        rows = c.execute("SELECT date FROM bars WHERE symbol=? ORDER BY date", (symbol,)).fetchall()
    last = {}
    for (d,) in rows:
        last[week_start_of(d)] = d
    return sorted(last.items(), reverse=True)

def cached_week_text(symbol, week):
    with conn() as c:
        row = c.execute("SELECT text FROM reports WHERE symbol=? AND date=? ORDER BY id DESC LIMIT 1",
                        (symbol, f"WEEK:{week}")).fetchone()
    return row["text"] if row else None

def make_week_conclusion(symbol, week, cutoff, regen):
    """Generate the weekly conclusion on demand. Only for completed weeks."""
    f = compute(symbol, cutoff)
    wk_f = {k: v for k, v in f.items() if k.startswith("wk_") and k != "wk_daily_summary"}
    wk_f["wk_daily_summary"] = f.get("wk_daily_summary", "Unavailable")
    if wk_f.get("wk_status") != "complete":
        raise ValueError("this week is not complete yet, so its weekly conclusion cannot be written")
    if not regen:
        cached = cached_week_text(symbol, week)
        if cached:
            return cached
    keys = list(wk_f.keys())
    text = write_narrative(symbol, wk_f, [], WEEKLY_SYSTEM, keys)
    with conn() as c:
        c.execute("INSERT INTO reports(symbol,date,created,text) VALUES(?,?,datetime('now','localtime'),?)",
                  (symbol, f"WEEK:{week}", text))
    return text

# ---------- daily (independent of weekly) ----------
def get_report(symbol, day, regen):
    f = compute(symbol, day)
    if f["special_session"]:
        return ("Special trading session (Muhurat or other non-standard hours). "
                "Volume and spread are not comparable with normal sessions, "
                "so no ProVSA reading is given for this date."), f
    with conn() as c:
        if not regen:
            row = c.execute("SELECT text FROM reports WHERE symbol=? AND date=? ORDER BY id DESC LIMIT 1",
                            (symbol, day)).fetchone()
            if row:
                return row["text"], f
        avoid = [" ".join(r["text"].split()[:6]) for r in
                 c.execute("SELECT text FROM reports WHERE symbol=? AND date NOT LIKE 'WEEK:%' "
                           "ORDER BY id DESC LIMIT 5", (symbol,))]
    text = write_narrative(symbol, f, avoid, SYSTEM, PROMPT_KEYS)
    with conn() as c:
        c.execute("INSERT INTO reports(symbol,date,created,text) VALUES(?,?,datetime('now','localtime'),?)",
                  (symbol, day, text))
    return text, f

# ---------- NSE download ----------
NSE_HOME = "https://www.nseindia.com"
NSE_URL = "https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{}.csv"
NSE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept": "text/csv,*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}

def fetch_nse_day(day):
    """Download one day's sec_bhavdata_full file. Returns rows stored, or None if not published."""
    stamp = datetime.strptime(day, "%Y-%m-%d").strftime("%d%m%Y")
    s = requests.Session()
    s.headers.update(NSE_HEADERS)
    s.get(NSE_HOME, timeout=20)          # sets the cookies NSE expects
    r = s.get(NSE_URL.format(stamp), timeout=60)
    if r.status_code == 404:
        return None                       # not published, usually a market holiday
    r.raise_for_status()
    if "<html" in r.text[:200].lower():
        raise RuntimeError("NSE returned a web page instead of the file")
    return ingest(io.BytesIO(r.content))

def fetch_missing():
    results = []
    for day in missing_days():
        try:
            n = fetch_nse_day(day)
            results.append(f"{day}: " + ("not published (holiday)" if n is None else f"stored {n} rows"))
        except Exception as e:
            results.append(f"{day}: failed ({e})")
    return results

# ---------- web pages ----------
STYLE = """
<style>
body{font-family:Segoe UI,Arial,sans-serif;max-width:860px;margin:24px auto;padding:0 16px;line-height:1.5}
table{border-collapse:collapse;margin:12px 0}td{padding:4px 12px;border-bottom:1px solid #ddd;vertical-align:top}
.report{white-space:pre-wrap;background:#f7f7f7;padding:16px;border-radius:6px}
.err{color:#b00020}.warn{color:#a15c00}
nav a{margin-right:16px}
</style>
"""

PAGE = """
<!doctype html><html><head><meta charset="utf-8"><title>NSE VSA Daily</title>""" + STYLE + """</head><body>
<h2>NSE VSA Daily</h2>
<nav><a href="/">Daily</a><a href="/weekly?symbol={{symbol}}&week={{week}}">Weekly</a></nav>
{% for m in messages %}<p class="err">{{m}}</p>{% endfor %}
<form method="get" action="/">
Stock: <select name="symbol" onchange="this.form.submit()">
{% for s in symbols %}<option {% if s==symbol %}selected{% endif %}>{{s}}</option>{% endfor %}
</select>
Date: <select name="date">
{% for d in dates %}<option {% if d==day %}selected{% endif %}>{{d}}</option>{% endfor %}
</select>
<button>Show</button>
<button name="regen" value="1">Regenerate wording</button>
</form>
{% if missing %}<p class="warn">Trading days missing from your data: {{ missing|join(', ') }}. Upload those files, or mark them as holidays below.</p>{% endif %}
{% if missing %}<form method="post" action="/fetch_missing"><button>Fetch missing days from NSE</button></form>{% endif %}
{% if table %}<table>{% for k,v in table %}<tr><td>{{k}}</td><td>{{v}}</td></tr>{% endfor %}</table>{% endif %}
{% if text %}<div class="report">{{text}}</div>{% endif %}
<hr>
<h3>Upload bhavcopy files</h3>
<form method="post" action="/upload" enctype="multipart/form-data">
<input type="file" name="files" multiple accept=".csv,.zip"> <button>Upload</button>
</form>
<h3>Mark a market holiday</h3>
<form method="post" action="/holiday"><input type="date" name="date"> <button>Add holiday</button></form>
</body></html>
"""

WEEKLY_PAGE = """
<!doctype html><html><head><meta charset="utf-8"><title>NSE VSA Weekly</title>""" + STYLE + """</head><body>
<h2>NSE VSA Weekly</h2>
<nav><a href="/?symbol={{symbol}}">Daily</a><a href="/weekly">Weekly</a></nav>
{% for m in messages %}<p class="err">{{m}}</p>{% endfor %}
<form method="get" action="/weekly">
Stock: <select name="symbol" onchange="this.form.submit()">
{% for s in symbols %}<option {% if s==symbol %}selected{% endif %}>{{s}}</option>{% endfor %}
</select>
Week starting: <select name="week" onchange="this.form.submit()">
{% for w in weeks %}<option {% if w==week %}selected{% endif %}>{{w}}</option>{% endfor %}
</select>
<button>Show facts</button>
</form>
{% if facts %}<table>{% for k,v in facts %}<tr><td>{{k}}</td><td>{{v}}</td></tr>{% endfor %}</table>{% endif %}
<form method="post" action="/weekly/generate">
<input type="hidden" name="symbol" value="{{symbol}}">
<input type="hidden" name="week" value="{{week}}">
<button name="mode" value="generate" {% if not can_generate %}disabled{% endif %}>Generate weekly conclusion</button>
<button name="mode" value="regenerate" {% if not can_generate %}disabled{% endif %}>Regenerate</button>
</form>
{% if text %}<h3>Weekly conclusion</h3><div class="report">{{text}}</div>{% endif %}
</body></html>
"""

def symbol_list():
    with conn() as c:
        return [r[0] for r in c.execute("SELECT DISTINCT symbol FROM bars ORDER BY symbol") if is_equity(r[0])]

@app.route("/")
def index():
    init_db()
    symbols = symbol_list()
    symbol = request.args.get("symbol") or (symbols[0] if symbols else "")
    with conn() as c:
        dates = [r[0] for r in c.execute("SELECT date FROM bars WHERE symbol=? ORDER BY date DESC", (symbol,))]
    day = request.args.get("date")
    if day not in dates:
        day = dates[0] if dates else ""
    week = week_start_of(day) if day else ""
    text, table = None, None
    messages = list(get_flashed_messages())
    if symbol and day:
        try:
            text, f = get_report(symbol, day, bool(request.args.get("regen")))
            if f["sessions_in_baseline"] < BASELINE_N:
                messages.append(f"Only {f['sessions_in_baseline']} prior sessions are stored, so the ratios use a short baseline. Upload earlier bhavcopy files for reliable readings.")
            table = daily_table(f)
        except Exception as e:
            messages.append(f"Could not build report: {e}")
    return render_template_string(PAGE, symbols=symbols, symbol=symbol, dates=dates, day=day, week=week,
                                  text=text, table=table, messages=messages, missing=missing_days())

@app.route("/weekly")
def weekly():
    init_db()
    symbols = symbol_list()
    symbol = request.args.get("symbol") or (symbols[0] if symbols else "")
    weeks = weeks_for(symbol) if symbol else []
    cutoff_map = dict(weeks)
    week_list = [w for w, _ in weeks]
    week = request.args.get("week")
    if week not in cutoff_map:
        week = week_list[0] if week_list else ""
    facts, text, can_generate = None, None, False
    messages = list(get_flashed_messages())
    if symbol and week:
        try:
            f = compute(symbol, cutoff_map[week])
            wk_f = {k: v for k, v in f.items() if k.startswith("wk_") and k != "wk_daily_summary"}
            can_generate = wk_f.get("wk_status") == "complete"
            text = cached_week_text(symbol, week)
            if not can_generate:
                messages.append("This week is not complete yet. The weekly conclusion can be generated once the last session of the week is stored, or the remaining days are marked as holidays.")
            elif text is None:
                messages.append("No weekly conclusion yet for this week. Press Generate.")
            if wk_f.get("wk_baseline_weeks_used", 0) < BASELINE_N:
                messages.append(f"Only {wk_f.get('wk_baseline_weeks_used', 0)} prior comparable weeks are stored, so the weekly ratios use a short baseline or are unavailable.")
            facts = [(LABELS.get(k, k), fmt(v)) for k, v in wk_f.items()]
        except Exception as e:
            messages.append(f"Could not build weekly view: {e}")
    return render_template_string(WEEKLY_PAGE, symbols=symbols, symbol=symbol, weeks=week_list, week=week,
                                  facts=facts, text=text, can_generate=can_generate, messages=messages)

@app.route("/weekly/generate", methods=["POST"])
def weekly_generate():
    init_db()
    symbol = request.form.get("symbol", "")
    week = request.form.get("week", "")
    regen = request.form.get("mode") == "regenerate"
    cutoff = dict(weeks_for(symbol)).get(week)
    if not cutoff:
        flash("No stored sessions for that week.")
    else:
        try:
            make_week_conclusion(symbol, week, cutoff, regen)
        except Exception as e:
            flash(f"Could not generate weekly conclusion: {e}")
    return redirect(url_for("weekly", symbol=symbol, week=week))

@app.route("/upload", methods=["POST"])
def upload():
    init_db()
    total = 0
    for f in request.files.getlist("files"):
        name = f.filename or ""
        try:
            if name.lower().endswith(".zip"):
                with zipfile.ZipFile(io.BytesIO(f.read())) as zf:
                    csvs = [m for m in zf.namelist() if m.lower().endswith(".csv")]
                    if not csvs:
                        flash(f"{name}: no CSV inside the zip")
                    for m in csvs:
                        total += ingest(io.BytesIO(zf.read(m)))
            else:
                total += ingest(f)
        except Exception as e:
            flash(f"{name}: {e}")
    flash(f"Stored {total} stock rows.")
    return redirect(url_for("index"))

@app.route("/fetch_missing", methods=["POST"])
def fetch_missing_route():
    init_db()
    for line in fetch_missing():
        flash(line)
    return redirect(url_for("index"))

@app.route("/holiday", methods=["POST"])
def holiday():
    init_db()
    d = request.form.get("date")
    if d:
        with conn() as c:
            c.execute("INSERT OR IGNORE INTO holidays VALUES (?)", (d,))
        flash(f"Marked {d} as a holiday.")
    return redirect(url_for("index"))

if __name__ == "__main__":
    init_db()
    app.run(debug=False)
