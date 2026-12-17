"""First-milestone ingestion and gating, revision 2 (OPERATIONAL_DESIGN_REV3_9 rev 3.10 plus review fixes).

- Every bar keeps its source series. No EQ-only filter.
- A stored value is never overwritten. A NULL stored value (including a NULL series) may be filled from a source row, with
  a logged enrichment. A differing non-NULL value is recorded as a conflict and the stored value is kept.
- A source placeholder is stored as NULL and the raw token is kept beside it. A placeholder is never zero.
- Unresolved conflicts withhold only the outputs they affect. Series and volume conflicts also affect Delivery.
- The 11 September 2026 Delivery quarantine is keyed by trade date and survives re-import until a recorded release.
- Transitions: exact only when both observations have known series and no expected session or unknown-series bar lies
  between them. Otherwise uncertain, with the basis recorded. Symbol-level identity is used; ISIN verification is not
  yet implemented and is stated as a limit.
- Gates require every expected session in a window to have a clean bar. Transitions and uncertain intervals withhold any
  window they overlap.
- Lifecycle: a candidate is interrupted when its horizon overlaps the whole interval (last known old session, first known
  new session], not only the first observed new-series session.
"""
import csv
import datetime as dt
import hashlib
import math
import sqlite3

import metrics_v2 as M

SCHEMA_VERSION = 3
QUARANTINE_SEED = {
    "trade_date": "2026-09-11",
    "field_group": "delivery",
    "reason": "11 Sep 2026: stored DELIV_PER disagrees with DELIV_QTY / TTL_TRD_QNTY on most EQ rows (file-level). "
              "Delivery withheld pending reconciliation to an NSE original.",
}
PLACEHOLDER = "-"
PRICE_VOLUME_FIELDS = ("prev_close", "open", "high", "low", "close", "volume")
DELIVERY_FIELDS = ("deliv_qty", "deliv_pct")
SERIES_FIELD = "series"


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
                         ("series_source", "TEXT"), ("delivery_status", "TEXT"), ("run_id", "TEXT"),
                         ("deliv_qty_token", "TEXT"), ("deliv_pct_token", "TEXT")]:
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
                missing_sessions_between INTEGER, unknown_sessions_between INTEGER,
                status TEXT, basis TEXT, identity_basis TEXT);
            CREATE TABLE IF NOT EXISTS conflicts (
                conflict_id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, date TEXT, field TEXT,
                stored_value TEXT, new_value TEXT, stored_run_id TEXT, new_run_id TEXT,
                status TEXT, resolution_note TEXT);
            CREATE TABLE IF NOT EXISTS enrichment_log (
                enrichment_id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, date TEXT, field TEXT,
                old_value TEXT, new_value TEXT, run_id TEXT, applied_at TEXT);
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
    """(value or None, status). '-' is a placeholder and empty is missing. Neither is ever zero."""
    s = (token or "").strip().replace(",", "")
    if s == PLACEHOLDER:
        return None, "placeholder"
    if s == "":
        return None, "missing"
    try:
        v = float(s)
    except ValueError:
        return None, "invalid"
    if not math.isfinite(v):
        return None, "nonfinite"
    return v, "numeric"


def _delivery_class(dq_val, dq_st, dp_val, dp_st, volume):
    """Classify a delivery pair. Only 'ok' pairs may be displayed as a percentage.
    Placeholders are missing (never zero). Numeric pairs must be finite, non-negative, DELIV_PER in [0,100],
    DELIV_QTY not above a positive traded quantity, and the traded quantity must itself be usable."""
    if dq_st == "placeholder" and dp_st == "placeholder":
        return "placeholder"
    if "placeholder" in (dq_st, dp_st):
        return "partial_placeholder"
    if "nonfinite" in (dq_st, dp_st):
        return "invalid:nonfinite"
    if dq_st != "numeric" or dp_st != "numeric":
        return "invalid:unparseable"
    if dq_val < 0 or dp_val < 0:
        return "invalid:negative"
    if dp_val > 100:
        return "invalid:out_of_range"
    if volume is None or not math.isfinite(volume) or volume <= 0:
        return "invalid:no_usable_volume"
    if dq_val > volume:
        return "invalid:exceeds_volume"
    return "ok"


def _date(token):
    return dt.datetime.strptime(token.strip(), "%d-%b-%Y").date().isoformat()


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def _now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def ingest_file(db_path, csv_path, run_label):
    """Series-preserving ingest.
    Existing rows: price and volume are compared FIRST. Series and Delivery are filled from the source only when the
    row matches the stored bar on every field both sides hold, and the core fields (close, volume) exist on both sides.
    Otherwise nothing is filled and the disagreement is recorded as a conflict. A known value is never overwritten."""
    counts = {"inserted": 0, "corroborated": 0, "enriched": 0, "enrichment_withheld": 0, "conflicts": 0,
              "placeholders": 0, "invalid_delivery": 0, "rows": 0}
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        r = csv.reader(f)
        header = [h.strip() for h in next(r)]
        ix = {h: i for i, h in enumerate(header)}
        rows = [row for row in r if len(row) >= len(header)]
    with _conn(db_path) as c:
        c.execute("INSERT OR REPLACE INTO ingest_runs(run_id, file_name, file_sha256, imported_at, row_count) "
                  "VALUES (?,?,?,?,?)",
                  (run_label, csv_path.replace("\\", "/").split("/")[-1], _sha256(csv_path), _now(), len(rows)))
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
            dq_raw, dp_raw = row[ix["DELIV_QTY"]], row[ix["DELIV_PER"]]
            dq_val, dq_st = _num(dq_raw)
            dp_val, dp_st = _num(dp_raw)
            dstatus = _delivery_class(dq_val, dq_st, dp_val, dp_st, new["volume"])
            if dstatus == "placeholder" or dstatus == "partial_placeholder":
                counts["placeholders"] += 1
            if dstatus.startswith("invalid"):
                counts["invalid_delivery"] += 1
            # only a valid pair supplies Delivery values; anything else is stored as missing with its raw tokens kept
            if dstatus != "ok":
                dq_val, dp_val = None, None
            new.update(deliv_qty=dq_val, deliv_pct=dp_val, series=ser)

            ex = c.execute("SELECT * FROM bars WHERE symbol=? AND date=?", (sym, d)).fetchone()
            if ex is None:
                c.execute("""INSERT INTO bars(symbol, date, prev_close, open, high, low, close, volume,
                             deliv_qty, deliv_pct, series, series_source, delivery_status, run_id,
                             deliv_qty_token, deliv_pct_token)
                             VALUES (?,?,?,?,?,?,?,?,?,?,?,'source_file',?,?,?,?)""",
                          (sym, d, new["prev_close"], new["open"], new["high"], new["low"], new["close"],
                           new["volume"], dq_val, dp_val, ser, dstatus, run_label, dq_raw.strip(), dp_raw.strip()))
                counts["inserted"] += 1
                continue

            # 1. compare price and volume first
            differs, compared = [], set()
            for fld in PRICE_VOLUME_FIELDS:
                stored, incoming = ex[fld], new[fld]
                if stored is not None and incoming is not None:
                    compared.add(fld)
                    if abs(stored - incoming) > 1e-9:
                        differs.append((fld, stored, incoming))
            core_ok = ex["close"] is not None and ex["volume"] is not None and new["close"] is not None \
                and new["volume"] is not None
            matches = core_ok and not differs

            # 2. fill NULL stored values only when the row is a verified match
            if matches:
                fills = []
                if ex["series"] is None:
                    fills.append(("series", ser))
                if ex["delivery_status"] is None:
                    fills.append(("delivery_status", dstatus))
                for fld in DELIVERY_FIELDS:
                    if ex[fld] is None and new[fld] is not None:
                        fills.append((fld, new[fld]))
                if fills:
                    sets = ", ".join(f"{f}=?" for f, _ in fills)
                    args = [v for _, v in fills]
                    if ex["series"] is None:
                        sets += ", series_source=?"
                        args.append("source_file")
                    c.execute(f"UPDATE bars SET {sets} WHERE symbol=? AND date=?", (*args, sym, d))
                    for fld, nv in fills:
                        c.execute("INSERT INTO enrichment_log(symbol, date, field, old_value, new_value, run_id, applied_at) "
                                  "VALUES (?,?,?,?,?,?,?)", (sym, d, fld, None, str(nv), run_label, _now()))
                    counts["enriched"] += 1
                    ex = c.execute("SELECT * FROM bars WHERE symbol=? AND date=?", (sym, d)).fetchone()
                if ex["deliv_qty_token"] is None:
                    c.execute("UPDATE bars SET deliv_qty_token=?, deliv_pct_token=? WHERE symbol=? AND date=?",
                              (dq_raw.strip(), dp_raw.strip(), sym, d))
            elif ex["series"] is None or ex["delivery_status"] is None or \
                    (ex["deliv_qty"] is None and new["deliv_qty"] is not None):
                # enrichment was wanted but not verified: record the reason, do not fill
                c.execute("INSERT INTO enrichment_log(symbol, date, field, old_value, new_value, run_id, applied_at) "
                          "VALUES (?,?,?,?,?,?,?)",
                          (sym, d, "*", "withheld", "match not verified (core fields missing or price/volume differ)",
                           run_label, _now()))
                counts["enrichment_withheld"] += 1

            # 3. record disagreements; the stored value is kept
            for fld, sv, nv in differs:
                c.execute("""INSERT INTO conflicts(symbol, date, field, stored_value, new_value,
                             stored_run_id, new_run_id, status) VALUES (?,?,?,?,?,?,?,'open')""",
                          (sym, d, fld, str(sv), str(nv), ex["run_id"], run_label))
                counts["conflicts"] += 1
            if ex["series"] is not None and ex["series"] != ser:
                c.execute("""INSERT INTO conflicts(symbol, date, field, stored_value, new_value,
                             stored_run_id, new_run_id, status) VALUES (?,?,?,?,?,?,?,'open')""",
                          (sym, d, SERIES_FIELD, ex["series"], ser, ex["run_id"], run_label))
                counts["conflicts"] += 1
            if ex["deliv_pct"] is not None and new["deliv_pct"] is not None and \
                    abs(ex["deliv_pct"] - new["deliv_pct"]) > 1e-9:
                c.execute("""INSERT INTO conflicts(symbol, date, field, stored_value, new_value,
                             stored_run_id, new_run_id, status) VALUES (?,?,?,?,?,?,?,'open')""",
                          (sym, d, "deliv_pct", ex["deliv_pct"], new["deliv_pct"], ex["run_id"], run_label))
                counts["conflicts"] += 1
            if not differs and matches:
                counts["corroborated"] += 1
        c.commit()
        touched = {row[ix["SYMBOL"]].strip() for row in rows}
    for sym in sorted(touched):
        derive_transitions(db_path, sym)
    return counts

# ---------- calendar ----------





# ---------- calendar ----------

def _engine_holidays(db_path):
    """Holiday set exactly as the engine uses it: holidays table plus the static list."""
    holidays, _, _ = M._calendar(db_path, [])
    return set(holidays)


def _is_trading_day(day, holidays):
    return day.weekday() < 5 and day.isoformat() not in holidays


def _expected_between(first, last, holidays):
    """Expected trading sessions strictly between two ISO dates, including special sessions."""
    a = dt.date.fromisoformat(first) + dt.timedelta(days=1)
    b = dt.date.fromisoformat(last)
    out = []
    while a < b:
        if _is_trading_day(a, holidays) or a.isoformat() in M.SPECIAL_SESSIONS:
            out.append(a.isoformat())
        a += dt.timedelta(days=1)
    return out


def _window_sessions(trade_date, n, holidays):
    """The n NORMAL sessions ending at trade_date, as the engine defines baseline windows: special sessions are
    excluded from baselines, so they are not counted here."""
    days, a = [], dt.date.fromisoformat(trade_date)
    while len(days) < n:
        s = a.isoformat()
        if _is_trading_day(a, holidays) and s not in M.SPECIAL_SESSIONS:
            days.append(s)
        a -= dt.timedelta(days=1)
    return list(reversed(days))


def _sessions_after(opened, n, holidays):
    """Date of the n-th expected normal session after `opened`, using the engine calendar."""
    a, k = dt.date.fromisoformat(opened), 0
    while k < n:
        a += dt.timedelta(days=1)
        s = a.isoformat()
        if _is_trading_day(a, holidays) and s not in M.SPECIAL_SESSIONS:
            k += 1
    return a.isoformat()


# ---------- transitions ----------

def derive_transitions(db_path, symbol):
    """Transitions between consecutive KNOWN-series observations that differ.
    exact: both sides known, no expected trading session missing between them, no unknown-series bar between them.
    uncertain: otherwise, with the basis recorded. Identity is symbol-level (the source carries no ISIN here)."""
    holidays = _engine_holidays(db_path)
    out = []
    with _conn(db_path) as c:
        stored = c.execute("SELECT date, series FROM bars WHERE symbol=? ORDER BY date", (symbol,)).fetchall()
        dates = {r["date"]: r["series"] for r in stored}
        known = [r for r in stored if r["series"] is not None]
        for prev, cur in zip(known, known[1:]):
            if prev["series"] == cur["series"]:
                continue
            between = _expected_between(prev["date"], cur["date"], holidays)
            missing = [d for d in between if d not in dates]
            unknown = [d for d in between if d in dates and dates[d] is None]
            basis = []
            if missing:
                basis.append(f"missing_sessions:{len(missing)}")
            if unknown:
                basis.append(f"unknown_series_sessions:{len(unknown)}")
            out.append({
                "symbol": symbol, "from_series": prev["series"], "to_series": cur["series"],
                "last_old_session": prev["date"], "first_new_session": cur["date"],
                "missing_sessions_between": len(missing), "unknown_sessions_between": len(unknown),
                "status": "uncertain" if basis else "exact",
                "basis": ";".join(basis) if basis else "consecutive_known_observations",
                "identity_basis": "symbol_only",
            })
        c.execute("DELETE FROM series_transitions WHERE symbol=?", (symbol,))
        for t in out:
            c.execute("""INSERT INTO series_transitions(symbol, from_series, to_series, last_old_session,
                         first_new_session, missing_sessions_between, unknown_sessions_between, status, basis,
                         identity_basis) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                      (t["symbol"], t["from_series"], t["to_series"], t["last_old_session"], t["first_new_session"],
                       t["missing_sessions_between"], t["unknown_sessions_between"], t["status"], t["basis"],
                       t["identity_basis"]))
        c.commit()
    return out

def _stored_transitions(c, symbol):
    return [dict(r) for r in c.execute("SELECT * FROM series_transitions WHERE symbol=?", (symbol,))]


def _open_conflicts(c, symbol, dates=None, fields=None):
    sql, args = "SELECT * FROM conflicts WHERE symbol=? AND status='open'", [symbol]
    if dates is not None:
        sql += f" AND date IN ({','.join('?' * len(dates))})"
        args += list(dates)
    rows = [dict(r) for r in c.execute(sql, args)]
    if fields is not None:
        rows = [r for r in rows if r["field"] in fields]
    return rows


# ---------- gates ----------

def _previous_session(trade_date, holidays):
    a = dt.date.fromisoformat(trade_date) - dt.timedelta(days=1)
    while not (_is_trading_day(a, holidays) and a.isoformat() not in M.SPECIAL_SESSIONS):
        a -= dt.timedelta(days=1)
    return a.isoformat()


PRICE_VOLUME_REASON_FIELDS = {SERIES_FIELD, "volume"} | set(PRICE_VOLUME_FIELDS)
DELIVERY_REASON_FIELDS = {SERIES_FIELD, "volume"} | set(DELIVERY_FIELDS)
ORDINARY_COVERAGE = 0.8   # 16 of 20 and 80% of 250, as in the engine's existing rules


def _delivery_status_reason(status):
    if status is None:
        return "measured Delivery missing"
    if status == "placeholder":
        return "measured Delivery not reported in source"
    if status == "partial_placeholder":
        return "measured Delivery pair incomplete in source"
    if status.startswith("invalid"):
        return f"measured Delivery invalid ({status})"
    return None


def gate_daily(db_path, symbol, trade_date, window_sessions=20, require_series=None):
    """Structured daily gate. Price/volume and Delivery get separate verdicts.
    Session type: the measured bar and every bar in the baseline span must be the engine's 'normal' sessions.
    Series: measured and baseline must share a known series; require_series (future EQ-only path) also fixes it.
    Price/volume withholds for missing, unclean, non-normal, unknown-series, transition and series/volume/price
    conflicts. Delivery additionally withholds for: its own measured pair not 'ok', quarantine or delivery-field
    conflicts in the window (integrity: any such session withholds the delivery result), and ordinary Delivery
    unavailability under the 16-of-20 rule computed over the population that is not integrity-withheld.
    An integrity problem never withholds the price/volume verdict."""
    holidays = _engine_holidays(db_path)
    pv, dl = [], []
    res = {"trade_date": trade_date,
           "observations": [],
           "price_volume": {"allowed": False, "reasons": pv},
           "delivery": {"allowed": False, "reasons": dl, "integrity_sessions": [], "ordinary_population": None,
                        "usable": None, "required_usable": None}}
    try:
        df = M.load_bars(symbol, trade_date, db_path)
    except ValueError:
        pv.append("withheld: trade date has no stored bar")
        dl.append("withheld: trade date has no stored bar")
        return res
    engine = {str(r["date"]): r for r in df.to_dict("records")}
    measured = engine[trade_date]
    window = _window_sessions(_previous_session(trade_date, holidays), window_sessions, holidays)
    lo = window[0]
    hi = trade_date

    # session type (measured and every stored bar in the baseline span)
    if measured["session_type"] != "normal":
        msg = f"measured session is {measured['session_type']}, not an ordinary session"
        pv.append(msg); dl.append(msg)
    if not bool(measured["clean"]):
        pv.append("withheld: measured session not clean by engine rules")
        dl.append("withheld: measured session not clean by engine rules")
    # Non-normal bars inside the span but outside the ordinary baseline set are kept VISIBLE as observations.
    # They do not withhold: the baseline is the normal sessions only (the engine excludes special sessions from
    # baselines), so they are not used. A non-normal bar that IS used would have to be in the baseline set, and
    # that set contains normal sessions only by construction; the measured bar is checked above.
    for d, r in sorted(engine.items()):
        if lo <= d < hi and r["session_type"] != "normal":
            res["observations"].append(f"{d}: {r['session_type']} session in span, not used in the ordinary baseline")

    absent = [d for d in window if d not in engine]
    if absent:
        msg = f"withheld: {len(absent)} expected session(s) missing from baseline"
        pv.append(msg); dl.append(msg)
    unclean = [d for d in window if d in engine and not bool(engine[d]["clean"])]
    if unclean:
        msg = f"withheld: {len(unclean)} session(s) not clean by engine rules in baseline"
        pv.append(msg); dl.append(msg)

    with _conn(db_path) as c:
        rows = {r["date"]: dict(r) for r in c.execute(
            "SELECT date, series, delivery_status FROM bars WHERE symbol=? AND date BETWEEN ? AND ?",
            (symbol, lo, trade_date))}
        mseries = rows[trade_date]["series"]
        if mseries is None:
            msg = "withheld: series unknown for the measured session"
            pv.append(msg); dl.append(msg)
        if any(rows[d]["series"] is None for d in window if d in rows):
            msg = "withheld: series unknown for a session in baseline"
            pv.append(msg); dl.append(msg)
        if mseries is not None and any(rows[d]["series"] not in (None, mseries) for d in window if d in rows):
            msg = "withheld: baseline series differs from the measured session (series transition)"
            pv.append(msg); dl.append(msg)
        if require_series is not None and mseries is not None and mseries != require_series:
            msg = f"withheld: primary scope requires series {require_series}, measured session is {mseries}"
            pv.append(msg); dl.append(msg)
        if require_series is not None and any(rows[d]["series"] not in (None, require_series)
                                              for d in window if d in rows):
            msg = f"withheld: primary scope requires series {require_series} in baseline"
            pv.append(msg); dl.append(msg)

        span = window + [trade_date]
        conflicts = _open_conflicts(c, symbol, span)
        pv_hit = sorted({x["field"] for x in conflicts if x["field"] in PRICE_VOLUME_REASON_FIELDS})
        dl_hit = sorted({x["field"] for x in conflicts if x["field"] in DELIVERY_REASON_FIELDS})
        if pv_hit:
            msg = f"withheld: unresolved conflict in baseline or measured session ({', '.join(pv_hit)})"
            pv.append(msg)
        if dl_hit:
            dl.append(f"delivery integrity withheld: unresolved conflict in window ({', '.join(dl_hit)})")
            res["delivery"]["integrity_sessions"] += sorted({x["date"] for x in conflicts
                                                             if x["field"] in DELIVERY_REASON_FIELDS})
        for t in _stored_transitions(c, symbol):
            if t["last_old_session"] < trade_date and t["first_new_session"] > lo:
                msg = ("withheld: uncertain series transition overlaps baseline or measured session"
                       if t["status"] == "uncertain"
                       else "withheld: series transition within baseline or measured session")
                pv.append(msg); dl.append(msg)

        # Delivery: the measured pair must itself be valid
        st = rows.get(trade_date, {}).get("delivery_status")
        dmsg = _delivery_status_reason(st)
        if dmsg:
            dl.append("delivery not shown: " + dmsg)
        # Quarantine: any active delivery quarantine in the window or measured session is an integrity problem
        q_dates = {r["trade_date"] for r in c.execute(
            "SELECT trade_date FROM quarantine WHERE field_group='delivery' AND status='active' "
            "AND trade_date BETWEEN ? AND ?", (lo, trade_date))}
        q_hit = [d for d in span if d in q_dates]
        if q_hit:
            dl.append(f"delivery integrity withheld: quarantined session(s) {', '.join(q_hit)}")
            res["delivery"]["integrity_sessions"] += q_hit

    integrity = sorted(set(res["delivery"]["integrity_sessions"]))
    res["delivery"]["integrity_sessions"] = integrity
    k = len([d for d in integrity if d in window])
    if k:
        dl.append("delivery_integrity_withheld: %d session(s) in baseline window" % k)
    population = window_sessions - k
    res["delivery"]["ordinary_population"] = population
    if population > 0:
        required = math.ceil(ORDINARY_COVERAGE * population)
        usable = len([d for d in window if d not in integrity and d in rows
                      and rows[d].get("delivery_status") == "ok"])
        res["delivery"]["usable"] = usable
        res["delivery"]["required_usable"] = required
        if usable < required:
            dl.append(f"delivery_baseline_insufficient: {usable} usable of {required} required")
    else:
        dl.append("ordinary delivery coverage not applicable: every baseline session is integrity-withheld")

    res["price_volume"]["allowed"] = not pv
    res["delivery"]["allowed"] = not dl and dmsg is None
    return res


def daily_ratio_allowed(db_path, symbol, trade_date, window_sessions, measure="price_volume", require_series=None):
    """Compatibility wrapper over gate_daily. Returns (allowed, reason)."""
    if measure not in ("price_volume", "delivery"):
        raise ValueError(measure)
    res = gate_daily(db_path, symbol, trade_date, window_sessions, require_series)[measure]
    if res["allowed"]:
        return True, "ok"
    return False, "; ".join(res["reasons"]) or "withheld"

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
        if bar["delivery_status"] is None or bar["delivery_status"] == "partial_placeholder":
            return None, "Delivery is incomplete in the source for this session."
        if str(bar["delivery_status"]).startswith("invalid"):
            return None, "Delivery is invalid in the source for this session and is not shown."
        if bar["series"] is None:
            return None, "Delivery is not interpretable: series unknown for this session."
        if _open_conflicts(c, symbol, [trade_date], fields=(SERIES_FIELD, "volume") + DELIVERY_FIELDS):
            return None, "Delivery is under review: source records disagree."
        if bar["deliv_pct"] is None:
            return None, "Delivery was not reported in the source for this session."
        return bar["deliv_pct"], "ok"


def price_visible(db_path, symbol, trade_date):
    with _conn(db_path) as c:
        bar = c.execute("SELECT * FROM bars WHERE symbol=? AND date=?", (symbol, trade_date)).fetchone()
        if bar is None:
            return None
        under = bool(_open_conflicts(c, symbol, [trade_date], fields=(SERIES_FIELD,) + PRICE_VOLUME_FIELDS))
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
    """Interrupted when the horizon (opened, end] overlaps the whole interval (last_old, first_new] of any transition.
    For an uncertain transition the real boundary can lie anywhere in that interval, so the whole interval counts."""
    end = _sessions_after(opened, horizon_sessions, _engine_holidays(db_path))
    with _conn(db_path) as c:
        for t in _stored_transitions(c, symbol):
            lo, hi = t["last_old_session"], t["first_new_session"]
            if lo < end and hi > opened:
                return {"outcome": "interrupted", "confirmed_or_failed": None,
                        "reason": f"{t['status']} series transition between {lo} and {hi} overlaps horizon"}
    return {"outcome": "evaluable", "confirmed_or_failed": None, "reason": "no transition overlaps horizon"}


def weekly_composition(db_path, symbol, week_start):
    """Label a Monday-to-Friday week; excluded from ordinary baselines when it has unknown series or a transition."""
    mon = dt.date.fromisoformat(week_start)
    fri = mon + dt.timedelta(days=4)
    with _conn(db_path) as c:
        rows = c.execute("SELECT date, series FROM bars WHERE symbol=? AND date BETWEEN ? AND ? ORDER BY date",
                         (symbol, mon.isoformat(), fri.isoformat())).fetchall()
        prev = c.execute("SELECT series FROM bars WHERE symbol=? AND date < ? AND series IS NOT NULL "
                         "ORDER BY date DESC LIMIT 1", (symbol, mon.isoformat())).fetchone()
        transitions = _stored_transitions(c, symbol)
    if any(r["series"] is None for r in rows):
        return "unknown_series_week", True
    series = {r["series"] for r in rows}
    transition_in_week = any(mon.isoformat() <= t["first_new_session"] <= fri.isoformat() or
                             (t["last_old_session"] < mon.isoformat() < t["first_new_session"])
                             for t in transitions)
    if len(series) > 1:
        return "mixed_series_week", True
    if len(series) == 1 and prev is not None and rows and rows[0]["series"] != prev["series"]:
        return "new_series_only_transition_week", True
    if transition_in_week:
        return "transition_week", True
    return "single_series_week", False
