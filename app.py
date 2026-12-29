import os, sqlite3, io, zipfile, re, json, hashlib, secrets, hmac
from contextlib import contextmanager
from db_connections import managed_connection
import pandas as pd
import requests
from datetime import date, datetime
from flask import Flask, request, render_template_string, redirect, url_for, flash, get_flashed_messages, session, abort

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
    with managed_connection(DB, row_factory=sqlite3.Row) as c:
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

REPORT_COLUMNS = (("evidence_hash", "TEXT"), ("evidence_schema_version", "TEXT"),
                  ("prompt_version", "TEXT"), ("prompt_hash", "TEXT"),
                  ("generation_input_changed", "INTEGER"), ("finish_reason", "TEXT"),
                  ("provider_attempt_id", "INTEGER"))


def migrate_report_schema(db_path):
    """Explicit migration for a reviewed working copy; never run by a page request."""
    connection = sqlite3.connect(db_path, isolation_level=None)
    try:
        connection.execute("BEGIN IMMEDIATE")
        existing = {r[1] for r in connection.execute("PRAGMA table_info(reports)")}
        if not existing:
            raise RuntimeError("reports table missing; initialize the working copy first")
        for name, typ in REPORT_COLUMNS:
            if name not in existing:
                connection.execute(f"ALTER TABLE reports ADD COLUMN {name} {typ}")
        connection.execute("""CREATE TABLE IF NOT EXISTS narrative_attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT NOT NULL,
            provider TEXT NOT NULL, prompt_hash TEXT NOT NULL, finish_reason TEXT,
            usage_json TEXT, raw_response TEXT, status TEXT NOT NULL,
            http_status INTEGER, retry_after TEXT)""")
        attempt_columns = {r[1] for r in connection.execute("PRAGMA table_info(narrative_attempts)")}
        for name, typ in (("http_status", "INTEGER"), ("retry_after", "TEXT")):
            if name not in attempt_columns:
                connection.execute(f"ALTER TABLE narrative_attempts ADD COLUMN {name} {typ}")
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()


def require_report_schema(connection):
    existing = {r[1] for r in connection.execute("PRAGMA table_info(reports)")}
    attempt_columns = {r[1] for r in connection.execute("PRAGMA table_info(narrative_attempts)")}
    if (not {name for name, _ in REPORT_COLUMNS}.issubset(existing)
            or not {"id", "created", "provider", "prompt_hash", "finish_reason", "usage_json", "raw_response", "status", "http_status", "retry_after"}.issubset(attempt_columns)):
        raise RuntimeError("report schema migration required on a reviewed working copy")

# ---------- ingest ----------
def pick(df, key):
    for name in COLS[key]:
        if name in df.columns:
            return name
    return None

def num(s):
    return pd.to_numeric(s.astype(str).str.replace(",", "").str.strip(), errors="coerce")

def ingest(file):
    """Disable the retired writer; it cannot atomically maintain series evidence."""
    raise RuntimeError("Legacy app ingestion is disabled; use the series-aware ingestion workflow")

def missing_days():
    with managed_connection(DB, row_factory=sqlite3.Row) as c:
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
    import metrics_v2 as M
    return M.effort_label(v)


def result_label(r):
    import metrics_v2 as M
    return M.result_label(r)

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
def previous_sessions_text(symbol, day):
    import metrics_v2 as M
    return M.canonical_previous_sessions_text(DB, symbol, day)


def week_table(symbol, day):
    import metrics_v2 as M
    return M.canonical_week_table(DB, symbol, day).rename(
        columns={"vol_sum": "volume", "dq_sum": "deliv_qty",
                 "first_prev_close": "prev_close", "dly_pct": "deliv_pct"})


def week_status(symbol, day):
    return weekly_facts(symbol, day)["wk_status"]


def previous_weeks_text(symbol, day):
    return weekly_facts(symbol, day)["wk_previous_weeks"]


def daily_summary_text(symbol, day):
    import metrics_v2 as M
    return M.canonical_daily_summary_text(DB, symbol, day)


def weekly_facts(symbol, day):
    """Legacy Weekly shape, via the same canonical projection as compute."""
    return {k: v for k, v in compute(symbol, day).items() if k.startswith("wk_")}


def compute(symbol, day, db=None):
    """Compatibility forwarder: translate canonical publication facts, never calculate them."""
    import metrics_v2 as M
    facts = M.application_publication_facts(DB if db is None else db, symbol, day)
    d, w = facts["daily"], facts["weekly"]
    return {
        "date": d["date"], "special_session": d["special_session"],
        "prev_close": d["prev_close"], "open": d["open"], "high": d["high"],
        "low": d["low"], "close": d["close"],
        "result_pct": d["close_to_close_pct"], "gap_pct": d["gap_pct"],
        "close_loc_pct": d["close_location_pct"],
        "spread_ratio": d["spread_ratio"], "volume_ratio": d["volume_ratio"],
        "delivery_qty_ratio": d["dly_qty_ratio"], "delivery_pct": d["dly_pct"],
        "delivery_pct_median_20": d["dly_pct_median_20"],
        "sessions_in_baseline": d["baseline_sessions_used"],
        "recent_high": d["rolling_20_high"], "recent_low": d["rolling_20_low"],
        "recent_high_date": d["rolling_20_high_date"], "recent_low_date": d["rolling_20_low_date"],
        "prev_session_low": d["previous_normal_low"],
        "effort_result": d["effort_result"], "previous_sessions": d["previous_sessions"],
        "wk_start": w["week_start"], "wk_status": w["week_status"],
        "wk_title": w["title"], "wk_asof": w["asof"], "wk_sessions": w["sessions"], "wk_open": w["open"],
        "wk_high": w["high"], "wk_low": w["low"], "wk_close": w["close"],
        "wk_prev_close": w["prior_week_close"], "wk_result_pct": w["result_pct"],
        "wk_gap_pct": w["gap_pct"], "wk_open_to_close_pct": w["open_to_close_pct"], "wk_close_loc_pct": w["close_location_pct"],
        "wk_range_ratio": w["range_ratio"], "wk_volume_ratio": w["volume_ratio"],
        "wk_delivery_qty_ratio": w["dly_qty_ratio"], "wk_delivery_pct": w["dly_pct"],
        "wk_delivery_pct_median_20": w["dly_pct_median_20"],
        "wk_baseline_weeks_used": w["prior_weeks_used"],
        "wk_prior_week_start": w["prior_week_start"], "wk_prior_high": w["prior_week_high"],
        "wk_prior_low": w["prior_week_low"], "wk_prior_close": w["prior_week_close"],
        "wk_high_vs_prior_week": w["high_vs_prior"], "wk_low_vs_prior_week": w["low_vs_prior"],
        "wk_recent_high_20w": w["prior_20_week_high"], "wk_recent_low_20w": w["prior_20_week_low"],
        "wk_effort_result": w["effort_result"],
        "wk_previous_weeks": w["previous_weeks"], "wk_daily_summary": w["daily_summary"],
    }


def story_evidence(symbol, day, facts, db=None, *, lifecycle_events=None):
    """Gated story evidence and replay references for this effective cutoff."""
    import metrics_v2 as M
    import state_engine as S
    db = DB if db is None else db
    layer = M.story_layer1(db, symbol, day)
    availability = layer["availability"]
    if availability["session_status"] != "AVAILABLE":
        raise ValueError(availability["gates"][0]["reason"])
    frame = M.load_bars(symbol, day, db, primary_scope="EQ")
    dates = frame.loc[(frame["date"] < day) & (frame["session_type"] == "normal"), "date"].tail(3).tolist()[::-1]
    if lifecycle_events is None:
        _, events = S.replay(db, symbol, day, primary_scope="EQ")
    else:
        events = lifecycle_events
    S.verify_active_replay(db, symbol, day, events)
    if any(e["symbol"] != symbol or e["event_date"] > day for e in events):
        raise RuntimeError("lifecycle replay contains an event outside the story cutoff")
    refs = [{k: e[k] for k in ("candidate_id", "event_date", "status", "level",
                                "evidence", "payload", "rules_version")} for e in events]
    daily = layer["metrics"]["daily"]
    intraday = daily.get("open_to_close_pct") if availability["gap_and_intraday_available"] else None
    keys = ("date", "special_session", "open", "high", "low", "close", "prev_close", "result_pct", "gap_pct",
            "close_loc_pct", "spread_ratio", "volume_ratio", "delivery_qty_ratio", "delivery_pct",
            "delivery_pct_median_20", "sessions_in_baseline", "wk_status", "wk_sessions", "wk_close",
            "wk_high", "wk_low", "wk_range_ratio", "wk_volume_ratio", "wk_delivery_qty_ratio",
            "wk_baseline_weeks_used")
    return {"availability": availability, "daily_gate": layer["daily_gate"],
            "weekly_gate": layer["weekly_gate"], "lifecycle_events": refs,
            "historical_session_references": dates,
            "metrics": {**{k: facts[k] for k in keys}, "open_to_close_pct": intraday,
                        "baseline_start": daily.get("baseline_start") if availability["baseline_reliable"] else None,
                        "baseline_end": daily.get("baseline_end") if availability["baseline_reliable"] else None}}


@contextmanager
def story_snapshot():
    """Own one short read transaction; helpers borrow this same connection."""
    connection = sqlite3.connect(DB, isolation_level=None)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("BEGIN")
        connection.execute("SELECT name FROM sqlite_master LIMIT 1").fetchone()
        yield connection
    finally:
        if connection.in_transaction:
            connection.rollback()
        connection.close()


def capture_story_on(connection, symbol, day):
    facts = compute(symbol, day, db=connection)
    facts["story_evidence"] = story_evidence(symbol, day, facts, db=connection)
    return facts


def capture_story(symbol, day):
    """Freeze all facts and replay against the same acquired SQLite snapshot."""
    with story_snapshot() as connection:
        return capture_story_on(connection, symbol, day)


LEGACY_EVIDENCE_SCHEMA = "story-evidence-v1"
PREVIOUS_EVIDENCE_SCHEMA = "story-evidence-v2"
EVIDENCE_SCHEMA_VERSION = "story-evidence-v3"
SUPPORTED_EVIDENCE_SCHEMAS = (LEGACY_EVIDENCE_SCHEMA, PREVIOUS_EVIDENCE_SCHEMA, EVIDENCE_SCHEMA_VERSION)
# Approved versions are explicit: an unknown identifier is not assumed old.
PROMPT_POLICIES = {
    "daily": {"current": "daily-prompt-v3", "earlier": frozenset({"daily-prompt-v1", "daily-prompt-v2"}), "revoked": frozenset()},
    "weekly": {"current": "weekly-prompt-v3", "earlier": frozenset({"weekly-prompt-v1", "weekly-prompt-v2"}), "revoked": frozenset()},
}


def payload_hash(payload):
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def narrative_input(facts):
    """Project the same gated facts for prompt construction and evidence hashing."""
    weekly_gate = facts.get("story_evidence", {}).get("weekly_gate", {})
    result = dict(facts)
    if weekly_gate.get("allowed") is not True:
        for key in ("wk_previous_weeks", "wk_prior_week_start", "wk_prev_close", "wk_prior_close", "wk_prior_high", "wk_prior_low", "wk_high_vs_prior_week", "wk_low_vs_prior_week", "wk_recent_high_20w", "wk_recent_low_20w", "wk_result_pct", "wk_gap_pct"):
            if key in result:
                result[key] = None
    return result


def evidence_hash(facts, view="daily", schema=EVIDENCE_SCHEMA_VERSION):
    if schema not in SUPPORTED_EVIDENCE_SCHEMAS:
        raise ValueError("unknown evidence schema")
    if schema in (LEGACY_EVIDENCE_SCHEMA, PREVIOUS_EVIDENCE_SCHEMA) and "story_evidence" in facts:
        # Earlier hashes used only these four lifecycle fields.
        facts = dict(facts)
        story = dict(facts["story_evidence"])
        story["lifecycle_events"] = [
            {k: e[k] for k in ("candidate_id", "event_date", "status", "level")}
            for e in story.get("lifecycle_events", [])
        ]
        facts["story_evidence"] = story
    if schema in (PREVIOUS_EVIDENCE_SCHEMA, EVIDENCE_SCHEMA_VERSION):
        facts = narrative_input(facts)
    if view == "daily":
        included = {key: facts[key] for key in PROMPT_KEYS if key in facts}
    elif view == "weekly":
        included = {key: value for key, value in facts.items() if key.startswith("wk_")}
        included["story_evidence"] = facts["story_evidence"]
    else:
        raise ValueError("unsupported report view")
    return payload_hash({"schema": schema, "view": view, "facts": included})


def active_prompt_version(view):
    policy = PROMPT_POLICIES[view]
    if policy["current"] in policy["revoked"]:
        raise RuntimeError("current narrative instructions are revoked")
    return policy["current"]


def prompt_hash(system, prompt):
    """Fingerprint the exact provider instruction and user text, not the version label."""
    return payload_hash({"system": system, "prompt": prompt})


def narrative_status(row, view):
    if row is None:
        return None
    policy = PROMPT_POLICIES[view]
    version = row["prompt_version"]
    if version in policy["revoked"]:
        return "REVOKED"
    if not version:
        return "VERSION NOT VERIFIED"
    if version == policy["current"]:
        return "CURRENT VERSION"
    if version in policy["earlier"]:
        return "EARLIER VERSION"
    return "VERSION NOT VERIFIED"


def prompt_audit_status(row):
    """Report presence only; this does not verify correctness or authenticity."""
    if row is None:
        return None
    return "HASH RECORDED" if row["prompt_hash"] else "HASH NOT RECORDED"


def report_status(row, current_hash):
    if row is None:
        return None
    if not row["evidence_hash"] or row["evidence_schema_version"] not in SUPPORTED_EVIDENCE_SCHEMAS:
        return "EVIDENCE_NOT_VERIFIED"
    if row["generation_input_changed"]:
        return "GENERATION_INPUT_CHANGED"
    return "CURRENT" if row["evidence_hash"] == current_hash else "STALE — Evidence has changed; regenerate"


def report_evidence_hash(facts, view, row):
    if row is None or row["evidence_schema_version"] not in SUPPORTED_EVIDENCE_SCHEMAS:
        return None
    return evidence_hash(facts, view, schema=row["evidence_schema_version"])


def snapshot_inputs(symbol, day, report_key):
    with story_snapshot() as c:
        require_report_schema(c)
        if report_key.startswith("WEEK:"):
            week = report_key.removeprefix("WEEK:")
            dates = [r[0] for r in c.execute("SELECT date FROM bars WHERE symbol=? ORDER BY date", (symbol,))]
            week_dates = [d for d in dates if week_start_of(d) == week]
            if not week_dates or week_dates[-1] != day:
                raise RuntimeError("weekly cutoff changed during selection; reload")
        facts = capture_story_on(c, symbol, day)
        report = c.execute("SELECT * FROM reports WHERE symbol=? AND date=? ORDER BY id DESC LIMIT 1",
                           (symbol, report_key)).fetchone()
        avoid = [" ".join(r["text"].split()[:6]) for r in
                 c.execute("SELECT text,prompt_version,prompt_hash FROM reports WHERE symbol=? AND date<=? AND date NOT LIKE 'WEEK:%' "
                           "ORDER BY id DESC LIMIT 5", (symbol, day)) if narrative_status(r, "daily") != "REVOKED"]
        return facts, report, avoid


def save_generated_report(symbol, day, report_key, text, generated_hash, version, generated_prompt_hash):
    if not isinstance(text, AcceptedNarrative):
        raise RuntimeError("Only an accepted provider response may be saved")
    view = "weekly" if report_key.startswith("WEEK:") else "daily"
    connection = sqlite3.connect(DB, isolation_level=None)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("BEGIN IMMEDIATE")
        attempt = connection.execute("SELECT status,prompt_hash,finish_reason FROM narrative_attempts WHERE id=?", (text.attempt_id,)).fetchone()
        if attempt is None or tuple(attempt) != ("accepted", generated_prompt_hash, text.finish_reason):
            raise RuntimeError("Narrative attempt does not match its prompt or completion")
        current = capture_story_on(connection, symbol, day)
        changed = evidence_hash(current, view) != generated_hash
        connection.execute("INSERT INTO reports(symbol,date,created,text,evidence_hash,evidence_schema_version,"
                           "prompt_version,prompt_hash,generation_input_changed,finish_reason,provider_attempt_id) "
                           "VALUES(?,?,strftime('%Y-%m-%dT%H:%M:%fZ','now'),?,?,?,?,?,?,?,?)",
                           (symbol, report_key, text, generated_hash, EVIDENCE_SCHEMA_VERSION,
                            version, generated_prompt_hash, int(changed), text.finish_reason, text.attempt_id))
        connection.commit()
        return "GENERATION_INPUT_CHANGED" if changed else "CURRENT"
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()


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
        ("Result", "Unavailable" if unavail(f["result_pct"]) else f"{f['result_pct']:+.2f}%"),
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
               "wk_previous_weeks", "story_evidence"]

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
    # The gate governs the narrative input, including historical context that
    # could otherwise reconstruct a withheld weekly comparison.
    f = narrative_input(f)
    lines = []
    for k in keys:
        if k not in f:
            continue
        lines.append(f"{k}: " + (json.dumps(f[k], ensure_ascii=False, sort_keys=True, allow_nan=False) if k == "story_evidence" else fmt(f[k])))
    p = f"Stock: {symbol}\nFacts (the only numbers you may use):\n" + "\n".join(lines)
    if avoid:
        p += "\nForbidden openings: " + " | ".join(avoid)
    return p

SYSTEM = """Write a concise daily market account using only supplied facts. Name each applicable withheld range, volume and Delivery comparison as unavailable; never reconstruct a withheld value. A valid individual observation may be described separately. A price bar reached its stated high and low: never claim otherwise. Direction is relative to previous close; if that comparison is unavailable, do not infer direction. Do not infer a lifecycle event or regime when unsupported; say unavailable. An incomplete week is week to date. When the weekly gate is closed, do not infer prior-week comparisons. Use no data after the cutoff. Use plain language and complete sentences, with sections Where the story stands, What remains open, and What to watch. Conditions about the future must be explicitly conditional. Explain relevant lifecycle events in date order using their recorded evidence and payload. Preserve the candidate level and distinguish CANDIDATE, CONFIRMED, CHALLENGED, FAILED and BROKEN. Do not infer missing evidence or events after the cutoff."""
WEEKLY_SYSTEM = """Write a concise account of the supplied completed week using only supplied facts. If the weekly gate is closed, name the unavailable prior-20 comparisons and do not reconstruct or infer any prior-week comparison. A current-week candle may be described independently. Name the unavailable Delivery comparison when describing Delivery. Do not characterize effort without its comparable evidence. Do not infer a lifecycle event or market regime unsupported by the supplied facts; say unavailable. A bar reached its reported high and low. Use no data after the cutoff. Write complete sentences under Where the story stands, What remains open, and What to watch. Future conditions must be explicitly conditional. Explain relevant lifecycle events in date order using their recorded evidence and payload. Preserve the candidate level and distinguish CANDIDATE, CONFIRMED, CHALLENGED, FAILED and BROKEN. Do not infer missing evidence or events after the cutoff."""


def parse_provider_body(response):
    try:
        return response.json()
    except ValueError:
        return {"_malformed_response": True}


def call_gemini(system, prompt):
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("no key set")
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    body = {"systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.7, "maxOutputTokens": 2500}}
    r = requests.post(url, json=body, timeout=60)
    r.raise_for_status()
    return ("gemini", parse_provider_body(r), r.text)

def call_groq(system, prompt):
    key = os.getenv("GROQ_API_KEY", "").strip()
    if not key:
        raise RuntimeError("no key set")
    r = requests.post("https://api.groq.com/openai/v1/chat/completions",
                      headers={"Authorization": f"Bearer {key}"},
                      json={"model": "openai/gpt-oss-120b", "temperature": 0.7, "max_tokens": 2000,
                            "messages": [{"role": "system", "content": system},
                                         {"role": "user", "content": prompt}]},
                      timeout=60)
    r.raise_for_status()
    return ("groq", parse_provider_body(r), r.text)

def call_ollama(system, prompt):
    r = requests.post("http://localhost:11434/api/chat",
                      json={"model": os.getenv("OLLAMA_MODEL", "llama3.1:8b"), "stream": False,
                            "messages": [{"role": "system", "content": system},
                                         {"role": "user", "content": prompt}]},
                      timeout=300)
    r.raise_for_status()
    return ("ollama", parse_provider_body(r), r.text)

WORD_FIXES = [("confirmation", "follow-through"), ("confirming", "supporting"),
              ("confirmed", "established"), ("confirms", "supports"),
              ("confirm", "support"), ("proves", "indicates")]

def scrub(text):
    # protect the required label so it is not changed
    text = text.replace("Reversal Confirmation Status:", "@@REVLABEL@@")
    for bad, good in WORD_FIXES:
        text = re.sub(r"\b" + bad + r"\b", good, text, flags=re.I)
    return text.replace("@@REVLABEL@@", "Reversal Confirmation Status:")

class AcceptedNarrative(str):
    def __new__(cls, text, finish_reason, attempt_id):
        value = super().__new__(cls, text)
        value.finish_reason = finish_reason
        value.attempt_id = attempt_id
        return value


def provider_response(provider, raw):
    if provider == "groq":
        choice = raw["choices"][0]
        return choice.get("message", {}).get("content"), choice.get("finish_reason"), raw.get("usage")
    if provider == "gemini":
        candidate = raw["candidates"][0]
        parts = candidate.get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts if isinstance(p.get("text"), str))
        return text, candidate.get("finishReason"), raw.get("usageMetadata")
    if provider == "ollama":
        return raw.get("message", {}).get("content"), raw.get("done_reason") if raw.get("done") else None, {k:raw.get(k) for k in ("prompt_eval_count", "eval_count")}
    raise ValueError("Unknown provider")


def record_narrative_attempt(provider, prompt_id, raw, finish, usage, status, raw_text=None, http_status=None, retry_after=None):
    connection = sqlite3.connect(DB, isolation_level=None)
    try:
        connection.execute("BEGIN IMMEDIATE")
        require_report_schema(connection)
        body = raw_text if raw_text is not None else json.dumps(raw, ensure_ascii=False, allow_nan=False)
        cursor = connection.execute("INSERT INTO narrative_attempts(created,provider,prompt_hash,finish_reason,usage_json,raw_response,status,http_status,retry_after) VALUES(strftime('%Y-%m-%dT%H:%M:%fZ','now'),?,?,?,?,?,?,?,?)",
          (provider, prompt_id, finish, json.dumps(usage, ensure_ascii=False, allow_nan=False), body, status, http_status, retry_after))
        connection.commit()
        return cursor.lastrowid
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()


def complete_narrative_ending(text):
    """Accept terminal punctuation, including a balanced Markdown emphasis wrapper."""
    trimmed = text.rstrip()
    if trimmed.endswith((".", "!", "?")):
        return True
    last_line = trimmed.rsplit("\n", 1)[-1]
    return bool(re.search(r"(?<![*_])(?P<mark>\*{1,2}|_{1,2})(?=\S)[^\n]*[.!?](?P=mark)$", last_line))


def narrative_rejection(text, finish, facts):
    # Structural safety checks, not a general proof of semantic grounding.
    if finish not in ("stop", "STOP"):
        return "provider_completion_not_complete"
    if not isinstance(text, str) or len(text.strip()) < 120 or not complete_narrative_ending(text):
        return "empty_or_incomplete_text"
    lower = text.lower()
    if re.search(r"(?:price|it) did not approach (?:the )?(?:session|day.s) low", lower):
        return "contradicts_session_low"
    measured = facts.get("low")
    prior = facts.get("prev_session_low")
    if measured is not None and prior is not None and measured <= prior and re.search(r"(?:did not|never) (?:approach|reach) (?:the )?prior (?:session )?low", lower):
        return "contradicts_prior_low"
    return None


def write_narrative(symbol, f, avoid, system, keys):
    prompt = build_prompt(symbol, f, avoid, keys)
    prompt_id = prompt_hash(system, prompt)
    for name, fn in [("groq", call_groq), ("gemini", call_gemini), ("ollama", call_ollama)]:
        if name == "groq" and not os.getenv("GROQ_API_KEY", "").strip():
            continue
        if name == "gemini" and not os.getenv("GEMINI_API_KEY", "").strip():
            continue
        try:
            response_data = fn(system, prompt)
            provider, raw = response_data[:2]
            raw_text = response_data[2] if len(response_data) > 2 else None
        except Exception as exc:
            # A failed network call may have been processed; never silently retry it.
            response = getattr(exc, "response", None)
            if response is not None:
                encoded = response.text
                for variable in ("GROQ_API_KEY", "GEMINI_API_KEY"):
                    secret = os.getenv(variable, "")
                    if secret:
                        encoded = encoded.replace(secret, "[REDACTED]")
                record_narrative_attempt(name, prompt_id, None, None, None, "http_error", raw_text=encoded,
                                         http_status=response.status_code, retry_after=response.headers.get("Retry-After"))
            else:
                record_narrative_attempt(name, prompt_id, None, None, None, "network_error")
            raise RuntimeError("Provider request failed; inspect before retrying") from None
        try:
            text, finish, usage = provider_response(provider, raw)
            reason = narrative_rejection(text, finish, f)
        except (AttributeError, KeyError, IndexError, TypeError, ValueError):
            text, finish, usage, reason = None, None, None, "invalid_provider_response"
        attempt_id = record_narrative_attempt(provider, prompt_id, raw, finish, usage, reason or "accepted", raw_text=raw_text)
        if reason:
            raise RuntimeError("Narrative response withheld: " + reason)
        return AcceptedNarrative(scrub(text.strip()), finish, attempt_id)
    raise RuntimeError("No narrative provider available")

# ---------- weekly (separate, on demand) ----------
def weeks_for(symbol):
    """(week_start, last stored date in that week), newest first."""
    with managed_connection(DB, row_factory=sqlite3.Row) as c:
        rows = c.execute("SELECT date FROM bars WHERE symbol=? ORDER BY date", (symbol,)).fetchall()
    last = {}
    for (d,) in rows:
        last[week_start_of(d)] = d
    return sorted(last.items(), reverse=True)

def cached_week_text(symbol, week):
    """Retired unverified cache accessor: use the freshness-checked weekly view."""
    raise RuntimeError("unverified cache lookup disabled; use the weekly report view")


def make_week_conclusion(symbol, week, cutoff, regen):
    facts, cached, _ = snapshot_inputs(symbol, cutoff, f"WEEK:{week}")
    wk_f = {k: v for k, v in facts.items() if k.startswith("wk_")}
    wk_f["story_evidence"] = facts["story_evidence"]
    if wk_f.get("wk_status") != "complete":
        raise ValueError("this week is not complete yet, so its weekly conclusion cannot be written")
    if not regen and cached and report_status(cached, report_evidence_hash(facts, "weekly", cached)) == "CURRENT" and narrative_status(cached, "weekly") != "REVOKED":
        return cached["text"]
    keys = list(wk_f.keys())
    version, system = active_prompt_version("weekly"), WEEKLY_SYSTEM
    prompt = build_prompt(symbol, wk_f, [], keys)
    generated_hash = evidence_hash(facts, "weekly")
    generated_prompt_hash = prompt_hash(system, prompt)
    text = write_narrative(symbol, wk_f, [], system, keys)
    save_generated_report(symbol, cutoff, f"WEEK:{week}", text, generated_hash, version, generated_prompt_hash)
    if narrative_status({"prompt_version": version, "prompt_hash": generated_prompt_hash}, "weekly") == "REVOKED":
        raise RuntimeError("the generated report is withheld because its narrative instructions were revoked")
    return text


def get_report(symbol, day, regen):
    facts, cached, avoid = snapshot_inputs(symbol, day, day)
    if facts["special_session"]:
        return ("Special trading session (Muhurat or other non-standard hours). "
                "Volume and spread are not comparable with normal sessions, "
                "so no ProVSA reading is given for this date."), facts
    if cached and not regen:
        facts["report_status"] = report_status(cached, report_evidence_hash(facts, "daily", cached))
        facts["narrative_status"] = narrative_status(cached, "daily")
        facts["prompt_audit_status"] = prompt_audit_status(cached)
        return None if facts["narrative_status"] == "REVOKED" else cached["text"], facts
    version, system, keys = active_prompt_version("daily"), SYSTEM, list(PROMPT_KEYS)
    prompt = build_prompt(symbol, facts, avoid, keys)
    generated_hash = evidence_hash(facts)
    generated_prompt_hash = prompt_hash(system, prompt)
    text = write_narrative(symbol, dict(facts), avoid, system, keys)
    facts["report_status"] = save_generated_report(symbol, day, day, text, generated_hash, version, generated_prompt_hash)
    facts["narrative_status"] = narrative_status({"prompt_version":version}, "daily")
    facts["prompt_audit_status"] = prompt_audit_status({"prompt_hash":generated_prompt_hash})
    return None if facts["narrative_status"] == "REVOKED" else text, facts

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
<nav><a href="/market-story">Market Story</a><a href="/">Daily</a><a href="/weekly?symbol={{symbol}}&week={{week}}">Weekly</a></nav>
{% for m in messages %}<p class="err">{{m}}</p>{% endfor %}
{% if reconcile_info %}
<form method="post" action="/reconcile">
<p>Replay conflicts with event audit run {{ reconcile_info.run_seq }} for {{symbol}} on {{reconcile_info.cutoff}}. The run records {{ reconcile_info.declared }} events and {{ reconcile_info.members }} membership rows. Snapshot: {{ reconcile_info.snapshot }}. Review the discrepancy before resolving.</p>
<input type="hidden" name="symbol" value="{{symbol}}"><input type="hidden" name="date" value="{{reconcile_info.cutoff}}">
<input type="hidden" name="run_seq" value="{{reconcile_info.run_seq}}"><input type="hidden" name="rules_version" value="{{reconcile_info.rules_version}}">
<input type="hidden" name="csrf_token" value="{{reconcile_info.csrf}}"><input type="hidden" name="review_hash" value="{{reconcile_info.review_hash}}"><input type="hidden" name="view" value="{{reconcile_info.view}}"><input type="hidden" name="week" value="{{week}}">
<p>Stored audit events: {{ reconcile_info.stored | tojson }}</p>
<p>Fresh replay events: {{ reconcile_info.replayed | tojson }}</p>
<label>Review reason <input name="reason" required></label>
<label><input type="checkbox" name="acknowledged" value="yes" required> I reviewed and acknowledge the discrepancy.</label>
<button>Resolve with fresh replay</button></form>{% endif %}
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
{% if evidence is not none %}<script type="application/json" id="story-evidence">{{ evidence|tojson }}</script>{% endif %}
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
<nav><a href="/market-story?view=weekly&symbol={{symbol}}">Market Story</a><a href="/?symbol={{symbol}}">Daily</a><a href="/weekly">Weekly</a></nav>
{% for m in messages %}<p class="err">{{m}}</p>{% endfor %}
{% if reconcile_info %}
<form method="post" action="/reconcile">
<p>Replay conflicts with event audit run {{ reconcile_info.run_seq }} for {{symbol}} on {{reconcile_info.cutoff}}. The run records {{ reconcile_info.declared }} events and {{ reconcile_info.members }} membership rows. Snapshot: {{ reconcile_info.snapshot }}. Review the discrepancy before resolving.</p>
<input type="hidden" name="symbol" value="{{symbol}}"><input type="hidden" name="date" value="{{reconcile_info.cutoff}}">
<input type="hidden" name="run_seq" value="{{reconcile_info.run_seq}}"><input type="hidden" name="rules_version" value="{{reconcile_info.rules_version}}">
<input type="hidden" name="csrf_token" value="{{reconcile_info.csrf}}"><input type="hidden" name="review_hash" value="{{reconcile_info.review_hash}}"><input type="hidden" name="view" value="{{reconcile_info.view}}"><input type="hidden" name="week" value="{{week}}">
<p>Stored audit events: {{ reconcile_info.stored | tojson }}</p>
<p>Fresh replay events: {{ reconcile_info.replayed | tojson }}</p>
<label>Review reason <input name="reason" required></label>
<label><input type="checkbox" name="acknowledged" value="yes" required> I reviewed and acknowledge the discrepancy.</label>
<button>Resolve with fresh replay</button></form>{% endif %}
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
{% if evidence is not none %}<script type="application/json" id="story-evidence">{{ evidence|tojson }}</script>{% endif %}
</body></html>
"""

def symbol_list():
    with managed_connection(DB, row_factory=sqlite3.Row) as c:
        return [r[0] for r in c.execute("SELECT DISTINCT symbol FROM bars ORDER BY symbol") if is_equity(r[0])]

def _reconcile_info(symbol, cutoff, view):
    """Show comparable audit and replay details from one read snapshot."""
    import state_engine as S
    try:
        with managed_connection(DB, row_factory=sqlite3.Row) as c:
            c.execute("BEGIN")
            row=c.execute("SELECT run_seq, as_of, n_events, snapshot_hash FROM state_event_runs WHERE symbol=? AND role='active' "
                          "ORDER BY as_of DESC,run_seq DESC LIMIT 1", (symbol,)).fetchone()
            if not row or row[1] != cutoff:
                return None
            members=c.execute("SELECT count(*) FROM state_event_membership WHERE run_seq=?",(row[0],)).fetchone()[0]
            names={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            is_reconciled=S._uses_run_snapshot(c,row[0])
            source="state_reconcile_events" if is_reconciled else "state_event_log"
            run_join=" AND l.run_seq=m.run_seq" if is_reconciled else ""
            stored=c.execute("SELECT m.candidate_id,m.event_date,m.status,m.values_hash,l.level,l.evidence,l.payload "
                             "FROM state_event_membership m LEFT JOIN "+source+" l ON l.symbol=m.symbol "
                             "AND l.candidate_id=m.candidate_id AND l.event_date=m.event_date AND l.status=m.status "
                             "AND l.rules_version=m.rules_version AND l.values_hash=m.values_hash "+run_join+
                             " WHERE m.run_seq=? ORDER BY m.event_date,m.candidate_id,m.status",(row[0],)).fetchall()
            _,events=S.replay(c,symbol,cutoff,primary_scope="EQ")
            review_hash=S.reconciliation_review_hash(c,symbol,cutoff,row[0],events)
            recorded=[dict(r) for r in stored]
            replayed=[{k:e[k] for k in ("candidate_id","event_date","status","level","evidence","payload")} for e in events]
    except (sqlite3.Error, RuntimeError, ValueError, KeyError):
        return None
    token=session.setdefault("reconcile_csrf",secrets.token_urlsafe(32))
    return {"run_seq":row[0],"cutoff":cutoff,"declared":row[2],"members":members,"snapshot":row[3],
            "stored":recorded,"replayed":replayed,"review_hash":review_hash,"rules_version":S.RULES["version"],"csrf":token,"view":view}


@app.route("/reconcile", methods=["POST"])
def reconcile_route():
    import state_engine as S
    token=session.get("reconcile_csrf","")
    supplied=request.form.get("csrf_token","")
    if not token or not hmac.compare_digest(token,supplied):
        abort(400)
    symbol=request.form.get("symbol","")
    cutoff=request.form.get("date","")
    view=request.form.get("view", "daily")
    week=request.form.get("week", "")
    target=url_for("weekly",symbol=symbol,week=week) if view == "weekly" else url_for("index",symbol=symbol,date=cutoff,no_generate="1")
    try:
        seq=int(request.form.get("run_seq", ""))
        review_hash=request.form.get("review_hash","")
        if not re.fullmatch(r"[0-9a-f]{64}",review_hash):
            raise ValueError("review the displayed discrepancy before resolving")
        S.reconcile(DB,symbol,cutoff,request.form.get("rules_version",""),
                    request.form.get("reason",""),acknowledged=request.form.get("acknowledged")=="yes",expected_run_seq=seq,review_hash=review_hash)
        flash("Reconciliation completed; the previous audit records were retained.")
    except (ValueError, RuntimeError, sqlite3.Error) as e:
        flash(f"Reconciliation was not completed: {e}")
    return redirect(target)


@app.route("/")
def index():
    init_db()
    symbols = symbol_list()
    symbol = request.args.get("symbol") or (symbols[0] if symbols else "")
    with managed_connection(DB, row_factory=sqlite3.Row) as c:
        dates = [r[0] for r in c.execute("SELECT date FROM bars WHERE symbol=? ORDER BY date DESC", (symbol,))]
    day = request.args.get("date")
    if day not in dates:
        day = dates[0] if dates else ""
    week = week_start_of(day) if day else ""
    text, table, evidence = None, None, None
    reconcile_info = None
    messages = list(get_flashed_messages())
    if symbol and day:
        try:
            if request.args.get("no_generate") == "1":
                f, cached, _ = snapshot_inputs(symbol, day, day)
                if cached:
                    f["report_status"] = report_status(cached, report_evidence_hash(f, "daily", cached))
                    f["narrative_status"] = narrative_status(cached, "daily")
                    f["prompt_audit_status"] = prompt_audit_status(cached)
                    text = None if f["narrative_status"] == "REVOKED" else cached["text"]
                else:
                    messages.append("No saved Daily narrative. Use the story controls to generate one.")
            else:
                text, f = get_report(symbol, day, bool(request.args.get("regen")))
            evidence = f["story_evidence"]
            if f.get("report_status"):
                messages.append("Evidence: " + f["report_status"])
            if f.get("narrative_status"):
                messages.append("Narrative instructions: " + f["narrative_status"])
                if f["narrative_status"] == "EARLIER VERSION":
                    messages.append("This report remains available. Regenerate to apply the current narrative instructions.")
                elif f["narrative_status"] == "REVOKED":
                    messages.append("This report is withheld because its narrative instructions were revoked.")
            if f.get("prompt_audit_status"):
                messages.append("Prompt audit: " + f["prompt_audit_status"])
            if f["sessions_in_baseline"] is None:
                messages.append("Prior-session baseline unavailable.")
            elif f["sessions_in_baseline"] < BASELINE_N:
                messages.append(f"Only {f['sessions_in_baseline']} comparable prior sessions are available; ordinary ratios are withheld.")
            table = daily_table(f)
        except Exception as e:
            import state_engine as S
            if isinstance(e, S.ReplayAuditConflict):
                reconcile_info = _reconcile_info(symbol, day, "daily")
            messages.append(f"Could not build report: {e}")
    return render_template_string(PAGE, symbols=symbols, symbol=symbol, dates=dates, day=day, week=week,
                                  text=text, table=table, messages=messages, missing=missing_days(), evidence=evidence, reconcile_info=reconcile_info)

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
    facts, text, can_generate, evidence = None, None, False, None
    reconcile_info = None
    messages = list(get_flashed_messages())
    if symbol and week:
        try:
            f, cached, _ = snapshot_inputs(symbol, cutoff_map[week], f"WEEK:{week}")
            evidence = f["story_evidence"]
            wk_f = {k: v for k, v in f.items() if k.startswith("wk_") and k != "wk_daily_summary"}
            can_generate = wk_f.get("wk_status") == "complete"
            narrative = narrative_status(cached, "weekly")
            audit = prompt_audit_status(cached)
            text = cached["text"] if cached and narrative != "REVOKED" else None
            status = report_status(cached, report_evidence_hash(f, "weekly", cached))
            if status:
                messages.append("Evidence: " + status)
            if narrative:
                messages.append("Narrative instructions: " + narrative)
                if narrative == "EARLIER VERSION":
                    messages.append("This report remains available. Regenerate to apply the current narrative instructions.")
                elif narrative == "REVOKED":
                    messages.append("This report is withheld because its narrative instructions were revoked.")
            if audit:
                messages.append("Prompt audit: " + audit)
            if not can_generate:
                messages.append("This week is not complete yet. The weekly conclusion can be generated once the last session of the week is stored, or the remaining days are marked as holidays.")
            elif text is None:
                messages.append("No weekly conclusion yet for this week. Press Generate.")
            if wk_f.get("wk_baseline_weeks_used") is None:
                messages.append("Prior-week baseline unavailable.")
            elif wk_f["wk_baseline_weeks_used"] < BASELINE_N:
                messages.append(f"Only {wk_f['wk_baseline_weeks_used']} prior comparable weeks are available; weekly ratios are withheld.")
            facts = [(LABELS.get(k, k), fmt(v)) for k, v in wk_f.items()]
        except Exception as e:
            import state_engine as S
            if isinstance(e, S.ReplayAuditConflict):
                reconcile_info = _reconcile_info(symbol, cutoff_map[week], "weekly")
            messages.append(f"Could not build weekly view: {e}")
    return render_template_string(WEEKLY_PAGE, symbols=symbols, symbol=symbol, weeks=week_list, week=week,
                                  facts=facts, text=text, can_generate=can_generate, messages=messages, evidence=evidence, reconcile_info=reconcile_info)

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
        with managed_connection(DB, row_factory=sqlite3.Row) as c:
            c.execute("INSERT OR IGNORE INTO holidays VALUES (?)", (d,))
        flash(f"Marked {d} as a holiday.")
    return redirect(url_for("index"))

from market_story_reader import reader as grounded_story_reader
app.register_blueprint(grounded_story_reader)
app.extensions["grounded_capture"] = (lambda: DB, capture_story_on)
# Opt-in experiment. The source remains read-only; this path is a separate sidecar.
if os.environ.get("BARANALYSIS_VERIFIED_STATE_CACHE"):
    from market_story_cached import install_verified_reader
    install_verified_reader(app, os.environ["BARANALYSIS_VERIFIED_STATE_CACHE"])

# Optional interpretive presentation. Capture and verified state reuse are independent.
if os.environ.get("BARANALYSIS_INTERPRETIVE_STORY") == "1":
    from market_story_interpretive_reader import install_interpretive_reader
    install_interpretive_reader(app)

# MP-05 is separately opt-in and takes precedence when both flags are set.
if os.environ.get("BARANALYSIS_STRUCTURED_STORY") == "1":
    from market_story_structured_reader import install_structured_reader
    install_structured_reader(app)

if __name__ == "__main__":
    init_db()
    app.run(debug=False)
