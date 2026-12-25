"""Layer 1: deterministic metric engine (metrics-v2).

Computes every number the model receives, from stored bars only.
Uses data up to and including the chosen date. Nothing after it is read.

Direction rule: today's close against the previous NORMAL session's close.
Above -> advanced, below -> declined, equal -> unchanged.
Muhurat and weekend sessions are excluded from direction, gap, baselines and weeks.

Schema notes:
  delivery_pct_mismatch is tri-state: True or False when both the file and the
    recomputed delivery % exist, None when either is missing. None is NOT a match.
  up_down_volume_ratio_10 is None when there are no down sessions; read
    up_down_volume_state_10 ("all_up", "all_down", "mixed", "no_direction") instead.
  bars_since_20bar_low points at the prior-20 low; a break today is captured by
    breach_low_depth_atr, not by this field.
  tests_of_20bar_low_10 counts the prior 10 sessions only; today is in the breach flags.
  progress_per_1m_shares_10 spans 11 closes and 10 sessions of volume.

Usage:
    python metrics_v2.py SBIN 2026-11-09
"""
from db_connections import managed_connection
import json
import logging
import math
import re
import sqlite3
import sys

import numpy as np
import pandas as pd

_LOG = logging.getLogger(__name__)

ENGINE_VERSION = "metrics-v2"
SCHEMA_VERSION = "1"
DB = "vsa.db"
N = 20                              # rolling baseline length (sessions or weeks)
MIN_WEEK_SESSIONS = 3               # weeks with fewer normal sessions are not baselines
RANGE_BASELINE_WEEK_SESSIONS = 5    # a week needs this many sessions for a range comparison
MIN_RANGE_PCT = 0.25                # bars narrower than this % of price give no close location
MAX_PREV_CLOSE_MISMATCH_PCT = 0.5   # file prev close vs stored previous close
DELIVERY_STD_FLOOR = 1.0            # percentage points; below this the z-score is not meaningful
# Direction, close-to-close and gap use the immediately previous trading session (special sessions
# included). The previous normal session is context only. A missing or invalid reference withholds
# the return: there is no fallback to an older session.
RETURN_REFERENCE_POLICY = "immediately_previous_trading_session_v1"
DELIVERY_BASELINE_MIN = 16          # of the 20 baseline sessions, at least 80%, must carry delivery data
DELIVERY_PCT_TOLERANCE = 0.05       # percentage points between file and recomputed delivery %
ROUNDING_POLICY = "engine keeps full precision; rounding is applied only in presentation"

# Trading holidays from NSE circulars (weekday and weekend lists combined).
#   2024: NSE/CMTR/59722 (12 Dec 2023)   2025: NSE/CMTR/65587 (13 Dec 2024)
#   2026: NSE/CMTR/71775 (12 Dec 2025)
HOLIDAY_SOURCES = {
    2024: "NSE circular NSE/CMTR/59722 (12 Dec 2023), trading holidays 2024",
    2025: "NSE circular NSE/CMTR/65587 (13 Dec 2024), trading holidays 2025",
    2026: "NSE circular NSE/CMTR/71775 (12 Dec 2025), trading holidays 2026, as amended by NSE/CMTR/72260 (12 Jan 2026) for 15 January 2026",
}
HOLIDAYS_BY_YEAR = {
    2024: {
        "2024-01-26", "2024-03-08", "2024-03-25", "2024-03-29", "2024-04-11", "2024-04-17",
        "2024-05-01", "2024-06-17", "2024-07-17", "2024-08-15", "2024-10-02", "2024-11-01",
        "2024-11-15", "2024-12-25",
        "2024-04-14", "2024-04-21", "2024-09-07", "2024-10-12", "2024-11-02",   # weekend
    },
    2025: {
        "2025-02-26", "2025-03-14", "2025-03-31", "2025-04-10", "2025-04-14", "2025-04-18",
        "2025-05-01", "2025-08-15", "2025-08-27", "2025-10-02", "2025-10-21", "2025-10-22",
        "2025-11-05", "2025-12-25",
        "2025-01-26", "2025-04-06", "2025-06-07", "2025-07-06",                 # weekend
    },
    2026: {
        "2026-01-15",                                                     # NSE/CMTR/72260 (12 Jan 2026): Maharashtra civic polls
        "2026-01-26", "2026-03-03", "2026-03-26", "2026-03-31", "2026-04-03", "2026-04-14",
        "2026-05-01", "2026-05-28", "2026-06-26", "2026-09-14", "2026-10-02", "2026-10-20",
        "2026-11-10", "2026-11-24", "2026-12-25",
        "2026-02-15", "2026-03-21", "2026-08-15",                              # weekend
    },
}
COVERAGE_YEARS = frozenset(HOLIDAYS_BY_YEAR)

# Special trading sessions. These are trading sessions, not holidays, even though
# the circulars list the Diwali Laxmi Pujan date among the holidays.
SPECIAL_SESSIONS = {
    "2024-11-01": "Diwali Laxmi Pujan Muhurat (Friday)",
    "2025-10-21": "Diwali Laxmi Pujan Muhurat (Tuesday)",
    "2026-11-08": "Diwali Laxmi Pujan Muhurat (Sunday)",
    # Union Budget live trading session on Sunday. Stated in NSE circular NSE/CMTR/72349 (11/2026),
    # dated 16 January 2026: live session, normal market 09:15 to 15:30.
    "2026-02-01": "Union Budget special trading session (Sunday)",
}
# Every special session the engine recognises. The source says how each date was established:
#   circular_ref        : a date stated in an NSE circular
#   inferred_from_volume: traded (volume present in the bhavcopy), not yet confirmed by a circular.
# A row on an inferred date is provisional: if the date proves not to be a session, the row is bad
# data and must be quarantined.
SPECIAL_SESSION_SOURCES = {
    "2024-11-01": "circular_ref",
    "2025-10-21": "circular_ref",
    "2026-11-08": "circular_ref",
    "2026-02-01": "circular_ref",   # NSE/CMTR/72349, 16 January 2026
}
HOLIDAYS_ALL = frozenset(set().union(*HOLIDAYS_BY_YEAR.values()) - set(SPECIAL_SESSIONS))

NUMERIC_COLS = ["prev_close", "open", "high", "low", "close", "volume", "deliv_qty", "deliv_pct"]

WEEK_KEYS = [
    "wtd_high", "wtd_low", "wtd_close", "wtd_sessions", "wtd_delivery_sessions",
    "wtd_volume_ratio", "wtd_dly_qty_ratio", "wtd_range_ratio",
    "week_start", "week_status", "week_partial", "week_sessions", "week_delivery_sessions",
    "week_missing_sessions", "week_unresolved_sessions", "week_data_complete", "week_calendar_verified",
    "week_high", "week_low", "week_close", "week_anchor", "week_anchor_close",
    "week_open", "week_first_session", "week_last_session", "week_gap_pct", "week_open_to_close_pct",
    "wtd_open", "wtd_first_session", "wtd_last_session", "wtd_gap_pct", "wtd_open_to_close_pct",
    "prior_20_week_high", "prior_20_week_low",
    "week_result_pct", "week_direction", "week_close_location_pct", "week_dly_pct",
    "week_dly_pct_median_20", "week_volume_ratio", "week_dly_qty_ratio", "week_range_ratio",
    "week_ratio_basis", "prior_weeks_used",
    "prior_week_start", "prior_week_sessions", "prior_week_high", "prior_week_low",
    "prior_week_close", "breached_prior_week_high", "breached_prior_week_low",
    "closed_above_prior_week_low", "closed_below_prior_week_low",
    "week_high_vs_prior", "week_low_vs_prior",
    "wtd_result_pct", "wtd_direction", "wtd_close_location_pct", "wtd_dly_pct",
    "wtd_breached_prior_week_high", "wtd_breached_prior_week_low",
    "wtd_closed_above_prior_week_low", "wtd_closed_below_prior_week_low",
    "wtd_high_vs_prior", "wtd_low_vs_prior",
    "week_baseline_start", "week_baseline_end", "week_baseline_full_delivery_weeks",
    "delivery_audit", "delivery_baseline_integrity_sessions", "delivery_baseline_audit",
    "breach_prior_week_low_depth", "breach_prior_week_high_depth",
    "wtd_breach_prior_week_low_depth", "wtd_breach_prior_week_high_depth",
    "excluded_invalid_sessions", "excluded_special_sessions", "holidays_in_week",
    "notes",
]

# partial-week fields are published under wtd_ names only (P1-3)
PARTIAL_RENAME = {
    # current-week measurements and counts: a partial week reports them under wtd_ names only
    "week_open": "wtd_open",
    "week_first_session": "wtd_first_session",
    "week_last_session": "wtd_last_session",
    "week_gap_pct": "wtd_gap_pct",
    "week_open_to_close_pct": "wtd_open_to_close_pct",
    "week_high": "wtd_high",
    "week_low": "wtd_low",
    "week_close": "wtd_close",
    "week_sessions": "wtd_sessions",
    "week_delivery_sessions": "wtd_delivery_sessions",
    "week_volume_ratio": "wtd_volume_ratio",
    "week_dly_qty_ratio": "wtd_dly_qty_ratio",
    "week_range_ratio": "wtd_range_ratio",
    "week_result_pct": "wtd_result_pct",
    "week_direction": "wtd_direction",
    "week_close_location_pct": "wtd_close_location_pct",
    "week_dly_pct": "wtd_dly_pct",
    "breached_prior_week_high": "wtd_breached_prior_week_high",
    "breached_prior_week_low": "wtd_breached_prior_week_low",
    "closed_above_prior_week_low": "wtd_closed_above_prior_week_low",
    "closed_below_prior_week_low": "wtd_closed_below_prior_week_low",
    "week_high_vs_prior": "wtd_high_vs_prior",
    "week_low_vs_prior": "wtd_low_vs_prior",
    "breach_prior_week_low_depth": "wtd_breach_prior_week_low_depth",
    "breach_prior_week_high_depth": "wtd_breach_prior_week_high_depth",
}


# ---------- helpers ----------

def _db_conn(db):
    """Borrow a caller-owned connection without committing or closing it."""
    return managed_connection(db)

def _none(x):
    """Return None for missing/invalid values; plain Python numbers otherwise."""
    if x is None:
        return None
    if isinstance(x, np.generic):
        x = x.item()
    if isinstance(x, bool):
        return x
    if isinstance(x, float):
        return None if (math.isnan(x) or math.isinf(x)) else x
    if isinstance(x, int):
        return x
    return x


def _clean(obj):
    """Recursively convert numpy and NaN values so the output is clean JSON."""
    if isinstance(obj, dict):
        return {k: _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    if isinstance(obj, pd.Timestamp):
        return obj.strftime("%Y-%m-%d")
    return _none(obj)


def _ratio(value, base):
    value, base = _none(value), _none(base)
    if value is None or base is None or base == 0:
        return None
    return float(value) / float(base)


def _direction(now, ref):
    now, ref = _none(now), _none(ref)
    if now is None or ref is None:
        return None
    if now > ref:
        return "advanced"
    if now < ref:
        return "declined"
    return "unchanged"


def _week_start(d):
    ts = pd.Timestamp(d)
    return (ts - pd.Timedelta(days=int(ts.dayofweek))).strftime("%Y-%m-%d")


def _ohlc_valid(open_, high, low, close):
    vals = (open_, high, low, close)
    if any(v is None or not math.isfinite(v) for v in vals):
        return False
    if low <= 0:
        return False
    return high >= low and low <= min(open_, close) and high >= max(open_, close)


# ---------- load ----------
def _calendar(db, dates):
    """The one calendar the engine uses. Holidays come from the circulars (HOLIDAYS_ALL) and the
    holidays table. A date with a stored bar is a session whatever the calendar says, so such a
    date is removed from the holiday set and reported as a conflict. Returns
    (effective_holidays, conflicts, table_row_count)."""
    table = set()
    try:
        with _db_conn(db) as c:
            table = {r[0] for r in c.execute("SELECT date FROM holidays")}
    except sqlite3.OperationalError:
        pass
    bars = set(dates)
    claimed = HOLIDAYS_ALL | table
    conflicts = sorted(claimed & bars)
    return claimed - bars, conflicts, table


def _segment_start(db, symbol, day):
    """Start of the current primary segment: the latest EQ resumption known by `day` (first_eq_after on or before
    day). Earlier history is not part of the metric input, so no baseline crosses an observed interruption."""
    try:
        with _db_conn(db) as c:
            # An empty, validated table is evidence of no recorded interruption.
            # A missing table/column is not. Validate the columns needed by
            # both segment selection and interruption eligibility.
            c.execute("SELECT symbol, observed_series, first_non_eq_session, last_eq_before, "
                      "first_eq_after, status, cause FROM series_interruptions LIMIT 0")
            r = c.execute("SELECT MAX(first_eq_after) FROM series_interruptions WHERE symbol=? "
                          "AND status IN ('open','closed') AND first_eq_after IS NOT NULL AND first_eq_after<=?",
                          (symbol, day)).fetchone()
    except sqlite3.OperationalError as e:
        raise RuntimeError(f"EQ-scoped metrics require compatible series_interruptions metadata: {e}") from e
    return r[0] if r else None


def load_bars(symbol, day, db=DB, primary_scope=None):
    """Load explicit EQ analysis inputs or explicit ALL research inputs; no implicit scope."""
    if primary_scope not in ("EQ", "ALL"):
        raise ValueError("primary_scope must be explicitly EQ or ALL")
    if primary_scope == "ALL":
        _LOG.info("Explicit ALL research input: symbol=%s as_of=%s", symbol, day)
    return _load_classified_bars(symbol, day, db, primary_scope)


def load_quality_observations(symbol, day, db=DB):
    """Raw observation classification for eligibility diagnostics only.

    Inspect even unknown/non-EQ rows so the gate can explain denial; never use
    these rows as ordinary-equity metric input. No ratios are calculated here.
    """
    return _load_classified_bars(symbol, day, db, "ALL")


def _load_classified_bars(symbol, day, db, scope):
    with _db_conn(db) as c:
        c.row_factory = sqlite3.Row
        if scope == "EQ":
            seg = _segment_start(db, symbol, day)
            try:
                rows = c.execute(
                    "SELECT * FROM bars WHERE symbol=? AND date<=? AND series='EQ' AND date>=? ORDER BY date",
                    (symbol, day, seg or "0000-00-00")).fetchall()
            except sqlite3.OperationalError as e:
                raise RuntimeError(f"EQ-scoped metrics need the series column (run migrate_schema): {e}")
        else:
            rows = c.execute(
                "SELECT * FROM bars WHERE symbol=? AND date<=? ORDER BY date", (symbol, day)
            ).fetchall()
    df = pd.DataFrame([dict(r) for r in rows])
    if df.empty or df.iloc[-1]["date"] != day:
        raise ValueError(f"no stored session for {symbol} on {day}")
    for col in NUMERIC_COLS:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    dows = pd.to_datetime(df["date"]).dt.dayofweek
    eff_holidays, calendar_conflicts, table_set = _calendar(db, df["date"])
    conflict_set = set(calendar_conflicts)

    def _session_type(d, wd, vol):
        if d in SPECIAL_SESSIONS:
            return "muhurat" if "Muhurat" in SPECIAL_SESSIONS[d] else "special"
        if d in conflict_set:
            # a stored bar on a date a calendar lists as a holiday: a session, surfaced for investigation
            return "unresolved_special"
        if wd >= 5:
            # a weekend bar that traded but is not in the map: surfaced, never silently hidden
            return "unclassified_special" if (pd.notna(vol) and vol > 0) else "weekend"
        return "normal"

    df["session_type"] = [_session_type(d, wd, v)
                          for d, wd, v in zip(df["date"], dows, df["volume"])]
    df["special"] = df["session_type"] != "normal"
    df["range"] = df["high"] - df["low"]
    # volume: a traded session needs a finite, positive volume. Without one no ratio can be built,
    # so the bar is unclean.
    df["volume_valid"] = [bool(pd.notna(v) and math.isfinite(v) and v > 0) for v in df["volume"]]
    df["volume_status"] = ["valid" if ok else "invalid" for ok in df["volume_valid"]]
    # Keep price/volume usability independent of Delivery. Existing optional
    # integrity tables apply on migrated databases; older research fixtures
    # without those tables still undergo numeric pair validation.
    with _db_conn(db) as c:
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        quarantined = ({r[0] for r in c.execute(
            "SELECT trade_date FROM quarantine WHERE field_group='delivery' AND status='active' AND trade_date<=?", (day,))}
            if "quarantine" in tables else set())
        conflicting = ({r[0] for r in c.execute(
            "SELECT date FROM conflicts WHERE symbol=? AND status='open' AND date<=? "
            "AND field IN ('deliv_qty','deliv_pct','delivery_status','volume','series')", (symbol,day))}
            if "conflicts" in tables else set())
    identity_conflicts = set()
    with _db_conn(db) as c:
        if "conflicts" in tables:
            identity_conflicts = {r[0] for r in c.execute("SELECT date FROM conflicts WHERE symbol=? AND date<=? AND field='isin' AND status='open'", (symbol, day))}
    df["identity_blocked"] = [d in identity_conflicts or (pd.notna(v) and v != "verified") for d,v in zip(df["date"], df.get("identity_status", [None]*len(df)))]
    source_status = df["delivery_status"].tolist() if "delivery_status" in df.columns else ["ok"] * len(df)
    blocked_dates = set(df.loc[df["identity_blocked"], "date"])
    dstat, dqv, dpv, mismatch_flags, integrity_flags, audits = [], [], [], [], [], []
    for date, dq, dp, vol, ok, recorded in zip(df["date"], df["deliv_qty"], df["deliv_pct"],
                                                   df["volume"], df["volume_valid"], source_status):
        derived = dq / vol * 100.0 if ok and pd.notna(dq) and math.isfinite(dq) else None
        mismatch = (round(abs(dp - derived), 6) > DELIVERY_PCT_TOLERANCE
                    if derived is not None and pd.notna(dp) and math.isfinite(dp) else None)
        integrity = bool(mismatch or recorded == "pct_mismatch" or date in quarantined or date in conflicting or date in blocked_dates)
        if integrity:
            status = "integrity_withheld"
        elif pd.isna(dq) and pd.isna(dp):
            status = "missing"
        elif (recorded != "ok" or not ok or pd.isna(dq) or pd.isna(dp)
              or not math.isfinite(dq) or not math.isfinite(dp)
              or dq < 0 or dq > vol or dp < 0 or dp > 100):
            status = "invalid"
        else:
            status = "zero" if dq == 0 else "valid"
        usable = status in ("zero", "valid")
        dstat.append(status)
        dqv.append(dq if usable else np.nan)
        dpv.append(dp if usable else np.nan)
        mismatch_flags.append(mismatch)
        integrity_flags.append(integrity)
        audits.append(None if usable else {
            "date": date, "source_pct": _none(dp), "recomputed_pct": _none(derived),
            "source_qty": _none(dq), "source_status": _none(recorded),
            "reason": status, "pct_mismatch": mismatch,
            "quarantine": date in quarantined, "conflict": date in conflicting,
        })
    df["delivery_status"] = dstat
    df["delivery_pct_mismatch"] = pd.Series(mismatch_flags, dtype=object)
    df["delivery_integrity"] = integrity_flags
    df["delivery_audit"] = audits   # internal evidence, never a publication metric
    df["deliv_qty"] = dqv
    df["deliv_pct"] = dpv
    df["dq_pct"] = df["deliv_qty"] / df["volume"].where(df["volume"] > 0) * 100
    df["ohlc_valid"] = [
        _ohlc_valid(r.open, r.high, r.low, r.close) for r in df.itertuples(index=False)
    ]

    # a bar whose file prev close disagrees with the stored previous trading session is
    # quarantined. Derived from stored rows, so nothing needs persisting.
    # One usability rule for the whole engine: a bar's mismatch counts only when its reference
    # session is itself clean. Rows are processed in date order, so the reference is decided first.
    close_by_date = dict(zip(df["date"], df["close"]))
    clean_by_date = {}
    extra = frozenset(df.loc[df["session_type"].isin(["unclassified_special", "unresolved_special"]), "date"])
    prev_flags, clean_flags = [], []
    for d, pc, ohlc, volok, blocked in zip(df["date"], df["prev_close"], df["ohlc_valid"], df["volume_valid"], df["identity_blocked"]):
        flag = False
        if _in_coverage(d) and pd.notna(pc):
            exp = _expected_prev_session(d, eff_holidays, extra)
            ref_close = close_by_date.get(exp)
            if (ref_close is not None and pd.notna(ref_close) and ref_close > 0
                    and clean_by_date.get(exp, False)):
                flag = abs((pc - ref_close) / ref_close * 100) > MAX_PREV_CLOSE_MISMATCH_PCT
        clean = bool(ohlc) and bool(volok) and not flag and not blocked
        clean_by_date[d] = clean
        prev_flags.append(flag)
        clean_flags.append(clean)
    df["prev_mismatch"] = prev_flags
    df["clean"] = [ok and not blocked for ok, blocked in zip(clean_flags, df["identity_blocked"])]
    df = df.reset_index(drop=True)
    df.attrs["calendar"] = (eff_holidays, calendar_conflicts, table_set)
    return df


def _in_coverage(day):
    """True when the day falls in a year whose circular has been loaded."""
    return pd.Timestamp(day).year in COVERAGE_YEARS


def _expected_prev_session(day, holidays, extra=frozenset()):
    """The previous trading day: a weekday that is not a holiday, a special session,
    or a weekend bar that traded (passed in as extra)."""
    d = pd.Timestamp(day) - pd.Timedelta(days=1)
    while True:
        s = d.strftime("%Y-%m-%d")
        if s in SPECIAL_SESSIONS or s in extra:
            return s
        if d.dayofweek < 5 and s not in holidays:
            return s
        d -= pd.Timedelta(days=1)


def _missing_sessions(df, start, day, holidays, limit=10):
    bars = set(df["date"])
    expected = pd.bdate_range(start, day).strftime("%Y-%m-%d")
    out = [d for d in expected
           if d not in bars and d not in holidays and d not in SPECIAL_SESSIONS]
    return out if limit is None else out[:limit]


# ---------- daily ----------
DAILY_KEYS = [
    "date", "session_type", "special_session", "quarantined", "ohlc_valid", "calendar_covered",
    "open", "high", "low", "close", "prev_close_field",
    "prev_stored_session", "prev_stored_close", "prev_close_mismatch_pct",
    "known_special_session_not_stored",
    "previous_normal_session", "previous_normal_close",
    "direction", "close_to_close_pct", "gap_pct", "gap_vs_exchange_prev_close_pct",
    "open_to_close_pct", "close_location_pct", "zero_range_bar",
    "intervening_special_sessions", "rejected_previous_session",
    "previous_normal_context_stale_sessions",
    "dly_pct", "delivery_complete", "delivery_pct_file", "delivery_pct_mismatch",
    "delivery_audit", "delivery_baseline_integrity_sessions", "delivery_baseline_audit",
    "delivery_250_integrity_sessions", "delivery_250_audit",
    "dly_pct_median_20", "dly_pct_zscore",
    "spread_ratio", "volume_ratio", "dly_qty_ratio",
    "rolling_20_high", "rolling_20_low", "rolling_20_high_date", "rolling_20_low_date",
    "previous_normal_low", "broke_20_high", "broke_20_low",
    "closed_above_20_high", "closed_below_20_low",
    "atr_14", "breach_low_depth_atr", "breach_high_depth_atr",
    "closed_back_inside_low", "closed_back_inside_high",
    "bars_since_20bar_low", "lower_lows_count_5", "up_down_volume_ratio_10", "up_down_volume_state_10",
    "progress_per_1m_shares_10", "tests_of_20bar_low_10",
    "volume_valid", "baseline_delivery_sessions_used", "delivery_coverage_250",
    "return_reference_session", "return_reference_close", "return_reference_policy",
    "index_reference_session",
    "series", "delivery_metrics_meaningful", "surveillance_stage",
    "events_on_day", "event_day", "events_in_baseline",
    "volume_ratio_median_20", "spread_ratio_median_20",
    "volume_pct_rank_250", "delivery_pct_rank_250",
    "index_context_available", "index_c2c_pct", "beta_60", "excess_return_pct",
    "gap_in_atr", "materiality_triggers", "materiality_pass", "abstain_reason", "conflict_flags",
    "missing_sessions", "missing_sessions_count", "baseline_sessions_used",
    "baseline_start", "baseline_end", "baseline_spans_corporate_action", "notes",
]


INDEX_NAME = "NIFTY 50"
CONTEXT_TABLES = ("surveillance", "events", "index_bars")


def _pct_rank(x, series, min_n=60):
    """Percentile of x within series (0-100), or None when the history is too short."""
    x = _none(x)
    vals = pd.Series(series).dropna()
    if x is None or len(vals) < min_n:
        return None
    return float((vals <= x).mean() * 100)


def load_context(db, symbol, day, index_name=INDEX_NAME):
    """Optional reference tables. Each is used only if present; absence is reported."""
    ctx = {"series": "EQ", "stage": None, "all_events": [], "index": None, "tables": {}}
    with _db_conn(db) as c:
        for tbl in CONTEXT_TABLES:
            ctx["tables"][tbl] = bool(c.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tbl,)).fetchone())
        if ctx["tables"]["surveillance"]:
            r = c.execute(
                "SELECT stage FROM surveillance WHERE symbol=? AND date_from<=? AND date_to>=? "
                "ORDER BY date_from DESC LIMIT 1", (symbol, day, day)).fetchone()
            ctx["stage"] = r[0] if r else None
        if ctx["tables"]["events"]:
            ctx["all_events"] = [(r[0], r[1]) for r in c.execute(
                "SELECT date, event_type FROM events WHERE symbol=? AND date<=?", (symbol, day))]
        if ctx["tables"]["index_bars"]:
            rows = c.execute(
                "SELECT date, close FROM index_bars WHERE name=? AND date<=? ORDER BY date",
                (index_name, day)).fetchall()
            # an index close must be finite and positive; SQLite would accept +infinity as > 0
            rows = [(d, float(v)) for d, v in rows
                    if v is not None and math.isfinite(float(v)) and float(v) > 0]
            if rows:
                ctx["index"] = pd.Series([r[1] for r in rows], index=[r[0] for r in rows], dtype=float)
    return ctx


def _index_return(ctx, today, in_cov, holidays, extra):
    """Index return for one session: today's index close against the index close on the
    calendar-defined previous trading session. Depends on the calendar and on valid index closes,
    never on the stock bar. Returns (reference_session, index_c2c_pct). Either may be None."""
    if not in_cov:
        return None, None
    # the calendar reference is reported whenever the calendar is covered, even without index data
    ref = _expected_prev_session(today, holidays, extra)
    ix = ctx.get("index") if ctx else None
    if ref is None or ix is None:
        return ref, None
    if today not in ix.index or ref not in ix.index:
        return ref, None
    return ref, float((ix[today] / ix[ref] - 1) * 100)


# ---------- note catalogue ----------
# Every note the engine can emit. A note is a short machine-readable reason: observed facts are never
# hidden behind it. Templates use digits or identifiers where the text varies. A note not listed here
# is a contract violation: tests fail until it is added with its meaning.
NOTE_CATALOGUE = [
    (r"baseline_spans_corporate_action", "a corporate-action break lies inside the baseline window; baseline ratios are withheld"),
    (r"calendar_unverified", "the day or week lies outside verified calendar coverage; calendar-dependent results are withheld"),
    (r"delivery_250_insufficient", "the 250-session delivery history is below 80% coverage; the delivery percentile is withheld"),
    (r"delivery_baseline_insufficient", "fewer than 16 of the 20 baseline sessions carry delivery; delivery ratios are withheld"),
    (r"delivery_invalid", "today's delivery figure failed validation (negative, non-finite, or above traded volume)"),
    (r"delivery_missing", "today's delivery figure is absent; this is not zero delivery"),
    (r"delivery_integrity_withheld", "delivery integrity is unresolved; affected delivery comparisons are withheld"),
    (r"delivery_partial", "delivery data covers only part of the period"),
    (r"delivery_not_meaningful", "the series does not support delivery metrics (not EQ)"),
    (r"delivery_pct_mismatch", "the file's delivery percentage differs from the recomputed one beyond tolerance"),
    (r"delivery_low_variance_no_zscore", "the delivery baseline has too little variation for a z-score"),
    (r"expected_previous_session_invalid", "the calendar's previous session is present but unclean"),
    (r"holiday_shortened_week", "the week is short because of listed holidays"),
    (r"incomplete_week_data", "an expected session is missing or unresolved in a week the calendar has closed"),
    (r"identity_withheld", "instrument identity is under review; derived evidence is withheld"),
    (r"invalid_ohlc", "today's open, high, low or close fails the OHLC check"),
    (r"invalid_volume", "today's traded volume is missing, non-finite, zero or negative"),
    (r"known_special_session_not_stored", "a recognised special session is the previous session but has no stored bar"),
    (r"narrow_range_no_close_location", "the day's range is too narrow for a meaningful close location"),
    (r"no_valid_previous_normal_session", "no clean earlier normal session exists for the context reference"),
    (r"no_valid_normal_sessions", "the stored history has no clean normal session; weekly figures are unavailable"),
    (r"no_valid_normal_sessions_this_week", "the current week has no clean normal session; weekly figures are unavailable"),
    (r"partial_week", "the week is still open: this is week to date"),
    (r"prev_close_mismatch", "the file's previous close differs from the stored previous session; today is quarantined"),
    (r"previous_normal_context_stale_\d+", "the previous-normal context fell back to an older valid session (context only, not the return reference)"),
    (r"previous_normal_session_invalid", "the previous normal session is unclean (context only)"),
    (r"previous_session_missing", "the calendar's previous session has no stored bar"),
    (r"prior_week_incomplete_\S+_missing_\d+_unresolved_\d+", "the prior week is incomplete: missing and unresolved session counts are given"),
    (r"prior_week_missing_\S+_expected_\d+", "no stored bars for the prior week; the expected session count is given"),
    (r"prior_week_missing_\S+_unverified_calendar", "no stored bars for the prior week, which lies outside verified coverage"),
    (r"prior_week_unverified_calendar_\S+", "the prior week lies outside verified coverage; it is not a structural reference"),
    (r"return_reference_invalid", "the immediately previous trading session is unclean; the return is withheld (no fallback)"),
    (r"return_reference_missing", "the immediately previous trading session has no stored bar; the return is withheld (no fallback)"),
    (r"sessions_excluded_invalid", "a short week contains invalid sessions"),
    (r"sessions_unresolved", "a short week contains an unresolved session (a stored bar on a listed holiday, or an unclassified traded day)"),
    (r"special_session_excluded", "a short week contains a recognised special session, excluded from the aggregates"),
    (r"special_session_suppressed", "today is a special session: derived fields are observed-only"),
    (r"short_baseline_\d+_of_\d+", "fewer than the required clean sessions for the daily baseline"),
    (r"short_week_baseline_\d+_of_\d+", "fewer than the required eligible prior weeks for the weekly baseline"),
    (r"stored_bar_on_holiday_unresolved", "a stored bar sits on a date a calendar lists as a holiday; surfaced for investigation"),
    (r"unexplained_short_week", "a short week with no applicable reason; this should not occur and is reported for review"),
    (r"week_range_ratio_unavailable", "the weekly range ratio is withheld (partial week or insufficient baseline)"),
    (r"zero_range_bar", "today's high equals its low"),
]


def note_is_catalogued(note):
    """True when the note matches a catalogued template."""
    return any(re.fullmatch(pattern, note) for pattern, _ in NOTE_CATALOGUE)


def _observed_only(t, notes, in_cov, ix_ref=None, ix_c2c=None):
    """Special and holiday-dated bars: keep the observed facts, suppress everything derived."""
    m = {k: None for k in DAILY_KEYS}
    m["return_reference_policy"] = RETURN_REFERENCE_POLICY if in_cov else None
    m["index_reference_session"] = ix_ref
    m["index_c2c_pct"] = ix_c2c
    m.update({
        "date": t["date"],
        "session_type": t["session_type"],
        "special_session": bool(t["special"]),
        "quarantined": t["session_type"] in ("unresolved_special", "unclassified_special"),
        "ohlc_valid": bool(t["ohlc_valid"]),
        "volume_valid": bool(t["volume_valid"]),
        "calendar_covered": in_cov,
        "open": t["open"], "high": t["high"], "low": t["low"], "close": t["close"],
        "prev_close_field": t["prev_close"],
        "dly_pct": _none(t["dq_pct"]),
        "delivery_complete": bool(pd.notna(t["deliv_qty"])),
        "delivery_pct_file": _none(t["deliv_pct"]),
        "delivery_pct_mismatch": t["delivery_pct_mismatch"],
        "delivery_audit": t["delivery_audit"],
        "intervening_special_sessions": [],
        "abstain_reason": "special_or_invalid_session",
        "notes": notes,
    })
    if t["delivery_pct_mismatch"]:
        notes.append("delivery_pct_mismatch")
    if t["delivery_integrity"]:
        notes.append("delivery_integrity_withheld")
    return m


def _daily_metrics(df, holidays=frozenset(), ctx=None):
    idx = len(df) - 1
    t = df.iloc[idx]
    prior = df.iloc[:idx]
    notes = []

    in_cov = _in_coverage(t["date"])
    if not in_cov:
        notes.append("calendar_unverified")

    # special and holiday-dated bars: keep the observed facts, suppress everything derived
    if t["session_type"] != "normal":
        notes.append("stored_bar_on_holiday_unresolved" if t["session_type"] == "unresolved_special"
                     else "special_session_suppressed")
        extra_sp = frozenset(df.loc[df["session_type"].isin(["unclassified_special", "unresolved_special"]), "date"])
        ix_ref_sp, ix_c2c_sp = _index_return(ctx, t["date"], in_cov, holidays, extra_sp)
        return _observed_only(t, notes, in_cov, ix_ref_sp, ix_c2c_sp)

    valid_t = bool(t["ohlc_valid"]) and bool(t["volume_valid"])
    if not bool(t["ohlc_valid"]):
        notes.append("invalid_ohlc")
    if not bool(t["volume_valid"]):
        notes.append("invalid_volume")
    if t["delivery_status"] == "invalid":
        notes.append("delivery_invalid")
    elif t["delivery_status"] == "missing":
        notes.append("delivery_missing")

    base = prior[(~prior["special"]) & (prior["clean"])].tail(N)
    enough = len(base) >= N
    if not enough:
        notes.append(f"short_baseline_{len(base)}_of_{N}")

    # previous normal session; if it is invalid, fall back to the last valid one (P1-4)
    prev_normal_rows = prior[~prior["special"]]
    prev_any = prev_normal_rows.iloc[-1] if len(prev_normal_rows) else None
    rejected_previous = None
    staleness = None
    prev_n = prev_any
    if prev_any is not None and not bool(prev_any["clean"]):
        rejected_previous = prev_any["date"]
        notes.append("previous_normal_session_invalid")
        valid_rows = prev_normal_rows[prev_normal_rows["clean"]]
        if len(valid_rows):
            prev_n = valid_rows.iloc[-1]
            staleness = int((prev_normal_rows.index > valid_rows.index[-1]).sum())
            notes.append(f"previous_normal_context_stale_{staleness}")   # context only, not the return reference
        else:
            prev_n = None
            notes.append("no_valid_previous_normal_session")

    # the previous trading session, Muhurat included, must be stored to serve as the reference
    extra_prev = frozenset(df.loc[df["session_type"].isin(["unclassified_special", "unresolved_special"]), "date"])
    unresolved_dates = set(df.loc[df["session_type"] == "unresolved_special", "date"])
    expected_prev = _expected_prev_session(t["date"], holidays, extra_prev) if in_cov else None
    prev_ref = None
    if expected_prev is not None:
        hit = prior[prior["date"] == expected_prev]
        prev_ref = hit.iloc[-1] if len(hit) else None

    mismatch = None
    quarantine = not valid_t
    not_stored_special = None
    if in_cov:
        if prev_ref is None:
            if expected_prev in SPECIAL_SESSIONS:
                not_stored_special = expected_prev
                notes.append("known_special_session_not_stored")
            else:
                notes.append("previous_session_missing")
        elif not bool(prev_ref["clean"]):
            notes.append("expected_previous_session_invalid")
        elif _none(t["prev_close"]) is not None and _none(prev_ref["close"]) is not None:
            mismatch = (t["prev_close"] - prev_ref["close"]) / prev_ref["close"] * 100
            if abs(mismatch) > MAX_PREV_CLOSE_MISMATCH_PCT:
                quarantine = True
                notes.append("prev_close_mismatch")

    rng = t["range"] if valid_t else None
    close_loc = None
    if valid_t and rng is not None and rng > 0:
        if rng / t["close"] * 100 >= MIN_RANGE_PCT:
            close_loc = (t["close"] - t["low"]) / rng * 100
        else:
            notes.append("narrow_range_no_close_location")
    zero_range = bool(valid_t and rng == 0)
    if zero_range:
        notes.append("zero_range_bar")

    pn_close = prev_n["close"] if prev_n is not None else None      # context only, never a return reference
    # the return reference is the immediately previous trading session. If it is missing or
    # invalid, the return is withheld. An older session is never substituted.
    ret_ref = None
    if in_cov and expected_prev is not None:
        if prev_ref is None:
            notes.append("return_reference_missing")
        elif not bool(prev_ref["clean"]) or _none(prev_ref["close"]) is None:
            notes.append("return_reference_invalid")
        else:
            ret_ref = prev_ref
    ret_close = ret_ref["close"] if ret_ref is not None else None
    ret_date = ret_ref["date"] if ret_ref is not None else None
    # returns need a verified calendar: outside the covered years a missing session
    # cannot be detected, so direction and returns are withheld (P0-4)
    use_returns = ((not quarantine) and valid_t and in_cov and _none(ret_close) is not None)

    # Muhurat sessions between the previous normal session and today, from the calendar
    prev_n_date = prev_n["date"] if prev_n is not None else None
    intervening = [d for d in sorted(SPECIAL_SESSIONS)
                   if prev_n_date is not None and prev_n_date < d < t["date"]]

    gap_vs_exchange = None
    if (prev_ref is not None and valid_t and not quarantine and bool(prev_ref["clean"])
            and _none(prev_ref["close"]) is not None):
        gap_vs_exchange = (t["open"] - prev_ref["close"]) / prev_ref["close"] * 100

    m = {k: None for k in DAILY_KEYS}
    m.update({
        "date": t["date"],
        "session_type": t["session_type"],
        "special_session": False,
        "quarantined": quarantine,
        "ohlc_valid": bool(t["ohlc_valid"]),
        "volume_valid": bool(t["volume_valid"]),
        "calendar_covered": in_cov,
        "open": t["open"], "high": t["high"], "low": t["low"], "close": t["close"],
        "prev_close_field": t["prev_close"],
        "prev_stored_session": prev_ref["date"] if prev_ref is not None else None,
        "prev_stored_close": prev_ref["close"] if prev_ref is not None else None,
        "prev_close_mismatch_pct": mismatch,
        "known_special_session_not_stored": not_stored_special,
        "previous_normal_session": prev_n_date,
        "previous_normal_close": pn_close,
        "previous_normal_low": prev_n["low"] if use_returns and prev_n is not None and staleness is None else None,
        "return_reference_session": ret_date,
        "return_reference_close": ret_close if use_returns else None,
        "return_reference_policy": RETURN_REFERENCE_POLICY if in_cov else None,
        "direction": _direction(t["close"], ret_close) if use_returns else None,
        "close_to_close_pct": (t["close"] - ret_close) / ret_close * 100 if use_returns else None,
        "gap_pct": (t["open"] - ret_close) / ret_close * 100 if use_returns else None,
        "gap_vs_exchange_prev_close_pct": gap_vs_exchange,
        "open_to_close_pct": (t["close"] - t["open"]) / t["open"] * 100 if valid_t else None,
        "close_location_pct": close_loc,
        "zero_range_bar": zero_range,
        "intervening_special_sessions": intervening,
        "reference_provisional": bool(expected_prev and (
            SPECIAL_SESSION_SOURCES.get(expected_prev) == "inferred_from_volume"
            or expected_prev in unresolved_dates)),
        "rejected_previous_session": rejected_previous,
        "previous_normal_context_stale_sessions": staleness,
        "dly_pct": _none(t["dq_pct"]),
        "delivery_complete": bool(pd.notna(t["deliv_qty"])),
        "delivery_pct_file": _none(t["deliv_pct"]),
        "delivery_pct_mismatch": t["delivery_pct_mismatch"],
        "delivery_audit": t["delivery_audit"],
    })
    if t["delivery_pct_mismatch"]:
        notes.append("delivery_pct_mismatch")
    # Do not substitute clean rows for an integrity-withheld observation.
    # The price baseline remains unchanged; inspect the full normal span
    # covered by that baseline, including any unclean OHLC sessions.
    integrity_base = prior[(~prior["special"]) & prior["delivery_integrity"]]
    if len(base):
        integrity_base = integrity_base[integrity_base["date"] >= base.iloc[0]["date"]]
    m["delivery_baseline_integrity_sessions"] = integrity_base["date"].tolist()
    m["delivery_baseline_audit"] = integrity_base["delivery_audit"].tolist()
    delivery_blocked = bool(t["delivery_integrity"] or len(integrity_base))
    if delivery_blocked:
        notes.append("delivery_integrity_withheld")

    # P1-1: a corporate-action break anywhere in the 20-session window distorts the baseline
    window_all = prior[(~prior["special"])].tail(N)
    spans_ca = bool(window_all["prev_mismatch"].any()) if len(window_all) else False
    m["baseline_spans_corporate_action"] = spans_ca
    if spans_ca:
        notes.append("baseline_spans_corporate_action")

    if enough and not delivery_blocked:
        m["baseline_delivery_sessions_used"] = int(base["deliv_qty"].notna().sum())
    if enough and valid_t and not quarantine and not spans_ca:
        m["spread_ratio"] = _ratio(rng, base["range"].mean())
        m["volume_ratio"] = _ratio(t["volume"], base["volume"].mean())
        if delivery_blocked or not m["delivery_complete"]:
            pass  # measured pair or required window withheld
        elif m["baseline_delivery_sessions_used"] < DELIVERY_BASELINE_MIN:
            notes.append("delivery_baseline_insufficient")
        else:
            m["dly_qty_ratio"] = _ratio(t["deliv_qty"], base["deliv_qty"].mean())
            m["dly_pct_median_20"] = _none(base["dq_pct"].median())
            dq_std = base["dq_pct"].std(ddof=1)
            if pd.isna(dq_std) or dq_std < DELIVERY_STD_FLOOR:
                notes.append("delivery_low_variance_no_zscore")
            elif _none(t["dq_pct"]) is not None:
                m["dly_pct_zscore"] = (t["dq_pct"] - base["dq_pct"].mean()) / dq_std
        hi20, lo20 = base["high"].max(), base["low"].min()
        m["rolling_20_high"] = hi20
        m["rolling_20_low"] = lo20
        m["rolling_20_high_date"] = base.loc[base["high"].idxmax(), "date"]
        m["rolling_20_low_date"] = base.loc[base["low"].idxmin(), "date"]
        m["broke_20_high"] = bool(t["high"] > hi20)
        m["broke_20_low"] = bool(t["low"] < lo20)
        m["closed_above_20_high"] = bool(t["close"] > hi20)
        m["closed_below_20_low"] = bool(t["close"] < lo20)

        # ATR (true range over the last 14 clean sessions) and distances in ATR units (P3-1)
        b14 = base.tail(14)
        tr = pd.concat([b14["high"] - b14["low"],
                        (b14["high"] - b14["prev_close"]).abs(),
                        (b14["low"] - b14["prev_close"]).abs()], axis=1).max(axis=1)
        atr = float(tr.mean()) if len(tr) else None
        m["atr_14"] = atr
        if atr and atr > 0:
            m["breach_low_depth_atr"] = max(0.0, (lo20 - t["low"]) / atr)
            m["breach_high_depth_atr"] = max(0.0, (t["high"] - hi20) / atr)
        m["closed_back_inside_low"] = bool(t["low"] < lo20 and t["close"] >= lo20)
        m["closed_back_inside_high"] = bool(t["high"] > hi20 and t["close"] <= hi20)

        # sequence features over the prior sessions (P3-2)
        lows_pos = int(base["low"].values.argmin())
        m["bars_since_20bar_low"] = len(base) - lows_pos
        seq = list(base["low"].tail(5)) + [t["low"]]
        m["lower_lows_count_5"] = int(sum(seq[i] < seq[i - 1] for i in range(1, len(seq))))
        b10 = base.tail(10)
        up_v = b10.loc[b10["close"] > b10["prev_close"], "volume"].sum()
        dn_v = b10.loc[b10["close"] < b10["prev_close"], "volume"].sum()
        if dn_v > 0:
            m["up_down_volume_ratio_10"] = float(up_v) / float(dn_v)
        m["up_down_volume_state_10"] = ("all_up" if (up_v > 0 and dn_v == 0)
                                        else "all_down" if (dn_v > 0 and up_v == 0)
                                        else "no_direction" if (up_v == 0 and dn_v == 0)
                                        else "mixed")
        vol10 = b10["volume"].sum()
        m["progress_per_1m_shares_10"] = ((t["close"] - b10["close"].iloc[0]) / vol10 * 1e6
                                          if vol10 > 0 else None)
        if atr and atr > 0:
            m["tests_of_20bar_low_10"] = int((b10["low"] <= lo20 + 0.5 * atr).sum())

    # ---- P3: series, surveillance, events, robust baselines, index context, materiality ----
    ctx = ctx or {}
    tables = ctx.get("tables", {})
    series = ctx.get("series", "EQ")
    m["series"] = series
    m["delivery_metrics_meaningful"] = series == "EQ"
    if not m["delivery_metrics_meaningful"]:
        notes.append("delivery_not_meaningful")
        m["dly_qty_ratio"] = None
        m["dly_pct_zscore"] = None
        m["dly_pct_median_20"] = None
    stage = ctx.get("stage")
    m["surveillance_stage"] = stage if stage else ("none" if tables.get("surveillance") else "unknown")
    evs = ctx.get("all_events", [])
    m["events_on_day"] = [e for d, e in evs if d == t["date"]]
    m["event_day"] = bool(m["events_on_day"])
    if len(base):
        lo_d, hi_d = base["date"].iloc[0], base["date"].iloc[-1]
        m["events_in_baseline"] = sum(1 for d, _ in evs if lo_d <= d <= hi_d)

    clean_ok = valid_t and not quarantine and not spans_ca
    b250 = prior[(~prior["special"]) & (prior["clean"])].tail(250)
    integrity_250 = prior[(~prior["special"]) & prior["delivery_integrity"]]
    if len(b250):
        integrity_250 = integrity_250[integrity_250["date"] >= b250.iloc[0]["date"]]
    rank_blocked = bool(t["delivery_integrity"] or len(integrity_250))
    m["delivery_250_integrity_sessions"] = integrity_250["date"].tolist()
    m["delivery_250_audit"] = integrity_250["delivery_audit"].tolist()
    if rank_blocked and "delivery_integrity_withheld" not in notes:
        notes.append("delivery_integrity_withheld")
    m["delivery_coverage_250"] = None if rank_blocked else int(b250["dq_pct"].notna().sum())
    if clean_ok:
        m["volume_pct_rank_250"] = _pct_rank(t["volume"], b250["volume"])
        dq_std_250 = b250["dq_pct"].std(ddof=1)
        dq_cov_250 = int(b250["dq_pct"].notna().sum())
        covered_250 = len(b250) > 0 and dq_cov_250 >= 0.8 * len(b250)   # R11: same coverage rule, 250 window
        if not rank_blocked and m["delivery_metrics_meaningful"] and len(b250) and not covered_250:
            notes.append("delivery_250_insufficient")
        if (not rank_blocked and m["delivery_complete"] and m["delivery_metrics_meaningful"] and covered_250 and pd.notna(dq_std_250)
                and dq_std_250 >= DELIVERY_STD_FLOOR):
            m["delivery_pct_rank_250"] = _pct_rank(t["dq_pct"], b250["dq_pct"])
        if enough:
            m["volume_ratio_median_20"] = _ratio(t["volume"], base["volume"].median())
            m["spread_ratio_median_20"] = _ratio(rng, base["range"].median())

    # index and sector context: beta over up to 60 overlapping sessions
    idx = ctx.get("index")
    m["index_context_available"] = idx is not None
    if idx is not None and clean_ok and enough:
        # Beta over up to 60 clean normal sessions. Each observation is a return over one calendar
        # interval: from the calendar-defined previous trading session to the session. Both the stock
        # and the index need a valid close at both ends. Missing sessions are not bridged.
        clean_close = dict(zip(df.loc[df["clean"], "date"], df.loc[df["clean"], "close"]))
        pool_dates = prior[(~prior["special"]) & (prior["clean"])].tail(60)["date"].tolist()
        pairs = []
        for d_ in pool_dates:
            p_ = _expected_prev_session(d_, holidays, extra_prev)
            if p_ is None or p_ not in clean_close or d_ not in clean_close:
                continue
            if d_ not in idx.index or p_ not in idx.index:
                continue
            pairs.append((clean_close[d_] / clean_close[p_] - 1, idx[d_] / idx[p_] - 1))
        joined = pd.DataFrame(pairs, columns=["r", "ix"])
        if len(joined) >= 20 and joined["ix"].var() > 0:
            beta = float(joined["r"].cov(joined["ix"]) / joined["ix"].var())
            m["beta_60"] = beta
    # today's index return uses the same reference as the stock. It is reported whenever the reference
    # exists; the excess return additionally needs a beta.
    # The index return depends on the calendar and on valid index closes, not on the stock bar:
    # it is a market fact over the same trading-session interval. The excess return also needs
    # the stock's own return and a beta.
    ix_ref, ix_today = _index_return(ctx, t["date"], in_cov, holidays, extra_prev)
    m["index_reference_session"] = ix_ref
    m["index_c2c_pct"] = ix_today
    if ix_today is not None and clean_ok and m["close_to_close_pct"] is not None and m["beta_60"] is not None:
        m["excess_return_pct"] = float(m["close_to_close_pct"] - m["beta_60"] * ix_today)

    # materiality gate and conflict flags: abstain when nothing new has happened
    trig, conflicts = [], []
    atr = m.get("atr_14")
    if clean_ok:
        v = m["volume_ratio"]
        if v is not None and v > 2:
            trig.append("volume_high")
        if v is not None and v < 0.5:
            trig.append("volume_low")
        if m["broke_20_high"]:
            trig.append("new_20bar_high")
        if m["broke_20_low"]:
            trig.append("new_20bar_low")
        if m["closed_back_inside_low"] or m["closed_back_inside_high"]:
            trig.append("level_reclaim")
        if (m["breach_low_depth_atr"] or 0) > 0 or (m["breach_high_depth_atr"] or 0) > 0:
            trig.append("level_breach")
        if m["spread_ratio"] is not None and m["spread_ratio"] > 2:
            trig.append("spread_wide")
        if atr and ret_close is not None:
            m["gap_in_atr"] = abs(t["open"] - ret_close) / atr
            if m["gap_in_atr"] > 1.5:
                trig.append("gap_large")
        pr = m["delivery_pct_rank_250"]
        if pr is not None and (pr > 95 or pr < 5):
            trig.append("delivery_extreme")
        if m["event_day"]:
            trig.append("event_day")
        cl = m["close_location_pct"]
        d_dir = m["direction"]
        if v is not None and v > 2 and cl is not None and cl < 30 and d_dir == "advanced":
            conflicts.append("high_effort_up_weak_close")
        if v is not None and v > 2 and cl is not None and cl > 70 and d_dir == "declined":
            conflicts.append("high_effort_down_strong_close")
        if pr is not None and pr >= 80 and d_dir == "declined":
            conflicts.append("high_delivery_down_move")
    m["materiality_triggers"] = trig
    m["materiality_pass"] = bool(trig)
    if not clean_ok:
        m["abstain_reason"] = "data_quality"
    else:
        m["abstain_reason"] = None if trig else "no_new_evidence"
    m["conflict_flags"] = conflicts

    start = base["date"].iloc[0] if len(base) else df["date"].iloc[0]
    if in_cov:
        miss_all = _missing_sessions(df, start, t["date"], holidays, limit=None)
        m["missing_sessions"] = miss_all[:10]
        m["missing_sessions_count"] = len(miss_all)
    m["baseline_start"] = base["date"].iloc[0] if len(base) else None
    m["baseline_end"] = base["date"].iloc[-1] if len(base) else None
    m["baseline_sessions_used"] = len(base)
    m["notes"] = notes
    return m


# ---------- weekly ----------
def _week_verified(wk):
    """A week is verified only when every day of it (Monday to Sunday) lies in covered years."""
    start = pd.Timestamp(wk)
    return all((start + pd.Timedelta(days=k)).year in COVERAGE_YEARS for k in range(7))


def _expected_sessions(wk, holidays):
    """Trading sessions expected in the Monday-to-Sunday week starting wk: weekdays that are not
    holidays, plus any special session (Muhurat and others) falling in that week."""
    mon, fri = pd.Timestamp(wk), pd.Timestamp(wk) + pd.Timedelta(days=4)
    exp = [d for d in pd.bdate_range(mon, fri).strftime("%Y-%m-%d") if d not in holidays]
    exp += [s for s in SPECIAL_SESSIONS if _week_start(s) == wk and s not in exp]
    return sorted(exp)


def _weekly_table(df, holidays):
    """One canonical aggregation used by Weekly metrics and report context."""
    d = df[(~df["special"]) & (df["clean"])].copy()
    if d.empty:
        return pd.DataFrame()
    d["week"] = d["date"].apply(_week_start)

    rows = []
    for wk, g in d.groupby("week", sort=True):
        g = g.sort_values("date")
        gd = g[g["deliv_qty"].notna()]
        dq_n = len(gd)
        dq_sum = gd["deliv_qty"].sum() if dq_n else None
        vol_dq = gd["volume"].sum() if dq_n else None
        rows.append({
            "week": wk, "n": len(g),
            "first": g["date"].iloc[0], "last": g["date"].iloc[-1],
            "open": g["open"].iloc[0],
            "high": g["high"].max(), "low": g["low"].min(),
            "close": g["close"].iloc[-1], "first_prev_close": g["prev_close"].iloc[0],
            "range": g["high"].max() - g["low"].min(),
            "vol_sum": g["volume"].sum(),
            "dq_n": dq_n, "dq_sum": dq_sum,
            "dly_pct": dq_sum / vol_dq * 100 if (dq_n and vol_dq > 0) else None,
            "dq_per_session": dq_sum / dq_n if dq_n else None,
        })
    # presence: a clean normal or special bar. Unresolved and unclassified sessions are not
    # presence; they are named separately and make their week incomplete.
    present_types = ["normal", "muhurat", "special"]
    clean_dates = set(df.loc[df["clean"] & df["session_type"].isin(present_types), "date"])
    unresolved_dates = set(df.loc[df["session_type"].isin(["unresolved_special", "unclassified_special"]), "date"])
    for r in rows:
        exp = _expected_sessions(r["week"], holidays)
        r["unresolved_full"] = sorted(d for d in unresolved_dates if _week_start(d) == r["week"])
        r["missing_full"] = [e for e in exp if e not in clean_dates and e not in unresolved_dates]
        r["data_complete"] = not r["missing_full"] and not r["unresolved_full"]
        r["verified"] = _week_verified(r["week"])
        r["eligible"] = bool(r["verified"] and r["data_complete"])
    return pd.DataFrame(rows)


def _weekly_status(cur, today, holidays):
    cur_week = cur["week"]
    tday = pd.Timestamp(today)
    friday = pd.Timestamp(cur_week) + pd.Timedelta(days=4)
    week_specials = [s for s in SPECIAL_SESSIONS if _week_start(s) == cur_week]
    week_end = max([friday] + [pd.Timestamp(s) for s in week_specials])
    cutoff = min(tday, week_end).strftime("%Y-%m-%d")
    missing_to_date = [e for e in cur["missing_full"] if e <= cutoff]
    unresolved_week = list(cur["unresolved_full"])
    if tday >= week_end:
        calendar_done = True
    else:
        # sessions still to come: weekdays that are not holidays, and special sessions
        rest = [x for x in pd.date_range(tday + pd.Timedelta(days=1), week_end)
                if (x.dayofweek < 5 and x.strftime("%Y-%m-%d") not in holidays)
                or x.strftime("%Y-%m-%d") in SPECIAL_SESSIONS]
        calendar_done = not rest
    cur_verified = bool(cur["verified"])
    if not cur_verified:
        status = "unverified_calendar"  # outside covered years the calendar is assumed, not verified
    elif calendar_done and (missing_to_date or unresolved_week):
        status = "incomplete_data"     # the calendar has closed the week, but sessions are missing or unresolved
    elif calendar_done:
        status = "complete"
    else:
        status = "week to date"
    return status, missing_to_date, unresolved_week


def _weekly_metrics(df, holidays=frozenset()):
    today = df.iloc[-1]["date"]
    cur_week = _week_start(today)
    out = {k: None for k in WEEK_KEYS}
    out["week_start"] = cur_week

    wt = _weekly_table(df, holidays)
    if wt.empty:
        out["week_status"] = "unavailable"
        out["notes"] = ["no_valid_normal_sessions"]
        return out
    integrity = df[(~df["special"]) & df["delivery_integrity"]].copy()
    integrity["week"] = integrity["date"].apply(_week_start)
    unresolved_dates = set(df.loc[df["session_type"].isin(["unresolved_special", "unclassified_special"]), "date"])
    cur_rows = wt[wt["week"] == cur_week]
    if cur_rows.empty:
        out["week_status"] = "unavailable"
        out["notes"] = ["no_valid_normal_sessions_this_week"]
        return out
    cur = cur_rows.iloc[0]

    status, missing_to_date, unresolved_week = _weekly_status(cur, today, holidays)
    cur_verified = bool(cur["verified"])
    friday = pd.Timestamp(cur_week) + pd.Timedelta(days=4)
    partial = status != "complete"

    before = wt[wt["week"] < cur_week]
    complete_before = before[before["eligible"]]
    prior_all = complete_before[complete_before["n"] >= MIN_WEEK_SESSIONS].tail(N)
    enough = len(prior_all) >= N
    measured_integrity = integrity[integrity["week"] == cur_week]
    baseline_integrity = integrity[integrity["week"].isin(prior_all["week"])]
    delivery_blocked = bool(len(measured_integrity) or len(baseline_integrity))
    out["delivery_audit"] = measured_integrity["delivery_audit"].tolist()
    out["delivery_baseline_integrity_sessions"] = baseline_integrity["date"].tolist()
    out["delivery_baseline_audit"] = baseline_integrity["delivery_audit"].tolist()
    range_base = complete_before[complete_before["n"] >= RANGE_BASELINE_WEEK_SESSIONS].tail(N)

    # the prior week is the immediately preceding calendar week, and it is a structural reference
    # only if it is complete. It is never replaced by an older week.
    prev_mon = (pd.Timestamp(cur_week) - pd.Timedelta(days=7)).strftime("%Y-%m-%d")
    prev_row = before[before["week"] == prev_mon]
    prev_week = None
    prior_notes = []
    if prev_row.empty:
        if _week_verified(prev_mon):
            n_expected = len(_expected_sessions(prev_mon, holidays))
            prior_notes.append(f"prior_week_missing_{prev_mon}_expected_{n_expected}")
        else:
            prior_notes.append(f"prior_week_missing_{prev_mon}_unverified_calendar")
    elif not bool(prev_row.iloc[0]["verified"]):
        prior_notes.append(f"prior_week_unverified_calendar_{prev_mon}")
    elif not bool(prev_row.iloc[0]["data_complete"]):
        miss = prev_row.iloc[0]["missing_full"]
        unres = prev_row.iloc[0]["unresolved_full"]
        prior_notes.append(f"prior_week_incomplete_{prev_mon}_missing_{len(miss)}_unresolved_{len(unres)}")
    else:
        prev_week = prev_row.iloc[0]

    if prev_week is not None:
        anchor, anchor_name = prev_week["close"], "prior_week_close"
    else:
        anchor, anchor_name = cur["first_prev_close"], "first_session_prev_close"

    rng = cur["range"]
    close_loc = None
    if rng > 0 and rng / cur["close"] * 100 >= MIN_RANGE_PCT:
        close_loc = (cur["close"] - cur["low"]) / rng * 100

    # exclusions and holidays inside this week (P1-2): explain a short week only by what excluded it
    raw_week = df[df["date"].apply(_week_start) == cur_week]
    excl_invalid = [r.date for r in raw_week.itertuples(index=False)
                    if r.session_type == "normal" and not r.clean]
    excl_special = [r.date for r in raw_week.itertuples(index=False) if r.special]
    excl_recognised_special = [r.date for r in raw_week.itertuples(index=False)
                               if r.session_type in ("muhurat", "special")]
    weekdays = pd.bdate_range(cur_week, friday).strftime("%Y-%m-%d")   # whole week, not just to the cutoff
    hol_in_week = [x for x in weekdays if x in holidays]

    notes = list(prior_notes)
    if status == "incomplete_data":
        notes.append("incomplete_week_data")
    if not cur_verified:
        notes.append("calendar_unverified")
    if unresolved_week:
        notes.append("sessions_unresolved")
    if partial:
        notes.append("partial_week")
    elif cur["n"] < RANGE_BASELINE_WEEK_SESSIONS:
        reasons = []
        if excl_invalid:
            reasons.append("sessions_excluded_invalid")
        if excl_recognised_special:
            reasons.append("special_session_excluded")
        if hol_in_week:
            reasons.append("holiday_shortened_week")
        if reasons:
            notes.extend(reasons)     # every applicable reason is named, none is hidden
        elif not unresolved_week:
            notes.append("unexplained_short_week")
    if delivery_blocked:
        notes.append("delivery_integrity_withheld")
    if cur["dq_n"] < cur["n"] and measured_integrity.empty:
        notes.append("delivery_partial")

    out.update({
        "week_status": status,
        "week_partial": partial,
        "week_missing_sessions": missing_to_date,
        "week_unresolved_sessions": unresolved_week,
        "week_calendar_verified": cur_verified,
        "week_data_complete": not missing_to_date and not unresolved_week,
        "week_sessions": int(cur["n"]),
        "week_delivery_sessions": int(cur["dq_n"]),
        "week_high": cur["high"], "week_low": cur["low"], "week_close": cur["close"],
        "week_open": cur["open"], "week_first_session": cur["first"], "week_last_session": cur["last"],
        "week_gap_pct": (cur["open"] - anchor) / anchor * 100 if anchor_name == "prior_week_close" else None,
        "week_open_to_close_pct": (cur["close"] - cur["open"]) / cur["open"] * 100,
        "week_anchor": anchor_name,
        "week_anchor_close": anchor,
        "week_result_pct": (cur["close"] - anchor) / anchor * 100,
        "week_direction": _direction(cur["close"], anchor),
        "week_close_location_pct": close_loc,
        "week_dly_pct": _none(cur["dly_pct"]) if measured_integrity.empty else None,
        "prior_weeks_used": len(prior_all),
        "excluded_invalid_sessions": excl_invalid,
        "excluded_special_sessions": excl_special,
        "holidays_in_week": hol_in_week,
    })

    # P1-1 (weekly): a corporate-action break inside the baseline window withholds the ratios
    spans_w = False
    if enough:
        # only breaks inside the weeks actually used as the baseline
        # a break anywhere inside the calendar span the baseline covers, including weeks that were
        # excluded from the baseline as incomplete (their own break makes them incomplete)
        base_start = prior_all["week"].min()
        mism = df[(df["prev_mismatch"]) & (~df["special"]) & (df["date"] < cur_week)]
        spans_w = bool((mism["date"] >= base_start).any())
    if spans_w:
        notes.append("baseline_spans_corporate_action")
    if enough:
        # the baseline exists whether or not its ratios are publishable
        out["week_baseline_start"] = prior_all["week"].min()
        out["week_baseline_end"] = prior_all["week"].max()
        full_dq = int((prior_all["dq_n"] == prior_all["n"]).sum())
        if not delivery_blocked:
            out["week_baseline_full_delivery_weeks"] = f"{full_dq}_of_{len(prior_all)}"
    if not cur_verified:
        # the current week's calendar decides first; a sufficient baseline cannot override it
        out["week_ratio_basis"] = "Unavailable: calendar unverified"
    elif enough and not spans_w:
        out["prior_20_week_high"] = prior_all["high"].max()
        out["prior_20_week_low"] = prior_all["low"].min()
        cur_vol_ps = cur["vol_sum"] / cur["n"]
        base_vol_ps = (prior_all["vol_sum"] / prior_all["n"]).mean()
        out["week_volume_ratio"] = _ratio(cur_vol_ps, base_vol_ps)
        if not delivery_blocked:
            if _none(cur["dq_per_session"]) is not None:
                out["week_dly_qty_ratio"] = _ratio(cur["dq_per_session"], prior_all["dq_per_session"].mean())
            out["week_dly_pct_median_20"] = _none(prior_all["dly_pct"].median())
        if not partial and cur["n"] >= RANGE_BASELINE_WEEK_SESSIONS and len(range_base) >= N:
            out["week_range_ratio"] = _ratio(rng, range_base["range"].mean())
        else:
            notes.append("week_range_ratio_unavailable")
        out["week_ratio_basis"] = "average per session vs prior 20 weeks' average per session"
    elif enough:
        # baseline is complete; the ratios are withheld because of the corporate action (noted above)
        out["week_ratio_basis"] = "Unavailable: corporate-action break inside the 20-week baseline window"
    else:
        notes.append(f"short_week_baseline_{len(prior_all)}_of_{N}")
        out["week_ratio_basis"] = "Unavailable: fewer than 20 prior comparable weeks"

    if prev_week is not None:
        out.update({
            "prior_week_start": prev_week["week"],
            "prior_week_sessions": int(prev_week["n"]),
            "prior_week_high": prev_week["high"],
            "prior_week_low": prev_week["low"],
            "prior_week_close": prev_week["close"],
            "breached_prior_week_high": bool(cur["high"] > prev_week["high"]),
            "breached_prior_week_low": bool(cur["low"] < prev_week["low"]),
            "closed_above_prior_week_low": bool(cur["close"] > prev_week["low"]),
            "closed_below_prior_week_low": bool(cur["close"] < prev_week["low"]),
            "week_high_vs_prior": ("higher" if cur["high"] > prev_week["high"]
                                   else "lower" if cur["high"] < prev_week["high"] else "equal"),
            "week_low_vs_prior": ("higher" if cur["low"] > prev_week["low"]
                                  else "lower" if cur["low"] < prev_week["low"] else "equal"),
        })

    if prev_week is not None:
        unit = float(prior_all["range"].mean()) if (enough and not spans_w) else None
        low_depth = None
        high_depth = None
        if unit and unit > 0:
            low_depth = max(0.0, (prev_week["low"] - cur["low"]) / unit)
            high_depth = max(0.0, (cur["high"] - prev_week["high"]) / unit)
        out["breach_prior_week_low_depth"] = low_depth
        out["breach_prior_week_high_depth"] = high_depth

    if partial:
        for old, new in PARTIAL_RENAME.items():
            out[new] = out.pop(old, None)
            out[old] = None
    out["notes"] = notes
    return out


def daily_metrics(df, holidays=frozenset(), ctx=None):
    """Daily metrics, JSON-safe whether called directly or through compute_layer1."""
    if "identity_blocked" in df and df["identity_blocked"].any():
        if bool(df.iloc[-1]["identity_blocked"]):
            t = df.iloc[-1]
            out = _observed_only(t, ["identity_withheld"], _in_coverage(t["date"]))
            out["quarantined"] = True
            return _clean(out)
        df = df.iloc[int(np.flatnonzero(df["identity_blocked"].to_numpy())[-1])+1:].reset_index(drop=True)
    return _clean(_daily_metrics(df, holidays, ctx))


def weekly_metrics(df, holidays=frozenset()):
    """Weekly metrics, JSON-safe whether called directly or through compute_layer1."""
    if "identity_blocked" in df and df["identity_blocked"].any():
        if bool(df.iloc[-1]["identity_blocked"]):
            out = {k: None for k in WEEK_KEYS}
            out.update(week_start=_week_start(df.iloc[-1]["date"]), week_status="unavailable", week_data_complete=False, notes=["identity_withheld"])
            return out
        df = df.iloc[int(np.flatnonzero(df["identity_blocked"].to_numpy())[-1])+1:].reset_index(drop=True)
    return _clean(_weekly_metrics(df, holidays))


# ---------- entry point ----------
def compute_equity(symbol, day, db=DB):
    """Canonical ordinary NSE equity entry; a scope override is not accepted."""
    return compute_layer1(symbol, day, db=db, primary_scope="EQ")


def compute_layer1(symbol, day, db=DB, primary_scope=None):
    """General engine: EQ or explicit ALL research; omitted/None fails closed."""
    df = load_bars(symbol, day, db, primary_scope)
    holidays, conflicts, table_set = df.attrs["calendar"]     # resolved once, in load_bars
    table_rows = len(table_set)
    ctx = load_context(db, symbol, day)
    out = {
        "engine_version": ENGINE_VERSION,
        "schema_version": SCHEMA_VERSION,
        "rounding_policy": ROUNDING_POLICY,
        "context_tables": ctx["tables"],
        "symbol": symbol,
        "as_of": day,
        "provenance": {
            "holiday_sources": [HOLIDAY_SOURCES[y] for y in sorted(COVERAGE_YEARS) if y in HOLIDAY_SOURCES],
            "calendar_coverage_years": sorted(COVERAGE_YEARS),
            "holidays_table_rows": table_rows,
            "holiday_table_conflicts": sorted(table_set & set(df["date"])),
            "calendar_conflicts": conflicts,
            "special_sessions": {d: {"name": n, "source": SPECIAL_SESSION_SOURCES.get(d, "unknown")}
                                 for d, n in SPECIAL_SESSIONS.items()},
        },
        "daily": daily_metrics(df, holidays, ctx),
        "weekly": weekly_metrics(df, holidays),
    }
    return _clean(out)


# ---------- Gate 1 availability, canonical EQ story entry ----------

def story_layer1(db_path, symbol, trade_date):
    """Canonical EQ-only story input with the unchanged Gate 1 availability contract.

    Scope is fixed before availability; no scope-status field or research override.
    The ordinary metric entry and legacy research/quality callers remain unchanged.
    """
    # Import lazily: ingestion/gating uses this metric module.
    import milestone1 as G
    with G._conn(db_path) as c:
        interruption = c.execute("""SELECT first_non_eq_session,observed_series FROM series_interruptions
            WHERE symbol=? AND status IN ('open','closed') AND first_non_eq_session<=?
            AND (first_eq_after IS NULL OR first_eq_after>?) ORDER BY first_non_eq_session DESC LIMIT 1""",
            (symbol,trade_date,trade_date)).fetchone()
        bar = c.execute("SELECT date,series,prev_close,open,high,low,close,volume FROM bars WHERE symbol=? AND date=?",
                        (symbol,trade_date)).fetchone()
        prior = c.execute("SELECT date,close FROM bars WHERE symbol=? AND series='EQ' AND date<=? "
                          "ORDER BY date DESC LIMIT 1",(symbol,trade_date)).fetchone()
    bar = dict(bar) if bar else None
    prior = dict(prior) if prior else None
    interruption = dict(interruption) if interruption else None
    status = "PAUSED" if interruption else ("AVAILABLE" if bar and bar["series"] == "EQ" else "UNAVAILABLE")
    if status != "AVAILABLE":
        reason = ("EQ series interruption" if status == "PAUSED" else "No verified EQ bar is available")
        return {"metrics": None, "bar": bar, "prior": prior, "interruption": interruption,
                "daily_gate": None, "weekly_gate": None, "delivery_observation_pct": None,
                "availability": {"session_status": status, "baseline_n": None, "baseline_window": 20,
                                 "baseline_reliable": False, "delivery_available": False,
                                 "delivery_baseline_reliable": False, "week_complete": None,
                                 "weekly_comparison_reliable": False, "weekly_candle_available": False,
                                 "week_in_progress": None, "week_status": None, "weekly_ratio_basis": None,
                                 "special_session": None, "close_comparison_available": False,
                                 "close_location_available": False, "gap_and_intraday_available": False,
                                 "prior_week_return_available": False, "prior_week_low_available": False,
                                 "gates": [{"scope":"session","name":"eq_session","passed":False,"reason":reason}]}}
    metrics = compute_equity(symbol, trade_date, db=db_path)
    d, w = metrics["daily"], metrics["weekly"]
    daily = G.gate_story_daily(db_path, symbol, trade_date)
    weekly = G.gate_story_weekly(db_path, symbol, trade_date, w)
    n = d.get("baseline_sessions_used")
    n_valid = isinstance(n, int) and not isinstance(n, bool) and n >= 0
    enough = n_valid and n >= 20
    def finite(value):
        try:
            return value is not None and not isinstance(value, bool) and math.isfinite(value)
        except TypeError:
            return False
    ratio_values = (d.get("spread_ratio"), d.get("volume_ratio"))
    ratios_present = all(finite(v) for v in ratio_values)
    pv_ok = bool(daily["price_volume"]["allowed"])
    delivery_value, delivery_reason = G.delivery_visible(db_path, symbol, trade_date)
    pct_valid = finite(delivery_value)
    partial = bool(w.get("week_partial"))
    prefix = "wtd_" if partial else "week_"
    candle = [w.get(prefix + k) for k in ("high", "low", "close")]
    candle_ok = (w.get("week_status") in ("complete", "week to date")
                 and w.get("week_data_complete") is True
                 and all(finite(v) for v in candle))
    week_complete = (w.get("week_status") == "complete" and not partial
                     and w.get("week_data_complete") is True)
    def item(scope, name, passed, reason):
        return {"scope": scope, "name": name, "passed": bool(passed), "reason": None if passed else reason}
    def readable(reasons, fallback):
        return "; ".join(r.removeprefix("withheld: ").replace("observed_non_eq_series:", "non-EQ ")
                         for r in reasons) or fallback
    count_reason = f"{n} of 20 prior sessions" if n_valid else "prior-session count unavailable"
    gates = [
        item("daily_baseline", "min_prior_sessions", enough, count_reason),
        item("daily_baseline", "price_volume_gate", pv_ok,
             readable(daily["price_volume"]["reasons"], "price and volume comparison unavailable")),
        item("daily_baseline", "ratio_values", ratios_present, "range or volume ratio unavailable"),
        item("daily_reference", "close_reference", finite(d.get("close_to_close_pct")),
             "Previous-close comparison is unavailable"),
        item("delivery", "delivery_observation", pct_valid, delivery_reason),
        item("delivery_baseline", "delivery_gate", daily["delivery"]["allowed"],
             readable(daily["delivery"]["reasons"], "delivery comparison unavailable")),
        item("weekly", "weekly_gate", weekly["allowed"],
             readable(weekly["reasons"], "weekly comparison unavailable")),
        item("weekly_candle", "weekly_candle", candle_ok, "weekly candle incomplete or unavailable"),
    ]
    availability = {
        "session_status": status,
        "baseline_n": n if n_valid else None, "baseline_window": 20,
        "baseline_reliable": bool(enough and pv_ok and ratios_present),
        "delivery_available": bool(pct_valid),
        "delivery_baseline_reliable": bool(daily["delivery"]["allowed"]),
        "week_complete": bool(week_complete), "weekly_comparison_reliable": bool(weekly["allowed"]),
        "weekly_candle_available": bool(candle_ok), "week_in_progress": bool(partial),
        "week_status": w.get("week_status"),
        "weekly_ratio_basis": w.get("week_ratio_basis") or "Weekly ratio status is unavailable.",
        "special_session": d.get("session_type") != "normal",
        "close_comparison_available": finite(d.get("close_to_close_pct")),
        "close_location_available": finite(d.get("close_location_pct")),
        "gap_and_intraday_available": finite(d.get("gap_pct")) and finite(d.get("open_to_close_pct")),
        "prior_week_return_available": finite(w.get(prefix + "result_pct")),
        "prior_week_low_available": finite(w.get("prior_week_low")),
        "gates": gates,
    }
    return {"metrics": metrics, "availability": availability, "delivery_observation_pct": delivery_value,
            "daily_gate": daily, "weekly_gate": weekly, "bar": bar, "prior": prior,
            "interruption": interruption}


def _publication_at(db_path, symbol, trade_date):
    """Gate-approved scalar facts at a single cutoff; never expand history here."""
    layer = story_layer1(db_path, symbol, trade_date)
    a = layer["availability"]
    if a["session_status"] != "AVAILABLE":
        raise ValueError(a["gates"][0]["reason"])
    d, w = layer["metrics"]["daily"], layer["metrics"]["weekly"]
    prefix = "wtd_" if a["week_in_progress"] else "week_"
    def daily(key, permitted=True):
        return d.get(key) if permitted else None
    def weekly(key, permitted=True):
        return w.get(key) if permitted else None
    pv = a["baseline_reliable"]
    delivery = a["delivery_baseline_reliable"]
    comparison = a["weekly_comparison_reliable"]
    candle = a["weekly_candle_available"]
    return {
        "daily": {
            "date": d["date"], "special_session": a["special_session"],
            "prev_close": daily("return_reference_close", a["close_comparison_available"]),
            **{k: daily(k) for k in ("open", "high", "low", "close")},
            "close_to_close_pct": daily("close_to_close_pct", a["close_comparison_available"]),
            "gap_pct": daily("gap_pct", a["gap_and_intraday_available"]),
            "close_location_pct": daily("close_location_pct", a["close_location_available"]),
            "spread_ratio": daily("spread_ratio", pv), "volume_ratio": daily("volume_ratio", pv),
            "dly_qty_ratio": daily("dly_qty_ratio", delivery),
            "dly_pct": layer["delivery_observation_pct"],
            "dly_pct_median_20": daily("dly_pct_median_20", delivery),
            "baseline_sessions_used": a["baseline_n"],
            "rolling_20_high": daily("rolling_20_high", pv),
            "rolling_20_low": daily("rolling_20_low", pv),
            "rolling_20_high_date": daily("rolling_20_high_date", pv),
            "rolling_20_low_date": daily("rolling_20_low_date", pv),
            "previous_normal_low": daily("previous_normal_low"),
            "effort_result": effort_result(daily("volume_ratio", pv),
                                           daily("close_to_close_pct", a["close_comparison_available"])),
        },
        "weekly": {
            "week_start": w["week_start"], "week_status": a["week_status"],
            "sessions": weekly(prefix + "sessions"),
            **{k: weekly(prefix + k, candle) for k in ("open", "high", "low", "close", "close_location_pct", "dly_pct",
                                                       "first_session", "last_session", "open_to_close_pct")},
            "gap_pct": weekly(prefix + "gap_pct", comparison and w.get("week_anchor") == "prior_week_close"),
            "result_pct": weekly(prefix + "result_pct", comparison and a["prior_week_return_available"]
                                 and w.get("week_anchor") == "prior_week_close"),
            "range_ratio": weekly(prefix + "range_ratio", comparison),
            "volume_ratio": weekly(prefix + "volume_ratio", comparison),
            "dly_qty_ratio": weekly(prefix + "dly_qty_ratio", comparison),
            "dly_pct_median_20": weekly("week_dly_pct_median_20", comparison),
            "prior_weeks_used": weekly("prior_weeks_used"),
            **{k: weekly(k, comparison) for k in ("prior_week_start", "prior_week_high",
                                                   "prior_week_low", "prior_week_close")},
            "high_vs_prior": weekly(prefix + "high_vs_prior", comparison),
            "low_vs_prior": weekly(prefix + "low_vs_prior", comparison),
            "prior_20_week_high": weekly("prior_20_week_high", comparison),
            "prior_20_week_low": weekly("prior_20_week_low", comparison),
            "effort_result": effort_result(weekly(prefix + "volume_ratio", comparison),
                                         weekly(prefix + "result_pct", comparison and a["prior_week_return_available"]
                                                and w.get("week_anchor") == "prior_week_close")),
        },
    }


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


def effort_result(volume_ratio, result_pct):
    if volume_ratio is None or result_pct is None:
        return "Unavailable"
    return f"{effort_label(volume_ratio)} effort, {result_label(result_pct)}"


def _report_number(value, suffix="", signed=False):
    if value is None:
        return "Unavailable"
    return (f"{value:+.2f}" if signed else f"{value:,.2f}") + suffix


def _report_date_range(first, last):
    a, b = pd.Timestamp(first), pd.Timestamp(last)
    if a.year == b.year and a.month == b.month:
        return f"{a.day} to {b.day} {b.strftime('%b %Y')}"
    if a.year == b.year:
        return f"{a.day} {a.strftime('%b')} to {b.day} {b.strftime('%b %Y')}"
    return f"{a.day} {a.strftime('%b %Y')} to {b.day} {b.strftime('%b %Y')}"


def _report_rows(db_path, symbol, day):
    df = load_bars(symbol, day, db_path, primary_scope="EQ")
    holidays, _, _ = df.attrs["calendar"]
    return df, _weekly_table(df, holidays)


def canonical_week_table(db_path, symbol, day):
    """Canonical aggregation for inspection, including eligibility of every row.
    This is not the publication projection; raw incomplete candles are audit context.
    """
    df, wt = _report_rows(db_path, symbol, day)
    if wt.empty:
        return wt
    # Measured integrity suppresses the weekly delivery evidence, not the price candle.
    bad = df[(~df["special"]) & df["delivery_integrity"]]["date"].map(_week_start)
    wt = wt.copy()
    holidays, _, _ = df.attrs["calendar"]
    wt["week_status"] = [_weekly_status(row, day, holidays)[0] for row in wt.to_dict("records")]
    wt["delivery_integrity_withheld"] = wt["week"].isin(bad)
    for k in ("dly_pct", "dq_sum", "dq_per_session"):
        wt.loc[wt["delivery_integrity_withheld"], k] = None
    return wt


def _historical_daily_lines(db_path, symbol, dates, summary):
    lines = []
    for day in dates:
        # The same publication path, independently evaluated at this date.
        d = _publication_at(db_path, symbol, day)["daily"]
        r = _report_number(d["close_to_close_pct"], "%", signed=True)
        cl = _report_number(d["close_location_pct"], "%")
        vr = _report_number(d["volume_ratio"], "x")
        if summary:
            lines.append(f"{day}: result {r}, spread {_report_number(d['spread_ratio'], 'x')}, "
                         f"volume {vr} vs prior 20 sessions, close within range {cl}, "
                         f"delivery {_report_number(d['dly_pct'], '%')}")
        else:
            lines.append(f"{day}: result {r}, close within range {cl}, volume vs prior 20 {vr}, "
                         f"high {_report_number(d['high'])}, low {_report_number(d['low'])}, close {_report_number(d['close'])}")
    return " | ".join(lines) if lines else "Unavailable"


def _previous_session_context(db_path, symbol, day, df):
    dates = df.loc[(df["date"] < day) & (df["session_type"] == "normal"), "date"].tail(3).tolist()[::-1]
    return _historical_daily_lines(db_path, symbol, dates, summary=False)


def canonical_previous_sessions_text(db_path, symbol, day):
    df = load_bars(symbol, day, db_path, primary_scope="EQ")
    return _previous_session_context(db_path, symbol, day, df)


def _daily_week_context(db_path, symbol, day, df):
    dates = df.loc[(df["date"].map(_week_start) == _week_start(day)) &
                   (df["session_type"] == "normal"), "date"].tolist()
    return _historical_daily_lines(db_path, symbol, dates, summary=True)


def canonical_daily_summary_text(db_path, symbol, day):
    df = load_bars(symbol, day, db_path, primary_scope="EQ")
    return _daily_week_context(db_path, symbol, day, df)


def _previous_week_context(db_path, symbol, day, df, wt):
    if wt.empty:
        return "Unavailable"
    prior = wt[(wt["week"] < _week_start(day)) & wt["eligible"] & (wt["n"] >= MIN_WEEK_SESSIONS)].tail(3)
    lines = []
    for week in reversed(prior["week"].tolist()):
        # Include a recognized later special session as cutoff, if present;
        # the normal candle still excludes it.
        cutoff = df.loc[df["date"].map(_week_start) == week, "date"].max()
        w = _publication_at(db_path, symbol, cutoff)["weekly"]
        lines.append(f"week of {week}: result {_report_number(w['result_pct'], '%', signed=True)}, "
                     f"close within range {_report_number(w['close_location_pct'], '%')}, "
                     f"high {_report_number(w['high'])}, low {_report_number(w['low'])}, "
                     f"close {_report_number(w['close'])}, delivery {_report_number(w['dly_pct'], '%')}")
    return " | ".join(lines) if lines else "Unavailable"


def _weekly_report_context(db_path, symbol, day, df, wt, w):
    first, last = w["first_session"], w["last_session"]
    title, asof = None, None
    if first and last:
        title = ("Weekly conclusion" if w["week_status"] == "complete" else "Week to date")
        title += f" — {_report_date_range(first, last)} ({w['sessions']} sessions)"
        asof = pd.Timestamp(last).strftime("%d %b").lstrip("0")
    return {"title": title, "asof": asof,
            "previous_weeks": _previous_week_context(db_path, symbol, day, df, wt),
            "daily_summary": _daily_week_context(db_path, symbol, day, df)}


def canonical_weekly_facts(db_path, symbol, day):
    """Weekly application facts and historical context; no duplicate aggregation."""
    w = _publication_at(db_path, symbol, day)["weekly"]
    df, wt = _report_rows(db_path, symbol, day)
    return {**w, **_weekly_report_context(db_path, symbol, day, df, wt, w)}


def application_publication_facts(db_path, symbol, trade_date):
    """Canonical gated current and historical evidence for the app adapter."""
    facts = _publication_at(db_path, symbol, trade_date)
    df, wt = _report_rows(db_path, symbol, trade_date)
    facts["daily"]["previous_sessions"] = _previous_session_context(db_path, symbol, trade_date, df)
    facts["weekly"].update(_weekly_report_context(db_path, symbol, trade_date, df, wt, facts["weekly"]))
    return facts


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("usage: python metrics_v2.py SYMBOL YYYY-MM-DD")
        sys.exit(1)
    print(json.dumps(compute_equity(sys.argv[1], sys.argv[2]), indent=2))
