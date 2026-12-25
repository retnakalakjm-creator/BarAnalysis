"""Layer 2: candidate state, derived by replay from Layer 1 metrics (rules version 3g).

Principles
  * Status is set by code from Layer 1 numbers. No model sets status or figures.
  * The event log is append-only and records the rules version. The state is rebuilt
    by replaying the sessions, so it is reproducible from the data.
  * Nothing is erased. A confirmed level stays in confirmed_levels. Its breaks and
    reclaims are recorded as dates, and each cycle is kept.
  * Evidence text is a fixed template. Missing values print as "n/a".
  * Grounding: each candidate's level must be the low of the session that opened it,
    dated on or before the as-of date.

Rules (RULES below; change them there, bump "version", and rerun the replay)
  open       : MATERIAL sessions only. Median volume ratio > 2.5, result < 0, close location
               < 50%, and structure (broke the prior 20-session low, or >= 2 tests of it in
               10 sessions). Candidate level = that session's low.
  support    : EVERY usable session. Close above the level with close location >= 50%.
               The hypothesis is CONFIRMED and the level goes to confirmed_levels.
  break      : a deep close is one below the level by at least 0.25 ATR. A shallow close
               below the level, or an exact close at it, is a RETEST: recorded, no status
               change. If ATR is unavailable, no transition is made and the event is UNVERIFIED.
  challenge  : deep break with close location >= 15%, from CANDIDATE.
  fail       : deep break with close location < 15%, from CANDIDATE; or a deep break from
               CHALLENGED.
  expire     : CANDIDATE or CHALLENGED only: 10 material sessions with no change, or 20
               usable sessions of age. A challenged level that expires is ambiguous.
  break (confirmed level): a deep close below a CONFIRMED or RECLAIMED level sets BROKEN.
  reclaim    : a BROKEN level is reclaimed by a close at least 0.25 ATR above the level with
               close location >= 85%. The 85% is stricter than the 50% needed to confirm a
               candidate, because a reclaim reverses a recorded break and must not rest on a
               marginal close. The 0.25 ATR distance is the same gate used for breaks, so a
               reclaim by a hair does not count.

Tests (a level being tested)
  A session is a test when the level is CANDIDATE, CHALLENGED, CONFIRMED or RECLAIMED, the
  session's low is within 0.5 ATR of the level on either side (|low - level| <= 0.5 ATR), and
  the session is not a deep break. A low far below the level is not a test, even when the
  session closes back above it: that is a dip, and a dip is not a test.
  The reclaim session is not counted: the level was BROKEN going into it.
  tests_by_cycle holds the tests in each cycle. Entry i counts the tests before break i+1, and
  the last entry counts the tests since the last break. test_count is the sum.
  held_sessions counts usable sessions since confirmation on which the level was intact.

Counters
  age_sessions            : every usable session since opening.
  quiet_material_sessions : material sessions with no status change (expiry clock).
  test_count              : tests as defined above.

Event statuses
  CANDIDATE, CHALLENGED, CONFIRMED, FAILED, EXPIRED, RETEST, UNVERIFIED,
  BROKEN (a confirmed level broken), RECLAIMED (a broken level reclaimed).

Buckets in the state
  confirmed_levels : confirmed levels, kept permanently. Each has its status (CONFIRMED,
                     BROKEN, RECLAIMED), its verification (held, broken, unverified), and every
                     break and reclaim date. Broken levels stay here.
  failed_levels    : FAILED levels.
  ambiguous_levels : challenged levels that expired.

Outcome ledger (outcome_ledger_v2 table, append-only)
  After each state event (CANDIDATE, CONFIRMED, CHALLENGED, FAILED, BROKEN, RECLAIMED,
  EXPIRED) the ledger records, at horizons 1, 3, 5 and 10 usable sessions: the close relative to
  the level, the largest adverse excursion (lowest low), the largest favourable excursion (highest
  high), and the bar on which each extreme first occurred (bars_to_max_adverse,
  bars_to_max_favourable). The two bar numbers keep the path order that longer horizons lose.
  Only sessions stored by the as-of date are used. A horizon is written only when all its sessions
  exist. Rows are keyed by a hash of their values: corrected values are appended as new rows and
  the earlier rows are kept, so the history of every correction can be audited.

SAMPLE SIZE (read this before reading the ledger)
  One candidate is one hypothesis, and one hypothesis is one trial. The ledger holds rows, not
  trials. The four horizon rows of one event are nested windows, so they are not independent.
  Events on one candidate share a level and overlapping windows. Statistics computed over ledger
  rows therefore overstate the evidence, by roughly the number of horizons times the number of
  events per candidate. The SBIN run has 40 rows but only about three candidates, one of which
  failed. Calibrate on candidates across many stocks and periods, counting each candidate once.

Usage:
    python state_engine.py SBIN 2026-11-09 --db vsa.db
"""
from db_connections import managed_connection
import hashlib
import re
import json
import sqlite3
import sys

import os
import metrics_v2 as M

RULES = {
    "version": "3g",
    "return_reference_policy": M.RETURN_REFERENCE_POLICY,
    "open_median_volume_ratio_above": 2.5,
    "open_close_location_below": 50.0,
    "open_tests_of_low_at_least": 2,
    "support_close_location_at_least": 50.0,
    "fail_close_location_below": 15.0,
    "break_depth_atr": 0.25,
    "test_proximity_atr": 0.5,
    "expire_after_material_sessions": 10,
    "max_age_sessions": 20,
    "reclaim_close_location_at_least": 85.0,
    "reclaim_depth_atr": 0.25,
}

CANDIDATE, CHALLENGED, CONFIRMED = "CANDIDATE", "CHALLENGED", "CONFIRMED"
FAILED, EXPIRED, RETEST, UNVERIFIED = "FAILED", "EXPIRED", "RETEST", "UNVERIFIED"
BROKEN, RECLAIMED = "BROKEN", "RECLAIMED"
SERIES_TRANSITION = "SERIES_TRANSITION"   # terminal: candidate interrupted by a series boundary; no outcome
INTERRUPTED = "INTERRUPTED"               # terminal: candidate spans an observed non-EQ interruption; no outcome
OPEN_STATES = {CANDIDATE, CHALLENGED}
MONITOR_STATES = {CONFIRMED, BROKEN, RECLAIMED}



def _db_conn(db):
    """Borrow a caller-owned connection without committing or closing it."""
    return managed_connection(db)

def _usable(d):
    return (not d["special_session"]) and d["ohlc_valid"] and not d["quarantined"]


def _opens(d):
    med = d.get("volume_ratio_median_20")
    r, cl = d.get("close_to_close_pct"), d.get("close_location_pct")
    if med is None or r is None or cl is None:
        return False
    if not (med > RULES["open_median_volume_ratio_above"] and r < 0
            and cl < RULES["open_close_location_below"]):
        return False
    tests = d.get("tests_of_20bar_low_10") or 0
    return bool(d.get("broke_20_low")) or tests >= RULES["open_tests_of_low_at_least"]


def _is_deep_break(d, level):
    """True / False, or None when ATR is unavailable (depth cannot be measured)."""
    atr = d.get("atr_14")
    if not atr or atr <= 0:
        return None
    return d["close"] < level - RULES["break_depth_atr"] * atr


def _fmt(x, spec):
    return "n/a" if x is None else format(x, spec)


def _evidence(d, level, label):
    return (f"{d['date']}: {label}; close {_fmt(d.get('close'), '.2f')} vs level {_fmt(level, '.2f')}; "
            f"close location {_fmt(d.get('close_location_pct'), '.1f')}%; "
            f"median volume {_fmt(d.get('volume_ratio_median_20'), '.2f')}x; "
            f"result {_fmt(d.get('close_to_close_pct'), '+.2f')}%")


def _event(symbol, cand, day, status, d, label):
    return {"symbol": symbol, "candidate_id": cand["id"], "event_date": day, "status": status,
            "level": cand["level"], "evidence": _evidence(d, cand["level"], label),
            "payload": {k: d.get(k) for k in ("close", "low", "high", "close_location_pct",
                                              "volume_ratio_median_20", "close_to_close_pct",
                                              "atr_14")},
            "rules_version": RULES["version"]}


def _transition(cand, d):
    """Return (new_status or None, is_retest, depth_unavailable).

    Confirmation needs only the close and its location, so it never waits for ATR. Breaks,
    challenges and failures need ATR to measure depth; without it they make no transition."""
    level, close, cl = cand["level"], d["close"], d["close_location_pct"]
    if cl is None:
        return None, False, False
    above_hold = close > level and cl >= RULES["support_close_location_at_least"]
    if cand["status"] in (CANDIDATE, CHALLENGED) and above_hold:
        return CONFIRMED, False, False
    deep = _is_deep_break(d, level)
    if deep is None:
        return None, False, True
    weak_close = cl < RULES["fail_close_location_below"]
    if cand["status"] == CANDIDATE and deep:
        return (FAILED if weak_close else CHALLENGED), False, False
    if cand["status"] == CHALLENGED and deep:
        return FAILED, False, False
    if close <= level:
        return None, True, False
    return None, False, False


def _count_test(cand, d):
    """A test of the level: the session's low is within test_proximity_atr ATR of the level
    on either side, the level is not BROKEN, and the session is not a deep break. A low far
    below the level (a dip that recovers) is not a test; neither is a low far above it."""
    if cand["status"] == BROKEN:
        return
    atr = d.get("atr_14")
    if not atr or d.get("low") is None:
        return
    if _is_deep_break(d, cand["level"]):
        return
    if abs(d["low"] - cand["level"]) <= RULES["test_proximity_atr"] * atr:
        cand["tests_by_cycle"][-1] += 1


def _monitor(cand, d, symbol, day, events):
    """Confirmed levels: watch for a deep break, a reclaim, or a session where depth cannot be measured."""
    level = cand["level"]
    _count_test(cand, d)
    atr = d.get("atr_14")
    deep = _is_deep_break(d, level)
    if deep is None:
        cand["verification"] = "unverified"
        events.append(_event(symbol, cand, day, UNVERIFIED, d,
                             "depth unavailable: level not verified this session"))
        return
    if deep and cand["status"] in (CONFIRMED, RECLAIMED):
        cand["status"], cand["since"], cand["verification"] = BROKEN, day, "broken"
        cand["broken_dates"].append(day)
        cand["tests_by_cycle"].append(0)      # a new cycle begins after each break
        events.append(_event(symbol, cand, day, BROKEN, d, "confirmed level broken by a deep close"))
        return
    if deep:
        cand["verification"] = "broken"
        return
    if cand["status"] == BROKEN:
        cand["verification"] = "broken"       # still below the level; a reclaim may follow below
        if d["close"] <= level:
            # a shallow close back at a broken level is a resistance test from below
            events.append(_event(symbol, cand, day, RETEST, d,
                                 "shallow close back at or below broken level: resistance retest"))
    else:
        cand["verification"] = "held"
        cand["held_sessions"] += 1            # usable sessions since confirmation with the level intact
        if d["close"] <= level:
            # a shallow close at or below a held level is recorded, not silently absorbed
            events.append(_event(symbol, cand, day, RETEST, d,
                                 "shallow close at or below confirmed level: retest, level still held"))
    cl = d["close_location_pct"]
    clears_depth = atr and d["close"] > level + RULES["reclaim_depth_atr"] * atr
    if (cand["status"] == BROKEN and clears_depth and cl is not None
            and cl >= RULES["reclaim_close_location_at_least"]):
        cand["status"], cand["since"], cand["verification"] = RECLAIMED, day, "held"
        cand["reclaimed_dates"].append(day)
        events.append(_event(symbol, cand, day, RECLAIMED, d,
                             "broken level reclaimed: close at least 0.25 ATR above, upper range"))


def _expire_if_due(cand, d, day, symbol, events, material):
    """Quiet expiry counts material sessions with no change; age expiry counts every usable session."""
    if cand["status"] not in OPEN_STATES:
        return
    if material:
        cand["quiet_material_sessions"] += 1
    if cand["quiet_material_sessions"] >= RULES["expire_after_material_sessions"]:
        cand["status"], cand["since"] = EXPIRED, day
        events.append(_event(symbol, cand, day, EXPIRED, d, "no change in 10 material sessions"))
    elif cand["age_sessions"] >= RULES["max_age_sessions"]:
        cand["status"], cand["since"] = EXPIRED, day
        events.append(_event(symbol, cand, day, EXPIRED, d, "age limit reached"))


def _series_boundaries(db, symbol, as_of):
    """Series boundaries known as of `as_of`. A boundary is revealed by its first new-series observation, so it is
    used only when that observation is on or before as_of. Later boundaries must not affect an earlier replay.
    Absent table or no rows: no boundaries, so databases without the table replay exactly as before."""
    with _db_conn(db) as c:
        try:
            rows = c.execute("SELECT last_old_session, first_new_session, status FROM series_transitions "
                             "WHERE symbol=? AND first_new_session<=?", (symbol, as_of)).fetchall()
        except sqlite3.OperationalError:
            return []
    return [{"lo": r[0], "hi": r[1], "status": r[2]} for r in rows]


DEFAULT_PRIMARY_SCOPE = "EQ"   # the primary replay path analyses EQ bars only; "ALL" is an explicit override


def _interruptions(db, symbol, as_of):
    """Interruptions AS KNOWN AT as_of.
    start: the first observed non-EQ session, if it is on or before as_of.
    hi: the first EQ session after the interruption, but ONLY if that session is on or before as_of. A resumption
    that is recorded in the complete database but dated after as_of is not yet known, so the interruption is open
    as of as_of (hi None). Absent table or no rows: none."""
    with _db_conn(db) as c:
        try:
            rows = c.execute("SELECT first_non_eq_session, first_eq_after FROM series_interruptions "
                             "WHERE symbol=? AND first_non_eq_session<=? AND status IN ('open','closed')",
                             (symbol, as_of)).fetchall()
        except sqlite3.OperationalError:
            return []
    out = []
    for start, hi in rows:
        known_hi = hi if (hi is not None and hi <= as_of) else None
        out.append({"start": start, "hi": known_hi, "hi_recorded": hi})
    return out


def _replay_days(db, symbol, as_of, scope):
    """Sessions the replay walks. EQ scope: stored EQ bars only (non-EQ and unknown-series bars are not primary)."""
    if scope not in ("EQ", "ALL"):
        raise ValueError(scope)
    with _db_conn(db) as c:
        if scope == "EQ":
            try:
                return [r[0] for r in c.execute(
                    "SELECT date FROM bars WHERE symbol=? AND date<=? AND series='EQ' ORDER BY date", (symbol, as_of))]
            except sqlite3.OperationalError as e:
                raise RuntimeError(f"EQ-only replay needs the series column (run migrate_schema): {e}")
        return [r[0] for r in c.execute("SELECT date FROM bars WHERE symbol=? AND date<=? ORDER BY date",
                                        (symbol, as_of))]


def replay(db, symbol, as_of, primary_scope=None):
    """Replay every session up to as_of. Returns (state, events).
    Series boundaries are processed before the usability test. A candidate open across a boundary is closed as
    SERIES_TRANSITION (no outcome), and no candidate opens while a boundary interval is in progress."""
    with _db_conn(db) as c:
        pass
    scope = primary_scope or DEFAULT_PRIMARY_SCOPE
    days = _replay_days(db, symbol, as_of, scope)
    boundaries = _series_boundaries(db, symbol, as_of)
    interruptions = _interruptions(db, symbol, as_of)
    last_d = None
    candidates, events = [], []
    for day in days:
        d = M.compute_layer1(symbol, day, db=db, primary_scope=scope)["daily"]
        if "identity_withheld" in (d.get("notes") or []):
            raise ValueError(f"instrument identity under review on {day}; lifecycle replay withheld")
        last_d = d
        # observed non-EQ interruption: a candidate opened before it is INTERRUPTED (no outcome) at the first stored
        # session on or after its start; no candidate opens while an interruption is open
        for it in interruptions:
            if day >= it["start"]:
                for cand in candidates:
                    if cand["status"] in OPEN_STATES and cand["opened"] < it["start"]:
                        cand["status"] = INTERRUPTED
                        events.append(_event(symbol, cand, day, INTERRUPTED, d,
                                             f"observed non-EQ interruption from {it['start']}: candidate "
                                             f"interrupted, no outcome"))
        for b in boundaries:
            if b["lo"] < day <= b["hi"]:
                for cand in candidates:
                    if cand["status"] in OPEN_STATES and cand["opened"] <= b["lo"]:
                        cand["status"] = SERIES_TRANSITION
                        events.append(_event(symbol, cand, day, SERIES_TRANSITION, d,
                                             f"series boundary ({b['status']}) between {b['lo']} and {b['hi']}: "
                                             f"candidate closed, no outcome"))
        if not _usable(d):
            continue
        material = bool(d.get("materiality_pass"))   # gates opening only, not transitions
        for cand in candidates:
            if cand["opened"] == day:
                continue
            if cand["status"] in MONITOR_STATES:
                _monitor(cand, d, symbol, day, events)
                continue
            if cand["status"] not in OPEN_STATES:
                continue
            cand["age_sessions"] += 1
            _count_test(cand, d)

            new, retest, depth_missing = _transition(cand, d)
            if depth_missing:
                # no status change, but the age clock still runs: expiry is not skipped
                events.append(_event(symbol, cand, day, RETEST, d, "depth unavailable: no transition"))
                _expire_if_due(cand, d, day, symbol, events, material=material)
                continue
            if new == CONFIRMED:
                cand["status"], cand["confirmed_on"], cand["since"] = CONFIRMED, day, day
                cand["verification"] = "held"
                cand["quiet_material_sessions"] = 0
                events.append(_event(symbol, cand, day, CONFIRMED, d, "support: close above level, upper half"))
                continue
            if new:
                if new == CHALLENGED:
                    cand["was_challenged"] = True
                cand["status"], cand["since"], cand["quiet_material_sessions"] = new, day, 0
                events.append(_event(symbol, cand, day, new, d, f"status {new.lower()}"))
                continue
            if retest:
                events.append(_event(symbol, cand, day, RETEST, d,
                                     "retest: close at or below level without a deep break"))
            _expire_if_due(cand, d, day, symbol, events, material=material)

        in_boundary = any(b["lo"] < day <= b["hi"] for b in boundaries) or any(
            it["start"] <= day and (it["hi"] is None or day <= it["hi"]) for it in interruptions)
        if material and _opens(d) and not in_boundary:
            cand = {"id": f"{day}-heavy-down-weak-close", "opened": day, "level": d["low"],
                    "type": "heavy_down_weak_close", "status": CANDIDATE, "since": day,
                    "age_sessions": 0, "quiet_material_sessions": 0,
                    "tests_by_cycle": [0], "held_sessions": 0,
                    "was_challenged": False, "confirmed_on": None,
                    "broken_dates": [], "reclaimed_dates": [], "verification": None}
            candidates.append(cand)
            events.append(_event(symbol, cand, day, CANDIDATE, d, "opened"))
    # an interruption still open at as_of interrupts candidates opened before it, even with no stored session after it
    if last_d is not None:
        for it in interruptions:
            if it["hi"] is None:
                for cand in candidates:
                    if cand["status"] in OPEN_STATES and cand["opened"] < it["start"]:
                        cand["status"] = INTERRUPTED
                        events.append(_event(symbol, cand, as_of, INTERRUPTED, last_d,
                                             f"observed non-EQ interruption from {it['start']} still open at "
                                             f"{as_of}: candidate interrupted, no outcome"))
    return _state(symbol, as_of, candidates, db, ref_day=days[-1] if days else None, scope=scope), events


def _weekly_bias(w):
    partial = bool(w.get("week_partial"))
    direction = w.get("wtd_direction") if partial else w.get("week_direction")
    cl = w.get("wtd_close_location_pct") if partial else w.get("week_close_location_pct")
    basis = "week to date" if partial else "complete week"
    if direction is None or cl is None:
        return f"unavailable ({basis})"
    if direction == "declined" and cl < 50:
        return f"weekly decline, close in lower half ({basis})"
    if direction == "advanced" and cl >= 50:
        return f"weekly advance, close in upper half ({basis})"
    return f"mixed ({basis})"


def _state(symbol, as_of, candidates, db, ref_day=None, scope=None):
    """ref_day: the last primary session on or before as_of. An as-of date with no primary bar (for example inside an
    interruption) uses that session for the weekly summary; the as-of date is still reported."""
    weekly = M.compute_layer1(symbol, ref_day or as_of, db=db, primary_scope=scope or DEFAULT_PRIMARY_SCOPE)["weekly"]
    confirmed, failed, ambiguous = [], [], []
    for c in candidates:
        if c["status"] in MONITOR_STATES:
            confirmed.append({
                "level": c["level"], "opened": c["opened"], "status": c["status"],
                "verification": c["verification"], "confirmed_on": c["confirmed_on"],
                "test_count": sum(c["tests_by_cycle"]),
                "tests_by_cycle": list(c["tests_by_cycle"]),
                "held_sessions": c["held_sessions"],
                "broken_dates": list(c["broken_dates"]),
                "reclaimed_dates": list(c["reclaimed_dates"]),
                "break_count": len(c["broken_dates"]),
                "reclaim_count": len(c["reclaimed_dates"]),
                "last_broken_on": c["broken_dates"][-1] if c["broken_dates"] else None,
                "last_reclaimed_on": c["reclaimed_dates"][-1] if c["reclaimed_dates"] else None})
        elif c["status"] == FAILED:
            failed.append(c["level"])
        elif c["status"] == EXPIRED and c["was_challenged"]:
            ambiguous.append({"id": c["id"], "level": c["level"], "status": EXPIRED})
    return {
        "symbol": symbol,
        "as_of": as_of,
        "rules": RULES,
        "weekly_bias": _weekly_bias(weekly),
        "candidates": [dict(c) for c in candidates],
        "confirmed_levels": confirmed,
        "failed_levels": failed,
        "ambiguous_levels": ambiguous,
    }


def _create_current_views(c, table, view):
    """A view that exposes only the current rules version. Recreated on every write so that a
    version bump takes effect at once. Calibration reads the view, not the table."""
    c.execute(f"DROP VIEW IF EXISTS {view}")
    c.execute(f"CREATE VIEW {view} AS SELECT * FROM {table} WHERE rules_version = '{RULES['version']}'")


def _event_hash(e):
    basis = json.dumps([e["candidate_id"], e["event_date"], e["status"], e["level"], e["evidence"],
                        e["payload"], e["rules_version"]], sort_keys=True, default=str)
    return hashlib.sha256(basis.encode()).hexdigest()


def _migrate_runs_schema(c):
    """Bring state_event_runs up to date. A table created before the 'role' column existed gets
    the column, and its existing runs are classified by the rule the code applies from now on:
    for each stock, the run with the latest as_of (ties: latest run_seq) is the active snapshot;
    every other existing run is historical. Idempotent: a second call changes nothing.
    No run row is deleted or altered in any other way."""
    cols = {r[1] for r in c.execute("PRAGMA table_info(state_event_runs)")}
    if "role" not in cols:
        c.execute("ALTER TABLE state_event_runs ADD COLUMN role TEXT")
    if c.execute("SELECT 1 FROM state_event_runs WHERE role IS NULL LIMIT 1").fetchone() is None:
        return
    c.execute("UPDATE state_event_runs SET role = 'historical' WHERE role IS NULL")
    for (symbol,) in c.execute("SELECT DISTINCT symbol FROM state_event_runs").fetchall():
        active = c.execute("SELECT run_seq FROM state_event_runs WHERE symbol=? "
                           "ORDER BY as_of DESC, run_seq DESC LIMIT 1", (symbol,)).fetchone()
        c.execute("UPDATE state_event_runs SET role = 'active' WHERE run_seq = ?", (active[0],))


def _table_exists(c, name):
    return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def event_run_policy(c, run_seq):
    """Missing policy metadata does not establish the provenance of an older run."""
    if _table_exists(c, "state_event_run_policies"):
        row=c.execute("SELECT policy FROM state_event_run_policies WHERE run_seq=?",(run_seq,)).fetchone()
        if row:
            return row[0]
    if _table_exists(c, "state_event_reconciliations") and c.execute(
            "SELECT 1 FROM state_event_reconciliations WHERE run_seq=?",(run_seq,)).fetchone():
        return "RECONCILED_V1"
    return "POLICY_UNKNOWN"


def _uses_run_snapshot(c, run_seq):
    if _table_exists(c,"state_event_run_evidence") and c.execute(
            "SELECT 1 FROM state_event_run_evidence WHERE run_seq=?",(run_seq,)).fetchone():
        return True
    return _table_exists(c,"state_event_reconciliations") and c.execute(
        "SELECT 1 FROM state_event_reconciliations WHERE run_seq=?",(run_seq,)).fetchone() is not None


def _ensure_run_evidence_tables(c):
    c.execute("CREATE TABLE IF NOT EXISTS state_event_run_policies (run_seq INTEGER PRIMARY KEY, policy TEXT NOT NULL)")
    c.execute("CREATE TABLE IF NOT EXISTS state_event_run_evidence (run_seq INTEGER PRIMARY KEY)")
    c.execute("""CREATE TABLE IF NOT EXISTS state_reconcile_events (
        run_seq INTEGER NOT NULL, symbol TEXT, candidate_id TEXT, event_date TEXT, status TEXT,
        rules_version TEXT, values_hash TEXT, level REAL, evidence TEXT, payload TEXT,
        PRIMARY KEY(run_seq,symbol,candidate_id,event_date,status,rules_version,values_hash))""")


def _create_event_views(c):
    """state_events_current and state_events_valid. Recreated on every run, so a database with
    stale or missing views is repaired by the next replay, changed or not."""
    _create_current_views(c, "state_event_log", "state_events_current")
    c.execute("DROP VIEW IF EXISTS state_events_valid")
    c.execute("""CREATE VIEW state_events_valid AS
                 SELECT l.* FROM state_event_log l
                 JOIN state_event_membership m
                   ON m.symbol = l.symbol AND m.candidate_id = l.candidate_id
                  AND m.event_date = l.event_date AND m.status = l.status
                  AND m.rules_version = l.rules_version AND m.values_hash = l.values_hash
                 WHERE m.run_seq = (SELECT r.run_seq FROM state_event_runs r
                                    WHERE r.symbol = l.symbol AND r.role = 'active'
                                    ORDER BY r.as_of DESC, r.run_seq DESC LIMIT 1)""")

    names = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    selectors=[]
    if "state_event_run_evidence" in names:
        selectors.append("EXISTS (SELECT 1 FROM state_event_run_evidence a WHERE a.run_seq=m.run_seq)")
    if "state_event_reconciliations" in names:
        selectors.append("EXISTS (SELECT 1 FROM state_event_reconciliations a WHERE a.run_seq=m.run_seq)")
    if selectors and "state_reconcile_events" in names:
        selected=" OR ".join(selectors)
        c.execute("DROP VIEW IF EXISTS state_events_valid")
        c.execute(f"""CREATE VIEW state_events_valid AS
            SELECT l.* FROM state_event_log l JOIN state_event_membership m
              ON m.symbol=l.symbol AND m.candidate_id=l.candidate_id AND m.event_date=l.event_date
             AND m.status=l.status AND m.rules_version=l.rules_version AND m.values_hash=l.values_hash
            WHERE m.run_seq=(SELECT r.run_seq FROM state_event_runs r WHERE r.symbol=l.symbol
                             AND r.role='active' ORDER BY r.as_of DESC,r.run_seq DESC LIMIT 1)
              AND NOT ({selected})
            UNION ALL
            SELECT l.symbol,l.candidate_id,l.event_date,l.status,l.rules_version,l.values_hash,
                   l.level,l.evidence,l.payload FROM state_reconcile_events l
            JOIN state_event_membership m ON m.run_seq=l.run_seq AND m.symbol=l.symbol
             AND m.candidate_id=l.candidate_id AND m.event_date=l.event_date AND m.status=l.status
             AND m.rules_version=l.rules_version AND m.values_hash=l.values_hash
            WHERE m.run_seq=(SELECT r.run_seq FROM state_event_runs r WHERE r.symbol=l.symbol
                             AND r.role='active' ORDER BY r.as_of DESC,r.run_seq DESC LIMIT 1)
              AND ({selected})""")


def _event_versions(symbol, events):
    """Comparable replay identities; reject malformed or duplicate membership."""
    versions = []
    for event in events:
        if event.get("symbol") != symbol or event.get("rules_version") != RULES["version"]:
            raise RuntimeError("event does not match authoritative replay symbol or rules")
        try:
            versions.append((event["candidate_id"], event["event_date"], event["status"],
                             event["rules_version"], _event_hash(event)))
        except (KeyError, TypeError, ValueError) as exc:
            raise RuntimeError("invalid event supplied for replay") from exc
    if len(set(versions)) != len(versions):
        raise RuntimeError("duplicate events disagree with authoritative replay")
    return set(versions)


class ReplayAuditConflict(RuntimeError):
    """A selected audit run cannot be reconciled with the current replay."""


def verify_active_replay(db, symbol, as_of, events):
    """Fail closed on a contradictory comparable active audit run; replay stays authoritative.

    A missing run, another cutoff, or another rules version is not a comparable snapshot.
    No audit rows are changed by this check.
    """
    with _db_conn(db) as c:
        names = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        required = {"state_event_runs", "state_event_membership", "state_event_log"}
        if not (names & required):
            return
        if not required <= names:
            raise ReplayAuditConflict("persisted event audit tables are incomplete; replay cannot be verified")
        try:
            active = c.execute("SELECT run_seq, as_of, rules_version, n_events, snapshot_hash FROM state_event_runs "
                               "WHERE symbol=? AND role='active' ORDER BY as_of DESC, run_seq DESC LIMIT 1",
                               (symbol,)).fetchone()
            if not active or active[1] != as_of or active[2] != RULES["version"]:
                return
            reconciled = _uses_run_snapshot(c,active[0])
            source = "state_reconcile_events" if reconciled else "state_event_log"
            run_join = " AND l.run_seq=m.run_seq" if reconciled else ""
            members = c.execute("SELECT m.candidate_id,m.event_date,m.status,m.rules_version,m.values_hash, "
                                "l.level,l.evidence,l.payload,l.values_hash "
                                "FROM state_event_membership m LEFT JOIN " + source + " l "
                                "ON l.symbol=m.symbol AND l.candidate_id=m.candidate_id "
                                "AND l.event_date=m.event_date AND l.status=m.status "
                                "AND l.rules_version=m.rules_version AND l.values_hash=m.values_hash " + run_join +
                                " WHERE m.run_seq=? AND m.symbol=?", (active[0], symbol)).fetchall()
            stored = set()
            for row in members:
                if row[8] is None:
                    raise ValueError("missing event log record")
                event = {"candidate_id": row[0], "event_date": row[1], "status": row[2],
                         "rules_version": row[3], "level": row[5], "evidence": row[6],
                         "payload": json.loads(row[7])}
                if _event_hash(event) != row[4]:
                    raise ValueError("event content mismatch")
                stored.add(tuple(row[:5]))
            total = c.execute("SELECT count(*) FROM state_event_membership WHERE run_seq=?", (active[0],)).fetchone()[0]
            snapshot = hashlib.sha256((symbol + as_of + "|" + "|".join(sorted(row[4] for row in members))).encode()).hexdigest()
            if (total != len(members) or len(members) != active[3] or len(stored) != len(members)
                    or snapshot != active[4] or stored != _event_versions(symbol, events)):
                raise ValueError("membership differs from replay")
        except (sqlite3.Error, ValueError, TypeError, KeyError, RuntimeError) as exc:
            raise ReplayAuditConflict("persisted active event run disagrees with authoritative replay; review or reconcile it") from exc


def persist_event_run(db, symbol, as_of, events):
    """Record one replay as a run. Append-only.

    * Every distinct event version is stored once in state_event_log, keyed by its content hash.
      A corrected event is a new version; the earlier version is kept.
    * The run records its membership: the event versions it asserts are valid.
    * A version present in the previous run but not in this one is recorded as 'retracted'.
      A version replaced by a different version of the same event is 'superseded'.
    * An unchanged replay (same snapshot) creates no run and no revisions.
    Views state_events_valid and outcome_ledger_valid expose only the latest run's membership.
    """
    rows = []
    for e in events:
        rows.append((symbol, e["candidate_id"], e["event_date"], e["status"], e["rules_version"],
                     _event_hash(e), e["level"], e["evidence"], json.dumps(e["payload"], sort_keys=True, default=str)))
    keys4 = {(r[1], r[2], r[3], r[4]) for r in rows}            # an event, whatever its content
    versions = {(r[1], r[2], r[3], r[4], r[5]) for r in rows}   # an event version
    snapshot = hashlib.sha256((symbol + as_of + "|" + "|".join(sorted(r[5] for r in rows))).encode()).hexdigest()
    owned = not isinstance(db, sqlite3.Connection)
    if not owned and not db.in_transaction:
        raise RuntimeError("a borrowed connection requires an explicit transaction")
    with _db_conn(db) as c:
        if owned:
            c.execute("BEGIN IMMEDIATE")
        _, authoritative = replay(c, symbol, as_of, primary_scope="EQ")
        if _event_versions(symbol, events) != _event_versions(symbol, authoritative):
            raise RuntimeError("supplied events disagree with authoritative replay")
        c.execute("""CREATE TABLE IF NOT EXISTS state_event_log (
                         symbol TEXT, candidate_id TEXT, event_date TEXT, status TEXT, rules_version TEXT,
                         values_hash TEXT, level REAL, evidence TEXT, payload TEXT,
                         PRIMARY KEY (symbol, candidate_id, event_date, status, rules_version, values_hash))""")
        c.execute("""CREATE TABLE IF NOT EXISTS state_event_runs (
                         run_seq INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, as_of TEXT,
                         rules_version TEXT, snapshot_hash TEXT, n_events INTEGER, role TEXT)""")
        _migrate_runs_schema(c)
        _ensure_run_evidence_tables(c)
        _create_event_views(c)
        c.execute("""CREATE TABLE IF NOT EXISTS state_event_membership (
                         run_seq INTEGER, symbol TEXT, candidate_id TEXT, event_date TEXT, status TEXT,
                         rules_version TEXT, values_hash TEXT,
                         PRIMARY KEY (run_seq, symbol, candidate_id, event_date, status, rules_version, values_hash))""")
        c.execute("""CREATE TABLE IF NOT EXISTS state_event_revisions (
                         run_seq INTEGER, symbol TEXT, candidate_id TEXT, event_date TEXT, status TEXT,
                         rules_version TEXT, values_hash TEXT, action TEXT,
                         PRIMARY KEY (run_seq, symbol, candidate_id, event_date, status, rules_version, values_hash, action))""")
        same = c.execute("SELECT run_seq, role FROM state_event_runs WHERE symbol=? AND snapshot_hash=? "
                         "ORDER BY run_seq DESC LIMIT 1", (symbol, snapshot)).fetchone()
        latest = c.execute("SELECT run_seq, as_of FROM state_event_runs WHERE symbol=? AND role='active' "
                           "ORDER BY as_of DESC, run_seq DESC LIMIT 1", (symbol,)).fetchone()
        # A -> B -> A must publish a new active membership, not reuse the old A run.
        if same and (not latest or as_of < latest[1] or same[0] == latest[0]):
            if same[1] == "active" and latest and same[0] == latest[0]:
                verify_active_replay(c, symbol, as_of, authoritative)
            return {"event_run": "unchanged", "run_seq": same[0], "added": 0, "superseded": 0, "retracted": 0}
        historical = bool(latest and as_of < latest[1])
        before = c.total_changes
        c.executemany("INSERT OR IGNORE INTO state_event_log VALUES (?,?,?,?,?,?,?,?,?)", rows)
        added = c.total_changes - before
        role = "historical" if historical else "active"
        cur = c.execute("INSERT INTO state_event_runs (symbol, as_of, rules_version, snapshot_hash, n_events, role) "
                        "VALUES (?,?,?,?,?,?)", (symbol, as_of, RULES["version"], snapshot, len(rows), role))
        run_seq = cur.lastrowid
        c.executemany("INSERT INTO state_event_membership VALUES (?,?,?,?,?,?,?)",
                      [(run_seq, r[0], r[1], r[2], r[3], r[4], r[5]) for r in rows])
        c.execute("INSERT INTO state_event_run_policies VALUES (?,?)",(run_seq,"REPLAY_VALIDATED_V1"))
        if latest and _uses_run_snapshot(c,latest[0]):
            c.execute("INSERT INTO state_event_run_evidence VALUES (?)",(run_seq,))
            c.executemany("INSERT INTO state_reconcile_events VALUES (?,?,?,?,?,?,?,?,?,?)",[(run_seq,*r) for r in rows])
        superseded = retracted = 0
        if latest and not historical:
            prev = c.execute("SELECT candidate_id, event_date, status, rules_version, values_hash "
                             "FROM state_event_membership WHERE run_seq=? AND symbol=?",
                             (latest[0], symbol)).fetchall()
            for p in prev:
                key = (p[0], p[1], p[2], p[3])
                if key not in keys4:
                    action = "retracted"            # the event is gone from the corrected replay
                    retracted += 1
                elif (p[0], p[1], p[2], p[3], p[4]) not in versions:
                    action = "superseded"           # the event is still there, with different content
                    superseded += 1
                else:
                    continue
                c.execute("INSERT INTO state_event_revisions VALUES (?,?,?,?,?,?,?,?)",
                          (run_seq, symbol, p[0], p[1], p[2], p[3], p[4], action))
        if not historical:
            verify_active_replay(c, symbol, as_of, authoritative)
        if owned:
            c.commit()
    return {"event_run": role, "run_seq": run_seq, "added": added,
            "superseded": superseded, "retracted": retracted}


def reconciliation_review_hash(c, symbol, cutoff, run_seq, events):
    """Bind an interactive review to the exact audit rows and replay it displayed."""
    run=c.execute("SELECT symbol,as_of,rules_version,snapshot_hash,n_events,role FROM state_event_runs WHERE run_seq=?",(run_seq,)).fetchone()
    if not run or run[0] != symbol or run[1] != cutoff:
        raise RuntimeError("reviewed run no longer matches")
    names={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    use_snapshot=_uses_run_snapshot(c,run_seq)
    source="state_reconcile_events" if use_snapshot else "state_event_log"
    extra=" AND l.run_seq=m.run_seq" if use_snapshot else ""
    rows=c.execute("SELECT m.symbol,m.candidate_id,m.event_date,m.status,m.rules_version,m.values_hash,"
                   "l.level,l.evidence,l.payload FROM state_event_membership m LEFT JOIN "+source+" l "
                   "ON l.symbol=m.symbol AND l.candidate_id=m.candidate_id AND l.event_date=m.event_date "
                   "AND l.status=m.status AND l.rules_version=m.rules_version AND l.values_hash=m.values_hash "+extra+
                   " WHERE m.run_seq=? ORDER BY m.symbol,m.candidate_id,m.event_date,m.status,m.rules_version,m.values_hash",(run_seq,)).fetchall()
    basis=[list(run),[list(r) for r in rows],sorted(json.dumps(e,sort_keys=True,default=str) for e in events)]
    return hashlib.sha256(json.dumps(basis,sort_keys=True,default=str).encode()).hexdigest()


def _inspect_previous_run(c, run_seq, symbol):
    """Classify internal consistency only; this does not prove historical provenance."""
    run=c.execute("SELECT as_of,n_events,snapshot_hash FROM state_event_runs WHERE run_seq=? AND symbol=?",(run_seq,symbol)).fetchone()
    if not run:
        raise RuntimeError("previous run is unavailable")
    use_snapshot=_uses_run_snapshot(c,run_seq)
    source="state_reconcile_events" if use_snapshot else "state_event_log"
    extra=" AND l.run_seq=m.run_seq" if use_snapshot else ""
    rows=c.execute("SELECT m.symbol,m.candidate_id,m.event_date,m.status,m.rules_version,m.values_hash,"
                   "l.level,l.evidence,l.payload,l.values_hash FROM state_event_membership m LEFT JOIN "+source+" l "
                   "ON l.symbol=m.symbol AND l.candidate_id=m.candidate_id AND l.event_date=m.event_date "
                   "AND l.status=m.status AND l.rules_version=m.rules_version AND l.values_hash=m.values_hash "+extra+
                   " WHERE m.run_seq=? ORDER BY m.symbol,m.candidate_id,m.event_date,m.status,m.rules_version,m.values_hash",(run_seq,)).fetchall()
    failures=[]
    hashes=[r[5] for r in rows]
    valid_hashes=all(isinstance(h,str) for h in hashes)
    snapshot=(hashlib.sha256((symbol+run[0]+"|"+"|".join(sorted(hashes))).encode()).hexdigest()
              if valid_hashes else None)
    failed = (not valid_hashes or len(rows)!=run[1] or snapshot!=run[2]
              or any(r[0]!=symbol or any(v is None for v in r[1:6]) for r in rows))
    for r in rows:
        issue=None
        if r[9] is None:
            issue="MISSING_EVENT_RECORD"
        else:
            try:
                event={"candidate_id":r[1],"event_date":r[2],"status":r[3],"rules_version":r[4],
                       "level":r[6],"evidence":r[7],"payload":json.loads(r[8])}
                if _event_hash(event)!=r[5]: issue="CONTENT_HASH_MISMATCH"
            except (ValueError,TypeError,KeyError):
                issue="INVALID_EVENT_CONTENT"
        if issue:
            failed=True
            failures.append((r,issue,source))
    return rows,failures,"INTEGRITY_FAILED" if failed else "INTEGRITY_VERIFIED"


def _record_reconciliation_differences(c, previous_seq, run_seq, symbol, old_rows, new_rows,
                                       integrity, reason, created):
    """Describe observed membership changes without asserting ordinary retractions."""
    c.execute("""CREATE TABLE IF NOT EXISTS state_reconciliation_differences (
        run_seq INTEGER NOT NULL, previous_run_seq INTEGER NOT NULL, symbol TEXT,
        candidate_id TEXT, event_date TEXT, status TEXT, rules_version TEXT,
        action TEXT NOT NULL, old_hashes TEXT NOT NULL, new_hashes TEXT NOT NULL,
        previous_integrity TEXT NOT NULL, reason TEXT NOT NULL, acknowledged INTEGER NOT NULL, created_utc TEXT NOT NULL,
        old_stored_hashes TEXT, old_identity TEXT, new_identity TEXT,
        PRIMARY KEY(run_seq,symbol,candidate_id,event_date,status,rules_version,action))""")
    columns={r[1] for r in c.execute("PRAGMA table_info(state_reconciliation_differences)")}
    for col in ("old_stored_hashes","old_identity","new_identity"):
        if col not in columns:
            c.execute(f"ALTER TABLE state_reconciliation_differences ADD COLUMN {col} TEXT")
    old={}; old_stored={}; new={}
    for r in old_rows:
        key=(r[0],r[1],r[2],r[3],r[4])
        old_stored.setdefault(key,set()).add(r[5])
        observed=None
        if r[9] is not None:
            try:
                observed=_event_hash({"candidate_id":r[1],"event_date":r[2],"status":r[3],"rules_version":r[4],
                                      "level":r[6],"evidence":r[7],"payload":json.loads(r[8])})
            except (ValueError,TypeError,KeyError):
                pass
        old.setdefault(key,set()).add(observed)
    for r in new_rows: new.setdefault((r[0],r[1],r[2],r[3],r[4]),set()).add(r[5])
    ordered=lambda values: json.dumps(sorted(values,key=lambda x: "" if x is None else str(x)))
    identity=lambda key: json.dumps(dict(zip(("symbol","candidate_id","event_date","status","rules_version"),key)),sort_keys=True)
    def emit(old_key,new_key,action):
        key=old_key or new_key
        before=old.get(old_key,set()); after=new.get(new_key,set())
        c.execute("INSERT INTO state_reconciliation_differences "
                  "(run_seq,previous_run_seq,symbol,candidate_id,event_date,status,rules_version,action,"
                  "old_hashes,new_hashes,previous_integrity,reason,acknowledged,created_utc,old_stored_hashes,old_identity,new_identity) "
                  "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (run_seq,previous_seq,*key,action,ordered(before),ordered(after),integrity,reason,1,created,
                   ordered(old_stored.get(old_key,set())),identity(old_key) if old_key else None,identity(new_key) if new_key else None))
    # Pair a status-identity change only when the remaining identity is unique on each side.
    old_only=set(old)-set(new); new_only=set(new)-set(old)
    base=lambda k: (k[0],k[1],k[2],k[4])
    sortkey=lambda k: tuple("" if x is None else str(x) for x in k)
    for old_key in sorted(old_only,key=sortkey):
        same_old=[k for k in old_only if base(k)==base(old_key)]
        matches=[k for k in new_only if base(k)==base(old_key)]
        if len(same_old)==1 and len(matches)==1:
            new_key=matches[0]
            emit(old_key,new_key,"RECONCILED_CHANGED")
            old_only.remove(old_key); new_only.remove(new_key)
    for key in sorted(set(old)&set(new),key=sortkey):
        if old[key]!=new[key] or old_stored[key]!=new[key]: emit(key,key,"RECONCILED_CHANGED")
    for key in sorted(old_only,key=sortkey): emit(key,None,"RECONCILED_REMOVED")
    for key in sorted(new_only,key=sortkey): emit(None,key,"RECONCILED_ADDED")


def reconcile(db, symbol, cutoff, rules_version, reason, *, acknowledged=False, expected_run_seq=None, review_hash=None):
    """Explicitly append a fresh EQ replay and preserve the discrepant audit records."""
    if not isinstance(db, (str, os.PathLike)):
        raise ValueError("reconciliation requires a database path and owns its transaction")
    if rules_version != RULES["version"]:
        raise ValueError("unsupported rules version")
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("a non-empty review reason is required")
    if acknowledged is not True:
        raise RuntimeError("review acknowledgement is required")
    if not isinstance(expected_run_seq, int) or isinstance(expected_run_seq, bool):
        raise ValueError("the reviewed previous run is required")
    if not isinstance(review_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", review_hash):
        raise ValueError("a valid review hash is required")
    with managed_connection(db) as c:
        c.execute("BEGIN IMMEDIATE")
        previous = c.execute("SELECT run_seq, as_of FROM state_event_runs WHERE symbol=? AND role='active' "
                             "ORDER BY as_of DESC,run_seq DESC LIMIT 1", (symbol,)).fetchone()
        if not previous or previous[0] != expected_run_seq or previous[1] != cutoff:
            raise RuntimeError("reviewed active run changed or does not match cutoff")
        _, events = replay(c, symbol, cutoff, primary_scope="EQ")
        _event_versions(symbol, events)
        if review_hash != reconciliation_review_hash(c,symbol,cutoff,previous[0],events):
            raise RuntimeError("reviewed evidence changed; review the discrepancy again")
        old_rows, failures, previous_integrity = _inspect_previous_run(c, previous[0], symbol)
        rows = [(symbol,e["candidate_id"],e["event_date"],e["status"],e["rules_version"],
                 _event_hash(e),e["level"],e["evidence"],json.dumps(e["payload"],sort_keys=True,default=str)) for e in events]
        snapshot = hashlib.sha256((symbol + cutoff + "|" + "|".join(sorted(r[5] for r in rows))).encode()).hexdigest()
        c.execute("""CREATE TABLE IF NOT EXISTS state_event_reconciliations (
            run_seq INTEGER PRIMARY KEY, previous_run_seq INTEGER NOT NULL, policy TEXT NOT NULL,
            reason TEXT NOT NULL, acknowledged INTEGER NOT NULL, created_utc TEXT NOT NULL, review_hash TEXT, previous_integrity TEXT)""")
        if "previous_integrity" not in {r[1] for r in c.execute("PRAGMA table_info(state_event_reconciliations)")}:
            c.execute("ALTER TABLE state_event_reconciliations ADD COLUMN previous_integrity TEXT")
        _ensure_run_evidence_tables(c)
        c.execute("""CREATE TABLE IF NOT EXISTS state_event_quarantine (
            previous_run_seq INTEGER NOT NULL, symbol TEXT, candidate_id TEXT,
            event_date TEXT, status TEXT, rules_version TEXT, values_hash TEXT,
            source TEXT NOT NULL, issue TEXT NOT NULL, original_level REAL, original_evidence TEXT,
            original_payload TEXT, created_utc TEXT NOT NULL,
            PRIMARY KEY(previous_run_seq,symbol,candidate_id,event_date,status,rules_version,values_hash,issue))""")
        created=c.execute("SELECT strftime('%Y-%m-%dT%H:%M:%fZ','now')").fetchone()[0]
        for r,issue,source in failures:
            c.execute("INSERT INTO state_event_quarantine VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (previous[0],*r[:6],source,issue,r[6],r[7],r[8],created))
        c.executemany("INSERT OR IGNORE INTO state_event_log VALUES (?,?,?,?,?,?,?,?,?)", rows)
        cur=c.execute("INSERT INTO state_event_runs (symbol,as_of,rules_version,snapshot_hash,n_events,role) "
                      "VALUES (?,?,?,?,?,'active')", (symbol,cutoff,rules_version,snapshot,len(rows)))
        run_seq=cur.lastrowid
        c.executemany("INSERT INTO state_event_membership VALUES (?,?,?,?,?,?,?)",
                      [(run_seq,*r[:6]) for r in rows])
        c.executemany("INSERT INTO state_reconcile_events VALUES (?,?,?,?,?,?,?,?,?,?)",
                      [(run_seq,*r) for r in rows])
        c.execute("INSERT INTO state_event_run_evidence VALUES (?)",(run_seq,))
        c.execute("INSERT INTO state_event_run_policies VALUES (?,?)",(run_seq,"RECONCILED_V1"))
        c.execute("INSERT INTO state_event_reconciliations "
                  "(run_seq,previous_run_seq,policy,reason,acknowledged,created_utc,review_hash,previous_integrity) "
                  "VALUES (?,?,?,?,1,?,?,?)",
                  (run_seq,previous[0],"RECONCILED_V1",reason.strip(),created,review_hash,previous_integrity))
        _record_reconciliation_differences(c,previous[0],run_seq,symbol,old_rows,rows,
                                           previous_integrity,reason.strip(),created)
        _create_event_views(c)
        verify_active_replay(c,symbol,cutoff,events)
    return {"run_seq":run_seq,"previous_run_seq":previous[0],"policy":"RECONCILED_V1",
            "previous_integrity":previous_integrity}


def grounding_problems(db, state, scope=None):
    """Each candidate's level must equal the low of the session that opened it, on the primary scope."""
    problems = []
    series_clause = " AND series='EQ'" if (scope or DEFAULT_PRIMARY_SCOPE) == "EQ" else ""
    with _db_conn(db) as c:
        for cand in state["candidates"]:
            if cand["opened"] > state["as_of"]:
                problems.append(f"{cand['id']}: opened after the as-of date")
                continue
            hit = c.execute(
                "SELECT 1 FROM bars WHERE symbol=? AND date=? AND ABS(low-?) < 1e-6" + series_clause,
                (state["symbol"], cand["opened"], cand["level"])).fetchone()
            if not hit:
                problems.append(f"{cand['id']}: level {cand['level']} is not the low of {cand['opened']}")
    return problems


LEDGER_EVENTS = {CANDIDATE, CONFIRMED, CHALLENGED, FAILED, BROKEN, RECLAIMED, EXPIRED}
LEDGER_HORIZONS = (1, 3, 5, 10)
LEDGER_TABLE = "outcome_ledger_v2"


def _forward_sessions(db, symbol, as_of, scope=None):
    """Usable normal sessions up to as_of, in date order. Uses the same usability rule as the
    replay: not special, and clean (valid OHLC and no unexplained price break), on the primary scope."""
    df = M.load_bars(symbol, as_of, db, scope or DEFAULT_PRIMARY_SCOPE)
    if "identity_blocked" in df and df["identity_blocked"].any():
        raise ValueError("instrument identity under review; outcome calculation withheld")
    keep = (~df["special"]) & df["clean"]
    return df.loc[keep, ["date", "open", "high", "low", "close"]].reset_index(drop=True)


def build_ledger(db, symbol, as_of, events):
    """Outcome rows for the given events. Returns (rows, skipped). Nothing is dropped silently:
    an event whose date is not a usable session is reported in skipped."""
    fwd = _forward_sessions(db, symbol, as_of)
    pos = {d: i for i, d in enumerate(fwd["date"])}
    rows, skipped = [], []
    for e in events:
        if e["status"] not in LEDGER_EVENTS:
            continue
        if e["event_date"] not in pos:
            skipped.append({"candidate_id": e["candidate_id"], "event_date": e["event_date"],
                            "status": e["status"], "reason": "event date is not a usable session"})
            continue
        i, level = pos[e["event_date"]], e["level"]
        for h in LEDGER_HORIZONS:
            if i + h >= len(fwd):
                continue                       # horizon not yet observable as of as_of
            window = fwd.iloc[i + 1: i + h + 1]
            lows, highs = window["low"].values, window["high"].values
            close_h = float(window["close"].iloc[-1])
            row = {
                "symbol": symbol, "candidate_id": e["candidate_id"], "event_date": e["event_date"],
                "event_status": e["status"], "level": level, "horizon": h,
                "horizon_date": window["date"].iloc[-1],
                "close_vs_level_pct": (close_h / level - 1) * 100,
                "max_adverse_pct": (float(lows.min()) / level - 1) * 100,
                "max_favourable_pct": (float(highs.max()) / level - 1) * 100,
                "bars_to_max_adverse": int(lows.argmin()) + 1,
                "bars_to_max_favourable": int(highs.argmax()) + 1,
                "as_of": as_of, "rules_version": RULES["version"]}
            basis = repr((round(row["close_vs_level_pct"], 10), round(row["max_adverse_pct"], 10),
                          round(row["max_favourable_pct"], 10), row["bars_to_max_adverse"],
                          row["bars_to_max_favourable"], row["horizon_date"], round(level, 10)))
            row["values_hash"] = hashlib.sha1(basis.encode()).hexdigest()[:16]
            rows.append(row)
    return rows, skipped


def _create_ledger_views(c):
    """outcome_ledger_latest: the most recently stored version of each logical outcome, for the
    current rules version. outcome_ledger_superseded: earlier versions, kept for audit.
    outcome_ledger_valid: latest outcomes whose event is valid at the same level."""
    v = RULES["version"]
    c.execute("DROP VIEW IF EXISTS outcome_ledger_latest")
    c.execute(f"""CREATE VIEW outcome_ledger_latest AS
                  SELECT o.* FROM {LEDGER_TABLE} o
                  WHERE o.rules_version = '{v}' AND o.rowid = (
                      SELECT MAX(i.rowid) FROM {LEDGER_TABLE} i
                      WHERE i.symbol = o.symbol AND i.candidate_id = o.candidate_id
                        AND i.event_date = o.event_date AND i.event_status = o.event_status
                        AND i.horizon = o.horizon AND i.rules_version = o.rules_version)""")
    c.execute("DROP VIEW IF EXISTS outcome_ledger_superseded")
    c.execute(f"""CREATE VIEW outcome_ledger_superseded AS
                  SELECT o.* FROM {LEDGER_TABLE} o
                  WHERE o.rules_version = '{v}' AND o.rowid < (
                      SELECT MAX(i.rowid) FROM {LEDGER_TABLE} i
                      WHERE i.symbol = o.symbol AND i.candidate_id = o.candidate_id
                        AND i.event_date = o.event_date AND i.event_status = o.event_status
                        AND i.horizon = o.horizon AND i.rules_version = o.rules_version)""")
    c.execute("DROP VIEW IF EXISTS outcome_ledger_valid")
    hold_clause = " AND NOT EXISTS (SELECT 1 FROM identity_outcome_holds h WHERE h.symbol=o.symbol)" if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='identity_outcome_holds'").fetchone() else ""
    c.execute("""CREATE VIEW outcome_ledger_valid AS
                 SELECT o.* FROM outcome_ledger_latest o
                 WHERE EXISTS (SELECT 1 FROM state_events_valid e
                               WHERE e.symbol = o.symbol AND e.candidate_id = o.candidate_id
                                 AND e.event_date = o.event_date AND e.status = o.event_status
                                 AND e.rules_version = o.rules_version AND e.level = o.level)""" + hold_clause)


def persist_ledger(db, rows):
    """Append-only. Returns a dict:
       added              : rows inserted by this call
       correction_rows    : inserted rows that replace an earlier version of the same key
       correction_events  : distinct (candidate_id, event_date) pairs among those corrections
    A re-run with unchanged data reports zero for all three."""
    owned = not isinstance(db, sqlite3.Connection)
    if not owned and not db.in_transaction:
        raise RuntimeError("a borrowed connection requires an explicit transaction")
    with _db_conn(db) as c:
        if owned:
            c.execute("BEGIN IMMEDIATE")
        c.execute(f"""CREATE TABLE IF NOT EXISTS {LEDGER_TABLE} (
                         symbol TEXT, candidate_id TEXT, event_date TEXT, event_status TEXT,
                         level REAL, horizon INTEGER, horizon_date TEXT,
                         close_vs_level_pct REAL, max_adverse_pct REAL, max_favourable_pct REAL,
                         bars_to_max_adverse INTEGER, bars_to_max_favourable INTEGER,
                         values_hash TEXT, as_of TEXT, rules_version TEXT,
                         PRIMARY KEY (symbol, candidate_id, event_date, event_status, horizon,
                                      rules_version, values_hash))""")
        added = corr_rows = 0
        corr_events = set()
        for r in rows:
            key = (r["symbol"], r["candidate_id"], r["event_date"], r["event_status"],
                   r["horizon"], r["rules_version"])
            same = c.execute(
                f"SELECT 1 FROM {LEDGER_TABLE} WHERE symbol=? AND candidate_id=? AND event_date=? "
                f"AND event_status=? AND horizon=? AND rules_version=? AND values_hash=?",
                key + (r["values_hash"],)).fetchone()
            if same:
                continue                                   # this exact version is already stored
            earlier = c.execute(
                f"SELECT 1 FROM {LEDGER_TABLE} WHERE symbol=? AND candidate_id=? AND event_date=? "
                f"AND event_status=? AND horizon=? AND rules_version=?", key).fetchone()
            c.execute(
                f"INSERT INTO {LEDGER_TABLE} VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (r["symbol"], r["candidate_id"], r["event_date"], r["event_status"], r["level"],
                 r["horizon"], r["horizon_date"], r["close_vs_level_pct"], r["max_adverse_pct"],
                 r["max_favourable_pct"], r["bars_to_max_adverse"], r["bars_to_max_favourable"],
                 r["values_hash"], r["as_of"], r["rules_version"]))
            added += 1
            if earlier:
                corr_rows += 1
                corr_events.add((r["candidate_id"], r["event_date"]))
        _create_current_views(c, LEDGER_TABLE, "outcome_ledger_current")
        _create_ledger_views(c)
        if owned:
            c.commit()
    return {"added": added, "correction_rows": corr_rows, "correction_events": len(corr_events)}


def run(db, symbol, as_of):
    state, events = replay(db, symbol, as_of)          # persistence validates against a fresh replay
    result = persist_event_run(db, symbol, as_of, events)
    state["event_run"] = result["event_run"]
    state["events_logged_this_run"] = result["added"]
    state["events_superseded_this_run"] = result["superseded"]
    state["events_retracted_this_run"] = result["retracted"]
    rows, skipped = build_ledger(db, symbol, as_of, events)
    ledger = persist_ledger(db, rows)
    state["ledger_rows_logged_this_run"] = ledger["added"]
    state["ledger_corrections_this_run"] = ledger["correction_rows"]
    state["ledger_correction_events_this_run"] = ledger["correction_events"]
    state["ledger_skipped"] = skipped
    state["grounding_problems"] = grounding_problems(db, state)
    return state


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("usage: python state_engine.py SYMBOL YYYY-MM-DD [--db path]")
        sys.exit(1)
    db = "vsa.db"
    if "--db" in sys.argv:
        db = sys.argv[sys.argv.index("--db") + 1]
    print(json.dumps(M._clean(run(db, sys.argv[1], sys.argv[2])), indent=2))
