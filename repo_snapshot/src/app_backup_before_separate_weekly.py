import os, json, sqlite3, io, zipfile, re
import pandas as pd
import requests
from datetime import date, datetime
from flask import Flask, request, render_template_string, redirect, url_for, flash, get_flashed_messages

DB = "vsa.db"
BASELINE_N = 20          # prior comparable sessions (daily) or weeks (weekly)
MIN_WEEK_SESSIONS = 3    # a week counts as comparable if it has at least this many normal sessions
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
    "date": "Session date",
    "special_session": "Special session",
    "prev_close": "Previous close",
    "open": "Open",
    "high": "High",
    "low": "Low",
    "close": "Close",
    "result_pct": "Result (%)",
    "gap_pct": "Gap (%)",
    "close_loc_pct": "Close within range (%)",
    "spread_ratio": "Range vs prior 20 (x)",
    "volume_ratio": "Volume vs prior 20 (x)",
    "delivery_qty_ratio": "Delivered quantity vs prior 20 (x)",
    "delivery_pct": "Delivery % (delivered / traded)",
    "delivery_pct_median_20": "Delivery % median, prior 20",
    "recent_high": "Recent high (prior 20)",
    "recent_high_date": "Recent high date",
    "recent_low": "Recent low (prior 20)",
    "recent_low_date": "Recent low date",
    "prev_session_low": "Previous session low",
    "sessions_in_baseline": "Prior comparable sessions used",
    "effort_result": "Effort vs result",
    "previous_sessions": "Previous sessions (up to 3)",
    "prior_week_conclusion": "Last completed week conclusion",
    "wk_start": "Week starts (Monday)",
    "wk_status": "Week status",
    "wk_title": "Weekly heading",
    "wk_asof": "Week as of",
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
    "wk_delivery_pct": "Week delivery % (delivered / traded)",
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
    "wk_daily_summary": "Sessions in the week",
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
        rng = row["high"] - row["low"]
        res = (row["close"] / row["prev_close"] - 1) * 100
        cl = (row["close"] - row["low"]) / rng * 100 if rng > 0 else None
        vr = safe_div(row["volume"], hist["volume"].mean()) if len(hist) >= BASELINE_N else None
        lines.append(
            f"{row['date']}: open {row['open']}, high {row['high']}, low {row['low']}, close {row['close']}, "
            f"result {res:+.2f}%, close within range {fmt_or_na(cl, '%')}, "
            f"volume vs prior 20 {fmt_or_na(vr, 'x')}, delivery {fmt_or_na(row['dq_pct'], '%')}")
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

# ---------- narrative ----------
SYSTEM = """You are an institutional Volume Spread Analysis (ProVSA) analyst writing a clinical daily account for one NSE stock.
Use only the facts provided. Never invent or infer any price, level, date, cause or future outcome. Never use information from after the session date.

Definitions of the facts:
- close_loc_pct is the position of the close inside the day's high-low range: 0% is the absolute low, 100% is the absolute high. Judge it only by this position, never by candle colour.
- spread_ratio, volume_ratio and delivery_qty_ratio are multiples of the 20-session baseline average, where 1.0 is normal.
- prior_week_conclusion is the completed weekly conclusion for the last full week. It is the weekly frame for this session.
- Facts beginning with wk_ describe the current week up to the session date. wk_status "week to date" means the week is not yet complete.
- Any fact marked "Unavailable" is missing or not comparable. State that it is unavailable and do not estimate, infer or describe it as a number.
- Name only levels given in the facts: recent_high, recent_low, prev_session_low, prev_close, open, high, low, close, the wk_ levels, and previous_sessions, wk_previous_weeks or prior_week_conclusion if provided.

Rules:
1. Effort versus result. Use "heavy effort" only when volume_ratio is above 2.5, "elevated effort" for 1.5 to 2.5, "normal effort" for 0.8 to 1.5, and "light effort" below 0.8. If volume_ratio is above 2.5 and price stalls, drops only marginally, or closes away from the low, label it "Loss of Downside Efficiency" or "Stopping-Type Absorption Candidate". If volume_ratio is below 0.8 and price moves easily, label it "Lack of Opposing Demand / Easy Downward Movement" rather than heavy supply. Otherwise describe the relationship in plain terms. Volume shows how much traded, not who bought or sold. Describe volume only as expansion, contraction or activity. Never use the words buyers, sellers, buying pressure, selling pressure, dominated or in control in any sentence about volume or the session's direction.
2. Close location. Below 15% means an extremely weak finish at the bottom of the range, with sellers in full control. Above 70% means a strong finish near the top, with buyers rejecting lower prices. Between 15% and 70% means no decisive intraday control.
3. Delivery. If delivery_qty_ratio or delivery_pct is provided, state it as descriptive context: the share of traded volume taken into delivery, and how it compares with the baseline. Never describe delivery as proof of buying or selling, and never state that volume was or was not captured by delivery. Compare delivery_pct only with delivery_pct_median_20, using "above" or "below". Use "above the baseline average" only for delivery_qty_ratio above 1.0.
4. Weekly frame. Open the reading with one sentence placing the session inside the weekly frame: the prior_week_conclusion and the current week's wk_ facts. If wk_status is "week to date", say that the week is not yet complete. Do not describe the session as reversing the weekly structure unless the facts show that the structure has changed.
5. Continuation or reversal. Judge the session against the structure in the facts. If the prior sessions show upward structure, describe a move to new highs as continuation, not reversal. Use "reversal candidate" only when the prior structure was downward and the session shows a possible change. Use "contraction" only for spread_ratio below 1.0 and "expansion" for spread_ratio above 1.0. The Market State must match the structure described in the report; an upward structure must never be labelled as a markdown.
6. Lifecycle. If previous_sessions is provided, check whether earlier signals held or failed in this session, and state the transition explicitly if a floor or high was broken. Cite only figures that appear in previous_sessions. Name the level broken by the session explicitly, using recent_high or prev_session_low when they are provided. If previous_sessions is Unavailable, write that the lifecycle cannot be assessed from the supplied data. Never guess earlier outcomes.
7. Certainty. Every reading is probable. Never use the words "confirm", "confirms", "confirmed", "confirming", "confirmation" or "proves" anywhere in the report. Describe what the next session would need to show, using "would be required to support" or "would need to show".
8. Tone. Clinical, dense, objective institutional prose. No hype words such as skyrocketing, crashing or to the moon. Use terms such as downside expansion, supply contraction and poor higher-price retention.
9. Timing. Do not describe the order or speed of moves within the session (for example "quickly", "early", "late"). The data gives only open, high, low and close.
10. Market State. Use "probable" unless previous_sessions shows the follow-through has already occurred. Never write "confirmed" in the Market State line for a single session.

Output format: plain text only, with no markdown symbols (no #, no **, no tables, no bullet points). Write the narrative in no more than three paragraphs. Then write a block with the exact title CURRENT STORY, followed by these six labelled lines, each on its own line:

Background Context: Describe only the last three normal sessions in previous_sessions, in words, such as the direction of their highs and lows. Do not repeat the day's figures. If you name a level, say which session it came from.
Aggressive Supply Status: Describe selling pressure only: whether sellers were active and how strongly. Heavy volume in an upward session is activity, not supply. If the facts show no evidence of selling pressure, write exactly: "No selling evidence in the facts."
Downside Ease Status: State whether price approached the session low or the previous session low, and whether any downward movement was easy or resisted. Use close_loc_pct only to describe where the close sits in the range.
Stopping or Absorption Presence: State whether the session stalled or was absorbed near a level, using the facts. Do not use delivery alone as evidence of absorption.
Reversal Confirmation Status: State whether a reversal, a continuation or neither is indicated, and what the next session would need to show. Use "would be required to support" or "would need to show".
Market State: One of "active markdown", "stabilisation range battle", or "markup/uptrend", followed by "probable, pending follow-through" unless previous_sessions shows the follow-through has already occurred.

Vary your wording and do not start with any forbidden opening."""

WEEKLY_SYSTEM = """You are an institutional Volume Spread Analysis (ProVSA) analyst writing the weekly conclusion for one NSE stock at the end of a completed trading week. The weekly conclusion sets the frame for the next week's daily sessions.
Use only the facts provided. Never invent or infer any price, level, date, cause or future outcome. Never use information from after the end of the week.

Definitions of the facts:
- wk_title is the exact heading. Copy it word for word as the first line.
- wk_daily_summary lists every session of the week in order, with its own result, close within range, volume vs prior 20 sessions and delivery. Narrate the week from these, in sequence.
- wk_close_loc_pct is the position of the week's close inside the week's high-low range: 0% is the week's low, 100% is its high.
- wk_range_ratio, wk_volume_ratio and wk_delivery_qty_ratio compare the week's totals with the average of the prior 20 comparable weeks, where 1.0 is normal.
- wk_delivery_pct is delivered quantity divided by traded quantity for the week. Compare it only with wk_delivery_pct_median_20, using "above" or "below". It is descriptive context, never proof of buying or selling.
- Any fact marked "Unavailable" is missing or not comparable. State that it is unavailable and do not estimate it.
- Name only levels given in the facts.

Rules:
1. Effort versus result for the week. Use "heavy effort" above 2.5, "elevated effort" for 1.5 to 2.5, "normal effort" for 0.8 to 1.5, and "light effort" below 0.8. Describe volume only as expansion, contraction or activity. Never use the words buyers, sellers, buying pressure, selling pressure, dominated or in control about volume.
2. Close location. Below 15% is an extremely weak weekly finish at the bottom of the range. Above 70% is a strong finish near the top. Between 15% and 70% means no decisive weekly control.
3. Structure. Use wk_high_vs_prior_week and wk_low_vs_prior_week to state whether the week made higher or lower highs and lows.
4. Lifecycle. Use wk_previous_weeks to check whether earlier weekly signals held or failed. Cite only figures that appear in it. If it is Unavailable, say that the lifecycle cannot be assessed from the supplied data.
5. Certainty. Every reading is probable. Never use the words "confirm", "confirms", "confirmed", "confirming", "confirmation" or "proves". Describe what the next week would need to show, using "would be required to support" or "would need to show".
6. Tone. Clinical, dense, objective institutional prose. No hype words. Use terms such as downside expansion, supply contraction and poor higher-price retention.
7. Market state must match the structure. An upward structure must never be labelled a markdown.

Output format: plain text only, with no markdown symbols, no tables and no bullet points. Use exactly these parts, in this order:

Line 1: wk_title, copied exactly.
Measures: one sentence giving the previous week's close, the week's close, the weekly result, the weekly range, the close within range, the volume and delivered quantity ratios against the prior 20 weeks, and the delivery percentage against its median, using only the facts.
Reading: one paragraph narrating the sessions in order from wk_daily_summary, noting the effort versus result on the key sessions and the structure against the prior week.
Weekly ProVSA reading: one or two sentences stating the weekly conclusion and its probable status.
Current story as of [wk_asof]: one paragraph covering the background structure, the supply and demand dynamics, whether a markdown or a stabilisation is controlling the stock, and the key level and the evidence the next week would need to show. Replace [wk_asof] with the wk_asof value.

Vary your wording."""

def build_prompt(symbol, f, avoid):
    facts = "\n".join(f"{k}: {fmt(v)}" for k, v in f.items())
    p = f"Stock: {symbol}\nFacts (the only numbers you may use):\n{facts}"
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
                      json={"model": "openai/gpt-oss-20b", "temperature": 0.7, "max_tokens": 2500,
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

def write_narrative(symbol, f, avoid, system=SYSTEM):
    prompt = build_prompt(symbol, f, avoid)
    errors = []
    for name, fn in [("Groq", call_groq), ("Gemini", call_gemini), ("Ollama", call_ollama)]:
        try:
            text = fn(system, prompt)
            if text and text.strip():
                return scrub(text.strip())
        except Exception as e:
            errors.append(f"{name}: {e}")
    raise RuntimeError("all models failed. " + " | ".join(errors))

def weeks_for(symbol):
    """(week_start, last stored date in that week), newest first."""
    with conn() as c:
        rows = c.execute("SELECT date FROM bars WHERE symbol=? ORDER BY date", (symbol,)).fetchall()
    last = {}
    for (d,) in rows:
        last[week_start_of(d)] = d
    return sorted(last.items(), reverse=True)

def week_conclusion(symbol, week, cutoff, regen):
    """Weekly conclusion for a completed week. Written once, at week end, then cached.
    Returns (text or None if the week is not complete, weekly facts)."""
    f = compute(symbol, cutoff)
    wk_f = {k: v for k, v in f.items() if k.startswith("wk_")}
    if wk_f.get("wk_status") != "complete":
        return None, wk_f
    key = f"WEEK:{week}"
    with conn() as c:
        if not regen:
            row = c.execute("SELECT text FROM reports WHERE symbol=? AND date=? ORDER BY id DESC LIMIT 1",
                            (symbol, key)).fetchone()
            if row:
                return row["text"], wk_f
    text = write_narrative(symbol, wk_f, [], system=WEEKLY_SYSTEM)
    with conn() as c:
        c.execute("INSERT INTO reports(symbol,date,created,text) VALUES(?,?,datetime('now','localtime'),?)",
                  (symbol, key, text))
    return text, wk_f

def prior_frame(symbol, day, regen):
    """Weekly conclusion of the last completed week before the chosen date."""
    cur = week_start_of(day)
    prev = [(w, c) for w, c in weeks_for(symbol) if w < cur]
    if not prev:
        return None, "No earlier week is stored yet, so there is no weekly frame."
    w, c = prev[0]
    text, _ = week_conclusion(symbol, w, c, regen)
    if text is None:
        return None, (f"The week of {w} is not complete in your data, so its weekly conclusion is not written yet. "
                      "Upload the missing days, or mark any holidays.")
    return text, f"Frame: weekly conclusion for the week of {w}."

def get_report(symbol, day, regen_daily, regen_weekly):
    f = compute(symbol, day)
    if f["special_session"]:
        return ("Special trading session (Muhurat or other non-standard hours). "
                "Volume and spread are not comparable with normal sessions, "
                "so no ProVSA reading is given for this date."), f, None, None
    frame_text, frame_note = prior_frame(symbol, day, regen_weekly)
    f["prior_week_conclusion"] = frame_text if frame_text else "Unavailable"
    with conn() as c:
        if not regen_daily:
            row = c.execute("SELECT text FROM reports WHERE symbol=? AND date=? ORDER BY id DESC LIMIT 1",
                            (symbol, day)).fetchone()
            if row:
                return row["text"], f, frame_text, frame_note
        avoid = [" ".join(r["text"].split()[:6]) for r in
                 c.execute("SELECT text FROM reports WHERE symbol=? AND date NOT LIKE 'WEEK:%' "
                           "ORDER BY id DESC LIMIT 5", (symbol,))]
    text = write_narrative(symbol, f, avoid)
    with conn() as c:
        c.execute("INSERT INTO reports(symbol,date,created,text) VALUES(?,?,datetime('now','localtime'),?)",
                  (symbol, day, text))
    return text, f, frame_text, frame_note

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
.warn{color:#a15c00}.err{color:#b00020}
nav a{margin-right:16px}
</style>
"""

PAGE = """
<!doctype html><html><head><meta charset="utf-8"><title>NSE VSA Report</title>""" + STYLE + """</head><body>
<h2>NSE VSA Report</h2>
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
<button name="regen" value="1">Regenerate daily wording</button>
<button name="regen_week" value="1">Regenerate weekly frame</button>
</form>
{% if frame_note %}<p>{{frame_note}}</p>{% endif %}
{% if missing %}<p class="warn">Trading days missing from your data: {{ missing|join(', ') }}. Upload those files, or mark them as holidays below.</p>{% endif %}
{% if missing %}<form method="post" action="/fetch_missing"><button>Fetch missing days from NSE</button></form>{% endif %}
{% if facts %}<table>{% for k,v in facts %}<tr><td>{{k}}</td><td>{{v}}</td></tr>{% endfor %}</table>{% endif %}
{% if weekly_text %}<h3>Weekly frame (last completed week)</h3><div class="report">{{weekly_text}}</div>{% endif %}
{% if text %}<h3>Daily interpretation</h3><div class="report">{{text}}</div>{% endif %}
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
<p>The weekly conclusion is written at the end of each completed week. The daily sessions of the following week are read within it.</p>
{% for m in messages %}<p class="err">{{m}}</p>{% endfor %}
<form method="get" action="/weekly">
Stock: <select name="symbol" onchange="this.form.submit()">
{% for s in symbols %}<option {% if s==symbol %}selected{% endif %}>{{s}}</option>{% endfor %}
</select>
Week starting: <select name="week">
{% for w in weeks %}<option {% if w==week %}selected{% endif %}>{{w}}</option>{% endfor %}
</select>
<button>Show</button>
<button name="regen" value="1">Regenerate weekly conclusion</button>
</form>
{% if facts %}<table>{% for k,v in facts %}<tr><td>{{k}}</td><td>{{v}}</td></tr>{% endfor %}</table>{% endif %}
{% if text %}<div class="report">{{text}}</div>{% endif %}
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
    text, facts, weekly_text, frame_note = None, None, None, None
    messages = list(get_flashed_messages())
    if symbol and day:
        try:
            text, f, weekly_text, frame_note = get_report(
                symbol, day, bool(request.args.get("regen")), bool(request.args.get("regen_week")))
            if f["sessions_in_baseline"] < BASELINE_N:
                messages.append(f"Only {f['sessions_in_baseline']} prior sessions are stored, so the daily ratios use a short baseline. Upload earlier bhavcopy files for reliable readings.")
            if f.get("wk_status") == "week to date":
                messages.append("This week is not complete yet. Its weekly conclusion will be written at week end.")
            facts = [(LABELS.get(k, k), fmt(v)) for k, v in f.items()
                     if not k.startswith("wk_") and k != "prior_week_conclusion"]
        except Exception as e:
            messages.append(f"Could not build report: {e}")
    return render_template_string(PAGE, symbols=symbols, symbol=symbol, dates=dates, day=day, week=week,
                                  text=text, facts=facts, weekly_text=weekly_text, frame_note=frame_note,
                                  messages=messages, missing=missing_days())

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
    text, facts = None, None
    messages = list(get_flashed_messages())
    if symbol and week:
        try:
            cutoff = cutoff_map[week]
            text, wk_f = week_conclusion(symbol, week, cutoff, bool(request.args.get("regen")))
            if text is None:
                messages.append("This week is not complete yet. The weekly conclusion is written at week end, "
                                "once the last session of the week is stored or the remaining days are marked as holidays.")
            if wk_f.get("wk_baseline_weeks_used", 0) < BASELINE_N:
                messages.append(f"Only {wk_f.get('wk_baseline_weeks_used', 0)} prior comparable weeks are stored, so the weekly ratios use a short baseline or are unavailable. Upload earlier bhavcopy files.")
            facts = [(LABELS.get(k, k), fmt(v)) for k, v in wk_f.items() if k != "wk_daily_summary"]
        except Exception as e:
            messages.append(f"Could not build weekly view: {e}")
    return render_template_string(WEEKLY_PAGE, symbols=symbols, symbol=symbol, weeks=week_list,
                                  week=week, text=text, facts=facts, messages=messages)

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
