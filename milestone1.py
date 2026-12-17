"""First-milestone ingestion and gating (OPERATIONAL_DESIGN_REV3_9, revision 3.10).

Working-copy implementation. Rules:
- every bar keeps its source series; no EQ-only filter;
- an existing stored value is never overwritten; a differing new value is recorded as a conflict;
- a source placeholder '-' is stored as NULL with delivery_status = 'placeholder', token not converted to zero;
- an unresolved conflict withholds dependent outputs; the stored value is shown with under_review;
- the 11 September 2026 Delivery quarantine is keyed by trade date and survives re-import until released;
- transitions are bounded by consecutive stored series observations: exact when no expected session is missing
  between them, uncertain otherwise;
- windows that span a transition, an uncertain interval or an unknown series are withheld from ratios;
- weekly composition labels mixed and new-series-only transition weeks, which are excluded from baselines.
"""
import csv
import datetime as dt
import hashlib
import sqlite3

import metrics_v2 as M

SCHEMA_VERSION = 2
QUARANTINE_SEED = {
    "trade_date": "2026-09-11",
    "field_group": "delivery",
    "reason": "11 Sep 2026: stored DELIV_PER disagrees with DELIV_QTY / TTL_TRD_QNTY on most EQ rows (file-level). "
              "Delivery withheld pending reconciliation to an NSE original.",
}
PLACEHOLDER = "-"


def _conn(db_path):
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    return c


def _has_col(c, table, col):
    return any(r[1] == col for r in c.execute(f"PRAGMA table_info({table})"))


def migrate_schema(db_path):
    """Idempotent, in-place upgrade. Run only on a working copy."""
    with _conn(db_path) as c:
        for col, typ in [("series", "TEXT"), ("isin", "TEXT"), ("isin_source", "TEXT"),
                         ("series_source", "TEXT"), ("delivery_status", "TEXT"), ("run_id", "TEXT")]:
            if not _has_col(c, "bars", col):
                c.execute(f"ALTER TABLE bars ADD COLUMN {col} {typ}")
        c.executescript("""
            CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS ingest_runs (
                run_id TEXT PRIMARY KEY, file_name TEXT, file_sha256 TEXT,
                imported_at TEXT, row_count INTEGER);
            CREATE TABLE IF NOT EXISTS series_transitions (
                transition_id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, from_series TEXT,
                to_series TEXT, last_old_session TEXT, first_new_session TEXT,
                missing_sessions_between INTEGER, status TEXT);
            CREATE TABLE IF NOT EXISTS conflicts (
                conflict_id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, date TEXT, field TEXT,
                stored_value TEXT, new_value TEXT, stored_run_id TEXT, new_run_id TEXT,
                status TEXT, resolution_note TEXT);
            CREATE TABLE IF NOT EXISTS quarantine (
                quarantine_id INTEGER PRIMARY KEY AUTOINCREMENT, trade_date TEXT, field_group TEXT,
                reason TEXT, status TEXT, released_by TEXT, release_note TEXT);
        """)
        c.execute("INSERT OR IGNORE INTO schema_version(version) VALUES (?)", (SCHEMA_VERSION,))
        exists = c.execute("SELECT 1 FROM quarantine WHERE trade_date=? AND field_group=?",
                           (QUARANTINE_SEED["trade_date"], QUARANTINE_SEED["field_group"])).fetchone()
        if not exists:
            c.execute("INSERT INTO quarantine(trade_date, field_group, reason, status) VALUES (?,?,?,'active')",
                      (QUARANTINE_SEED["trade_date"], QUARANTINE_SEED["field_group"], QUARANTINE_SEED["reason"]))
        c.commit()


# ---------- parsing ----------

def _num(token):
    """Return (value or None, status). '-' is a placeholder and empty is missing. Neither is ever zero."""
    s = (token or "").strip().replace(",", "")
    if s == PLACEHOLDER:
        return None, "placeholder"
    if s == "":
        return None, "missing"
    try:
        return float(s), "numeric"
    except ValueError:
        return None, "invalid"


def _date(token):
    return dt.datetime.strptime(token.strip(), "%d-%b-%Y").date().isoformat()


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def ingest_file(db_path, csv_path, run_label):
    """Series-preserving, non-overwriting ingest. Returns counts."""
    counts = {"inserted": 0, "corroborated": 0, "conflicts": 0, "placeholders": 0, "rows": 0}
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        r = csv.reader(f)
        header = [h.strip() for h in next(r)]
        ix = {h: i for i, h in enumerate(header)}
        rows = [row for row in r if len(row) >= len(header)]
    with _conn(db_path) as c:
        c.execute("INSERT OR REPLACE INTO ingest_runs(run_id, file_name, file_sha256, imported_at, row_count) "
                  "VALUES (?,?,?,?,?)",
                  (run_label, csv_path.replace("\\", "/").split("/")[-1], _sha256(csv_path),
                   dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), len(rows)))
        for row in rows:
            counts["rows"] += 1
            sym = row[ix["SYMBOL"]].strip()
            ser = row[ix["SERIES"]].strip().upper()
            d = _date(row[ix["DATE1"]])
            new = {
                "prev_close": _num(row[ix["PREV_CLOSE"]])[0],
                "open": _num(row[ix["OPEN_PRICE"]])[0],
                "high": _num(row[ix["HIGH_PRICE"]])[0],
                "low": _num(row[ix["LOW_PRICE"]])[0],
                "close": _num(row[ix["CLOSE_PRICE"]])[0],
                "volume": _num(row[ix["TTL_TRD_QNTY"]])[0],
            }
            dq_val, dq_st = _num(row[ix["DELIV_QTY"]])
            dp_val, dp_st = _num(row[ix["DELIV_PER"]])
            if dq_st == "placeholder" and dp_st == "placeholder":
                dstatus = "placeholder"
                counts["placeholders"] += 1
            elif dq_st == "numeric" and dp_st == "numeric":
                dstatus = "ok"
            else:
                dstatus = "partial_placeholder" if "placeholder" in (dq_st, dp_st) else "invalid"
                if "placeholder" in (dq_st, dp_st):
                    counts["placeholders"] += 1
            new.update(deliv_qty=dq_val, deliv_pct=dp_val, series=ser)

            ex = c.execute("SELECT * FROM bars WHERE symbol=? AND date=?", (sym, d)).fetchone()
            if ex is None:
                c.execute("""INSERT INTO bars(symbol, date, prev_close, open, high, low, close, volume,
                             deliv_qty, deliv_pct, series, series_source, delivery_status, run_id)
                             VALUES (?,?,?,?,?,?,?,?,?,?,?,'source_file',?,?)""",
                          (sym, d, new["prev_close"], new["open"], new["high"], new["low"], new["close"],
                           new["volume"], dq_val, dp_val, ser, dstatus, run_label))
                counts["inserted"] += 1
                continue

            # existing row: compare each field; never overwrite; differences become conflicts
            differs = []
            if ex["series"] is not None and ex["series"] != ser:
                differs.append(("series", ex["series"], ser))
            for fld in ("prev_close", "open", "high", "low", "close", "volume", "deliv_qty", "deliv_pct"):
                stored, incoming = ex[fld], new[fld]
                if stored is not None and incoming is not None and abs(stored - incoming) > 1e-9:
                    differs.append((fld, stored, incoming))
            if not differs:
                counts["corroborated"] += 1
                continue
            for fld, sv, nv in differs:
                c.execute("""INSERT INTO conflicts(symbol, date, field, stored_value, new_value,
                             stored_run_id, new_run_id, status) VALUES (?,?,?,?,?,?,?,'open')""",
                          (sym, d, fld, str(sv), str(nv), ex["run_id"], run_label))
                counts["conflicts"] += 1
        c.commit()
        touched = {row[ix["SYMBOL"]].strip() for row in rows}
    for sym in sorted(touched):
        derive_transitions(db_path, sym)   # keep the transition table current as data arrives
    return counts


# ---------- calendar and transitions ----------

def _expected_between(first, last):
    """Weekdays strictly between two ISO dates that are not holidays (static calendar)."""
    a = dt.date.fromisoformat(first) + dt.timedelta(days=1)
    b = dt.date.fromisoformat(last)
    out = []
    while a < b:
        s = a.isoformat()
        if a.weekday() < 5 and s not in M.HOLIDAYS_ALL:
            out.append(s)
        a += dt.timedelta(days=1)
    return out


def _series_sequence(c, symbol):
    return c.execute("SELECT date, series FROM bars WHERE symbol=? AND series IS NOT NULL ORDER BY date",
                     (symbol,)).fetchall()


def derive_transitions(db_path, symbol):
    """Transitions from consecutive stored series observations. Exact only when no expected session is missing
    between the two observations; otherwise uncertain. Rows with unknown series never drive derivation."""
    out = []
    with _conn(db_path) as c:
        seq = _series_sequence(c, symbol)
        stored_dates = {r["date"] for r in c.execute("SELECT date FROM bars WHERE symbol=?", (symbol,))}
        for prev, cur in zip(seq, seq[1:]):
            if prev["series"] == cur["series"]:
                continue
            missing = [d for d in _expected_between(prev["date"], cur["date"]) if d not in stored_dates]
            out.append({
                "symbol": symbol, "from_series": prev["series"], "to_series": cur["series"],
                "last_old_session": prev["date"], "first_new_session": cur["date"],
                "missing_sessions_between": len(missing),
                "status": "exact" if not missing else "uncertain",
            })
        c.execute("DELETE FROM series_transitions WHERE symbol=?", (symbol,))
        for t in out:
            c.execute("""INSERT INTO series_transitions(symbol, from_series, to_series,
                         last_old_session, first_new_session, missing_sessions_between, status)
                         VALUES (?,?,?,?,?,?,?)""",
                      (t["symbol"], t["from_series"], t["to_series"], t["last_old_session"],
                       t["first_new_session"], t["missing_sessions_between"], t["status"]))
        c.commit()
    return out


def _stored_transitions(c, symbol):
    return [dict(r) for r in c.execute("SELECT * FROM series_transitions WHERE symbol=?", (symbol,))]


def _sessions_back(trade_date, n):
    """The n expected trading dates ending at trade_date (inclusive), oldest first."""
    days, a = [], dt.date.fromisoformat(trade_date)
    while len(days) < n:
        if a.weekday() < 5 and a.isoformat() not in M.HOLIDAYS_ALL:
            days.append(a.isoformat())
        a -= dt.timedelta(days=1)
    return list(reversed(days))


# ---------- gating ----------

def _open_conflicts(c, symbol, dates=None):
    if dates is None:
        return c.execute("SELECT * FROM conflicts WHERE symbol=? AND status='open'", (symbol,)).fetchall()
    q = ",".join("?" * len(dates))
    return c.execute(f"SELECT * FROM conflicts WHERE symbol=? AND status='open' AND date IN ({q})",
                     (symbol, *dates)).fetchall()


def daily_ratio_allowed(db_path, symbol, trade_date, window_sessions):
    """A daily ratio over the window is allowed only when no conflict, unknown series, transition or uncertain
    interval touches the window."""
    window = _sessions_back(trade_date, window_sessions)
    with _conn(db_path) as c:
        if _open_conflicts(c, symbol, window):
            return False, "withheld: unresolved conflict in window"
        q = ",".join("?" * len(window))
        if c.execute(f"SELECT 1 FROM bars WHERE symbol=? AND series IS NULL AND date IN ({q})",
                     (symbol, *window)).fetchone():
            return False, "withheld: series unknown for a session in window"
        lo, hi = window[0], window[-1]
        for t in _stored_transitions(c, symbol):
            if t["last_old_session"] < hi and t["first_new_session"] > lo:
                if t["status"] == "uncertain":
                    return False, "withheld: uncertain series transition in window"
                return False, "withheld: window spans series transition"
    return True, "ok"


def delivery_visible(db_path, symbol, trade_date):
    with _conn(db_path) as c:
        if c.execute("SELECT 1 FROM quarantine WHERE trade_date=? AND field_group='delivery' AND status='active'",
                     (trade_date,)).fetchone():
            return None, "Delivery data is unavailable for this session pending reconciliation."
        bar = c.execute("SELECT * FROM bars WHERE symbol=? AND date=?", (symbol, trade_date)).fetchone()
        if bar is None:
            return None, "No stored bar for this session."
        if bar["delivery_status"] == "placeholder":
            return None, "Delivery was not reported in the source for this session."
        if any(cf["field"] in ("deliv_qty", "deliv_pct") for cf in _open_conflicts(c, symbol, [trade_date])):
            return None, "Delivery is under review: source records disagree."
        if bar["deliv_pct"] is None:
            return None, "Delivery was not reported in the source for this session."
        return bar["deliv_pct"], "ok"


def price_visible(db_path, symbol, trade_date):
    with _conn(db_path) as c:
        bar = c.execute("SELECT * FROM bars WHERE symbol=? AND date=?", (symbol, trade_date)).fetchone()
        if bar is None:
            return None
        under = len(_open_conflicts(c, symbol, [trade_date])) > 0
        return {"open": bar["open"], "high": bar["high"], "low": bar["low"], "close": bar["close"],
                "volume": bar["volume"], "under_review": under, "descriptive_only": bar["series"] is None,
                "series": bar["series"]}


def conflicts_for(db_path, symbol, trade_date):
    with _conn(db_path) as c:
        return [dict(r) for r in c.execute("SELECT * FROM conflicts WHERE symbol=? AND date=?",
                                           (symbol, trade_date))]


def release_quarantine(db_path, trade_date, reviewer, note):
    with _conn(db_path) as c:
        c.execute("UPDATE quarantine SET status='released', released_by=?, release_note=? "
                  "WHERE trade_date=? AND field_group='delivery' AND status='active'",
                  (reviewer, note, trade_date))
        c.commit()


def candidate_outcome_status(db_path, symbol, opened, horizon_sessions):
    """A candidate whose horizon crosses a transition (exact or uncertain) has no confirmed or failed outcome."""
    end = _sessions_back(opened, 1)[0]
    a = dt.date.fromisoformat(opened)
    n = 0
    while n < horizon_sessions:
        a += dt.timedelta(days=1)
        if a.weekday() < 5 and a.isoformat() not in M.HOLIDAYS_ALL:
            n += 1
    end = a.isoformat()
    with _conn(db_path) as c:
        for t in _stored_transitions(c, symbol):
            if opened < t["first_new_session"] <= end:
                return {"outcome": "interrupted", "confirmed_or_failed": None,
                        "reason": f"series transition ({t['status']}) on {t['first_new_session']} within horizon"}
    return {"outcome": "evaluable", "confirmed_or_failed": None, "reason": "no transition in horizon"}


def weekly_composition(db_path, symbol, week_start):
    """Label a Monday-to-Friday week by its series composition, and state whether it is excluded from baselines."""
    mon = dt.date.fromisoformat(week_start)
    fri = mon + dt.timedelta(days=4)
    with _conn(db_path) as c:
        rows = c.execute("SELECT date, series FROM bars WHERE symbol=? AND date BETWEEN ? AND ? "
                         "AND series IS NOT NULL ORDER BY date", (symbol, mon.isoformat(), fri.isoformat())).fetchall()
        prev = c.execute("SELECT series FROM bars WHERE symbol=? AND date < ? AND series IS NOT NULL "
                         "ORDER BY date DESC LIMIT 1", (symbol, mon.isoformat())).fetchone()
        series = {r["series"] for r in rows}
        transition_in_week = any(mon.isoformat() <= t["first_new_session"] <= fri.isoformat()
                                 for t in _stored_transitions(c, symbol))
    if len(series) > 1:
        return "mixed_series_week", True
    if len(series) == 1 and prev is not None and rows[0]["series"] != prev["series"]:
        return "new_series_only_transition_week", True
    if transition_in_week:
        return "transition_week", True
    return "single_series_week", False
