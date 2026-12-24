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
from db_connections import managed_connection
import sqlite3

import metrics_v2 as M

SCHEMA_VERSION = 4
DEFAULT_PRIMARY_SCOPE = "EQ"   # EQ-only primary analysis (rev 3.11). "ALL" keeps the superseded all-series behaviour.
PRIMARY_SCOPES = ("EQ", "ALL")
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
    return managed_connection(db_path, row_factory=sqlite3.Row)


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
            CREATE TABLE IF NOT EXISTS non_eq_observations (
                obs_id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, date TEXT, series TEXT,
                run_id TEXT, row_sha256 TEXT, UNIQUE (symbol, date, series, run_id));
            CREATE TABLE IF NOT EXISTS series_interruptions (
                interruption_id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, observed_series TEXT,
                first_non_eq_session TEXT, last_eq_before TEXT, first_eq_after TEXT, status TEXT,
                cause TEXT, source_run_id TEXT);
            CREATE TABLE IF NOT EXISTS same_day_alternates (
                alt_id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, date TEXT, series TEXT,
                run_id TEXT, status TEXT);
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


def _pct_mismatch(dq_val, dp_val, volume):
    """True when the source percentage differs from delivered / traded x 100 by MORE than the engine's tolerance.
    The boundary is inclusive: a difference of exactly the tolerance is accepted. Rounded to 6 dp to remove float noise.
    Neither source field is assumed to be the wrong one."""
    if volume is None or not math.isfinite(volume) or volume <= 0 or dq_val is None or dp_val is None:
        return False
    recomputed = dq_val / volume * 100.0
    return round(abs(dp_val - recomputed), 6) > M.DELIVERY_PCT_TOLERANCE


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
    if _pct_mismatch(dq_val, dp_val, volume):
        return "pct_mismatch"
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


def ingest_file(db_path, csv_path, run_label, primary_scope=None):
    """Series-preserving ingest.
    Existing rows: price and volume are compared FIRST. Series and Delivery are filled from the source only when the
    row matches the stored bar on every field both sides hold, and the core fields (close, volume) exist on both sides.
    Otherwise nothing is filled and the disagreement is recorded as a conflict. A known value is never overwritten."""
    scope = primary_scope or DEFAULT_PRIMARY_SCOPE
    if scope not in PRIMARY_SCOPES:
        raise ValueError(scope)
    counts = {"non_eq_observations": 0, "inserted": 0, "corroborated": 0, "enriched": 0, "enrichment_withheld": 0, "conflicts": 0,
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
            if scope == "EQ" and ser != "EQ":
                # not part of the primary EQ history: keep the observation as evidence; it may create an interruption
                c.execute("INSERT OR IGNORE INTO non_eq_observations(symbol, date, series, run_id, row_sha256) "
                          "VALUES (?,?,?,?,?)",
                          (sym, d, ser, run_label, hashlib.sha256(",".join(row).encode("utf-8")).hexdigest()))
                counts["non_eq_observations"] += 1
                continue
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
            if dstatus not in ("ok", "pct_mismatch"):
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

            # 1. compare price and volume first; Delivery is compared separately, field by field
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
            dl_differs = []
            for fld, tok_raw in (("deliv_qty", dq_raw), ("deliv_pct", dp_raw)):
                stored, incoming = ex[fld], new[fld]
                if stored is not None and incoming is not None:
                    if abs(stored - incoming) > 1e-9:
                        dl_differs.append((fld, stored, incoming))
                elif stored is not None and incoming is None:
                    # a later placeholder or invalid value never erases a stored numeric value: it is a conflict
                    dl_differs.append((fld, stored, tok_raw.strip() or dstatus))
            if ex["delivery_status"] is not None and ex["delivery_status"] != dstatus:
                dl_differs.append(("delivery_status", ex["delivery_status"], dstatus))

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
            for fld, sv, nv in dl_differs:
                c.execute("""INSERT INTO conflicts(symbol, date, field, stored_value, new_value,
                             stored_run_id, new_run_id, status) VALUES (?,?,?,?,?,?,?,'open')""",
                          (sym, d, fld, str(sv), str(nv), ex["run_id"], run_label))
                counts["conflicts"] += 1
            if not differs and not dl_differs and matches:
                counts["corroborated"] += 1
        c.commit()
        touched = {row[ix["SYMBOL"]].strip() for row in rows}
    for sym in sorted(touched):
        derive_transitions(db_path, sym)
        if scope == "EQ":
            _refresh_interruptions(db_path, sym)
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

def _refresh_interruptions(db_path, symbol):
    """Derive interruptions from the retained non-EQ observations. A non-EQ observation creates an interruption only
    when no EQ bar exists for that session. Where an EQ bar exists on the same session, the observation is a same-day
    alternate: EQ stays the primary bar and the session is under review. Derived tables are rebuilt; evidence is kept."""
    import bisect
    with _conn(db_path) as c:
        eq = sorted(r[0] for r in c.execute("SELECT date FROM bars WHERE symbol=? AND series='EQ'", (symbol,)))
        eq_set = set(eq)
        obs = [dict(r) for r in c.execute(
            "SELECT date, series, run_id FROM non_eq_observations WHERE symbol=? ORDER BY date, series", (symbol,))]
        c.execute("DELETE FROM same_day_alternates WHERE symbol=?", (symbol,))
        c.execute("DELETE FROM series_interruptions WHERE symbol=?", (symbol,))
        elig = []
        for o in obs:
            if o["date"] in eq_set:
                c.execute("INSERT INTO same_day_alternates(symbol, date, series, run_id, status) "
                          "VALUES (?,?,?,?,'under_review')", (symbol, o["date"], o["series"], o["run_id"]))
            else:
                elig.append(o)
        groups = []
        for o in elig:
            if groups:
                idx = bisect.bisect_right(eq, groups[-1]["last"])
                eq_between = idx < len(eq) and eq[idx] < o["date"]
                if not eq_between:
                    g = groups[-1]
                    g["last"] = o["date"]; g["series"].add(o["series"])
                    continue
            groups.append({"start": o["date"], "last": o["date"], "series": {o["series"]}, "run": o["run_id"]})
        for g in groups:
            i_before = bisect.bisect_left(eq, g["start"]) - 1
            i_after = bisect.bisect_right(eq, g["last"])
            last_eq_before = eq[i_before] if i_before >= 0 else None
            first_eq_after = eq[i_after] if i_after < len(eq) else None
            series_txt = ",".join(sorted(g["series"]))
            if last_eq_before is None:
                # never EQ-primary in the evidence (for example government securities): not an interruption of an
                # EQ history. Kept as evidence, excluded from the gate and from replay.
                # no VERIFIED prior EQ in the loaded evidence: this is NOT proof the security was never EQ
                # (legacy rows may be unknown-series, or prior history may lie outside the loaded window)
                status, cause = "out_of_scope", f"non_eq_only_no_verified_prior_eq:{series_txt}"
            else:
                status = "open" if first_eq_after is None else "closed"
                cause = f"observed_non_eq_series:{series_txt}"
            c.execute("""INSERT INTO series_interruptions(symbol, observed_series, first_non_eq_session, last_eq_before,
                         first_eq_after, status, cause, source_run_id) VALUES (?,?,?,?,?,?,?,?)""",
                      (symbol, series_txt, g["start"], last_eq_before, first_eq_after, status, cause, g["run"]))
        c.commit()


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


def _gate_delivery_reason(row, volume):
    """Why a measured Delivery pair cannot be used, or None. Fail closed: only status 'ok' with finite, in-range,
    internally consistent values passes. Reason strings name the failing condition."""
    st = row.get("delivery_status")
    if st is None:
        return "measured Delivery status not recorded"
    if st == "placeholder":
        return "measured Delivery not reported in source"
    if st == "partial_placeholder":
        return "measured Delivery pair incomplete in source"
    if str(st).startswith("invalid"):
        return f"measured Delivery invalid ({st})"
    if st == "pct_mismatch":
        return "measured Delivery percentage does not match delivered quantity / traded quantity"
    if st != "ok":
        return f"measured Delivery status '{st}' is unrecognised"
    dq, dp = row.get("deliv_qty"), row.get("deliv_pct")
    if dq is None or dp is None or not (math.isfinite(dq) and math.isfinite(dp)):
        return "measured Delivery fields invalid or missing for status ok"
    if dq < 0 or dp < 0 or dp > 100:
        return "measured Delivery invalid: value out of allowed range"
    if volume is None or not math.isfinite(volume) or volume <= 0:
        return "measured traded volume unusable for Delivery"
    if dq > volume:
        return "measured delivered quantity exceeds traded quantity"
    if _pct_mismatch(dq, dp, volume):
        return "measured Delivery percentage does not match delivered quantity / traded quantity"
    return None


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


def _require_schema(db_path, minimum=SCHEMA_VERSION):
    """Fail closed: the gate reads EQ-only tables that older copies do not have."""
    with _conn(db_path) as c:
        row = c.execute("SELECT MAX(version) FROM schema_version").fetchone()
    version = row[0] if row and row[0] is not None else 0
    if version < minimum:
        raise RuntimeError(f"database schema version {version} is older than required {minimum}; run migrate_schema on a working copy")


def gate_daily(db_path, symbol, trade_date, window_sessions=20, require_series=None):
    """Structured daily gate, v4.
    SHARED prerequisites (both verdicts): measured and every baseline session is the engine's 'normal' session
    (explicitly checked per bar); series known, compatible and (if set) EQ; no series, volume or transition problem;
    valid positive volume in the measured session and baseline; no missing baseline bar; series/volume conflicts.
    PRICE/VOLUME only: measured and baseline bars clean by engine rules; price-field conflicts.
    DELIVERY only: the measured Delivery pair valid (fail closed); integrity (quarantine or Delivery-field conflict
    in the span) withholds the ratio and reports why, and coverage is not computed while integrity is open; otherwise
    the 16-of-20 ordinary rule over baseline sessions with valid Delivery.
    A price-only defect never withholds Delivery; a Delivery-only defect never withholds price/volume."""
    _require_schema(db_path)
    if require_series is None and DEFAULT_PRIMARY_SCOPE == "EQ":
        require_series = "EQ"    # primary path: EQ only. Pass require_series explicitly to override.
    holidays = _engine_holidays(db_path)
    shared, pvo, dlo, obs = [], [], [], []
    res = {"trade_date": trade_date, "observations": obs,
           "price_volume": {"allowed": False, "reasons": shared + pvo},
           "delivery": {"allowed": False, "reasons": shared + dlo, "integrity_sessions": [],
                        "usable": None, "required_usable": None}}
    scope = "EQ" if DEFAULT_PRIMARY_SCOPE == "EQ" else "ALL"
    try:
        df = M.load_bars(symbol, trade_date, db_path, primary_scope=scope)
    except ValueError:
        shared.append("withheld: trade date has no primary EQ bar" if scope == "EQ" else "withheld: trade date has no stored bar")
        res["price_volume"]["reasons"] = shared + pvo
        res["delivery"]["reasons"] = shared + dlo
        return res
    engine = {str(r["date"]): r for r in df.to_dict("records")}
    measured = engine[trade_date]
    window = _window_sessions(_previous_session(trade_date, holidays), window_sessions, holidays)
    lo = window[0]
    span = window + [trade_date]

    # explicit session type: measured bar, and every baseline bar actually selected
    if measured["session_type"] != "normal":
        shared.append(f"measured session is {measured['session_type']}, not an ordinary session")
    for d in window:
        if d in engine and engine[d]["session_type"] != "normal":
            shared.append(f"baseline bar {d} classified {engine[d]['session_type']} by engine, not an ordinary session")
    for d, r in sorted(engine.items()):
        if lo <= d < trade_date and d not in window and r["session_type"] != "normal":
            obs.append(f"{d}: {r['session_type']} session in span, not used in the ordinary baseline")

    absent = [d for d in window if d not in engine]
    if absent:
        shared.append(f"withheld: {len(absent)} expected session(s) missing from baseline")

    # volume usable for both verdicts
    for d in span:
        if d in engine and not bool(engine[d]["volume_valid"]):
            shared.append(f"withheld: traded volume not valid on {d}")

    # clean bars: price/volume only
    if not bool(measured["clean"]):
        pvo.append("withheld: measured session not clean by engine rules")
    unclean = [d for d in window if d in engine and not bool(engine[d]["clean"])]
    if unclean:
        pvo.append(f"withheld: {len(unclean)} session(s) not clean by engine rules in baseline")

    with _conn(db_path) as c:
        rows = {r["date"]: dict(r) for r in c.execute(
            "SELECT * FROM bars WHERE symbol=? AND date BETWEEN ? AND ?", (symbol, lo, trade_date))}
        if scope == "EQ":
            # a stored non-EQ bar is not a primary session: it is treated as absent, so it cannot change the verdict.
            # Unknown-series rows are kept so that they are still reported as unknown, not as missing.
            non_eq = {d for d, r in rows.items() if r["series"] not in (None, "EQ")}
            if trade_date in non_eq:
                shared.append("withheld: measured session is a non-EQ series bar, not a primary EQ session")
            rows = {d: r for d, r in rows.items() if d not in non_eq}
        mseries = rows[trade_date]["series"] if trade_date in rows else None
        if mseries is None:
            shared.append("withheld: series unknown for the measured session")
        if any(rows[d]["series"] is None for d in window if d in rows):
            shared.append("withheld: series unknown for a session in baseline")
        if mseries is not None and any(rows[d]["series"] not in (None, mseries) for d in window if d in rows):
            shared.append("withheld: baseline series differs from the measured session (series transition)")
        if require_series is not None and mseries is not None and mseries != require_series:
            shared.append(f"withheld: primary scope requires series {require_series}, measured session is {mseries}")
        if require_series is not None and any(rows[d]["series"] not in (None, require_series)
                                              for d in window if d in rows):
            shared.append(f"withheld: primary scope requires series {require_series} in baseline")

        for it in [dict(r) for r in c.execute(
                "SELECT * FROM series_interruptions WHERE symbol=? AND status IN ('open','closed')", (symbol,))]:
            end = it["first_eq_after"]
            if it["first_non_eq_session"] <= trade_date and (end is None or end > lo):
                shared.append(f"withheld: {it['cause']} interruption from {it['first_non_eq_session']} "
                              f"overlaps baseline or measured session (no primary EQ bars in that interval)")
        alts = sorted(r[0] for r in c.execute("SELECT date FROM same_day_alternates WHERE symbol=? AND date BETWEEN ? AND ?",
                                               (symbol, lo, trade_date)))
        if alts:
            shared.append("withheld: same-day alternate series under review on " + ", ".join(alts))
        conflicts = _open_conflicts(c, symbol, span)
        shared_hit = sorted({x["field"] for x in conflicts if x["field"] in (SERIES_FIELD, "volume")})
        if shared_hit:
            shared.append(f"withheld: unresolved conflict in baseline or measured session ({', '.join(shared_hit)})")
        price_hit = sorted({x["field"] for x in conflicts if x["field"] in PRICE_VOLUME_FIELDS})
        if price_hit:
            pvo.append(f"withheld: unresolved price conflict in baseline or measured session ({', '.join(price_hit)})")
        deliv_conf_dates = sorted({x["date"] for x in conflicts
                                   if x["field"] in ("deliv_qty", "deliv_pct", "delivery_status")})

        for t in _stored_transitions(c, symbol):
            if t["last_old_session"] < trade_date and t["first_new_session"] > lo:
                shared.append("withheld: uncertain series transition overlaps baseline or measured session"
                              if t["status"] == "uncertain"
                              else "withheld: series transition within baseline or measured session")

        pct_dates = {d for d in span if d in rows and _pct_mismatch(
        rows[d]["deliv_qty"], rows[d]["deliv_pct"], engine[d]["volume"] if d in engine else None)
        or (d in rows and rows[d].get("delivery_status") == "pct_mismatch")}
        q_dates = {r["trade_date"] for r in c.execute(
            "SELECT trade_date FROM quarantine WHERE field_group='delivery' AND status='active' "
            "AND trade_date BETWEEN ? AND ?", (lo, trade_date))}

    # Delivery-only checks
    integrity = sorted(set(deliv_conf_dates) | {d for d in span if d in q_dates} | pct_dates)
    res["delivery"]["integrity_sessions"] = integrity
    if trade_date in rows:
        mv = measured["volume"] if measured["volume"] == measured["volume"] else None
        dreason = _gate_delivery_reason(rows[trade_date], mv)
        if dreason:
            dlo.append(dreason)
    if integrity:
        dlo.append("delivery integrity withheld [delivery_integrity_withheld]: quarantined or conflicting "
                   f"session(s) {', '.join(integrity)}; ratio withheld, ordinary coverage not computed")
    else:
        required = math.ceil(ORDINARY_COVERAGE * window_sessions)
        usable = 0
        for d in window:
            r = rows.get(d)
            if r is None:
                continue
            vol = engine[d]["volume"] if d in engine else None
            if _gate_delivery_reason(r, vol) is None:
                usable += 1
        res["delivery"]["usable"] = usable
        res["delivery"]["required_usable"] = required
        if usable < required:
            dlo.append(f"delivery_baseline_insufficient: {usable} usable of {required} required")

    res["price_volume"]["allowed"] = not (shared or pvo)
    res["delivery"]["allowed"] = not (shared or dlo)
    res["price_volume"]["reasons"] = shared + pvo
    res["delivery"]["reasons"] = shared + dlo
    return res

def daily_ratio_allowed(db_path, symbol, trade_date, window_sessions, measure="price_volume", require_series=None):
    """Compatibility wrapper over gate_daily. Returns (allowed, reason)."""
    if measure not in ("price_volume", "delivery"):
        raise ValueError(measure)
    res = gate_daily(db_path, symbol, trade_date, window_sessions, require_series)[measure]
    if res["allowed"]:
        return True, "ok"
    return False, "; ".join(res["reasons"]) or "withheld"

def _reader_wording(status, internal_reason):
    """Fixed reader-facing wording (design section 2.7). Internal reasons stay in the gate, not on the page."""
    if status == "placeholder":
        return "Delivery was not reported in the source for this session."
    if status == "partial_placeholder":
        return "Delivery is incomplete in the source for this session."
    if status == "pct_mismatch" or "percentage" in (internal_reason or ""):
        return "Delivery percentage does not match the reported quantity and is not shown pending reconciliation."
    if status and str(status).startswith("invalid"):
        return "Delivery is invalid in the source for this session and is not shown."
    if status == "ok":
        return "Delivery values are invalid in the source for this session and are not shown."
    if status is not None:
        return "Delivery status is unrecognised for this session; Delivery is not shown."
    return "Delivery status is not recorded for this session; Delivery is not shown."


def delivery_visible(db_path, symbol, trade_date):
    """Display of ONE Delivery observation. Independent of OHLC validity: a price defect does not hide a valid
    Delivery pair. Hidden for quarantine, open Delivery/volume/series conflicts, unknown series, or any failing
    Delivery field. Rolling use is decided by gate_daily, not here."""
    with _conn(db_path) as c:
        if c.execute("SELECT 1 FROM quarantine WHERE trade_date=? AND field_group='delivery' AND status='active'",
                     (trade_date,)).fetchone():
            return None, "Delivery data is unavailable for this session pending reconciliation."
        bar = c.execute("SELECT * FROM bars WHERE symbol=? AND date=?", (symbol, trade_date)).fetchone()
        if bar is None:
            return None, "No stored bar for this session."
        if _open_conflicts(c, symbol, [trade_date],
                           fields=(SERIES_FIELD, "volume", "deliv_qty", "deliv_pct", "delivery_status")):
            return None, "Delivery is under review: source records disagree."
        if bar["series"] is None:
            return None, "Delivery is not interpretable: series unknown for this session."
        reason = _gate_delivery_reason(dict(bar), bar["volume"])
        if reason:
            return None, _reader_wording(dict(bar)["delivery_status"], reason)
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


# ---------- weekly gate (EQ primary path) ----------

def _interruptions_overlapping(db_path, symbol, lo, hi):
    """Interruptions (open or closed in the evidence) whose span [start, first_eq_after) overlaps [lo, hi]."""
    with _conn(db_path) as c:
        rows = [dict(r) for r in c.execute(
            "SELECT * FROM series_interruptions WHERE symbol=? AND status IN ('open','closed')", (symbol,))]
    out = []
    for it in rows:
        end = it["first_eq_after"]
        if it["first_non_eq_session"] <= hi and (end is None or end > lo):
            out.append(it)
    return out


def gate_weekly(db_path, symbol, week_date, require_series=None):
    """Weekly verdict for the week containing `week_date`, on the primary EQ path. Allowed only when:
      - the weekly candle is complete (not in progress, data complete);
      - no observed interruption overlaps the week (a resumption week is a mixed week and is withheld);
      - a weekly baseline is established (week_baseline_start is set) from complete post-return weeks;
      - no observed interruption overlaps the baseline window.
    The metric engine already restarts its baseline at a resumption (EQ segment); these checks make the restart
    explicit at the gate, with a reason for every withholding. Returns a dict with 'allowed' and 'reasons'."""
    if require_series is None and DEFAULT_PRIMARY_SCOPE == "EQ":
        require_series = "EQ"
    _require_schema(db_path)
    res = {"week_date": week_date, "allowed": False, "reasons": [], "baseline": None}
    reasons = res["reasons"]
    try:
        wk = M.compute_layer1(symbol, week_date, db=db_path, primary_scope="EQ")["weekly"]
    except ValueError:
        reasons.append("withheld: no primary EQ session on or before the week date")
        return res
    res["week_status"] = wk.get("week_status")
    if wk.get("week_partial"):
        reasons.append(f"withheld: week in progress ({wk.get('week_status')}), not a complete weekly candle")
    if wk.get("week_data_complete") is False:
        reasons.append("withheld: weekly data incomplete")
    wk_start = wk.get("week_start") or wk.get("prior_week_start")
    week_mon = (dt.date.fromisoformat(week_date) - dt.timedelta(days=dt.date.fromisoformat(week_date).weekday())).isoformat()
    week_fri = (dt.date.fromisoformat(week_mon) + dt.timedelta(days=4)).isoformat()
    # Only include sessions at or before the requested reading date.
    for it in _interruptions_overlapping(db_path, symbol, week_mon, min(week_fri, week_date)):
        reasons.append(f"withheld: observed {it['cause']} interruption from {it['first_non_eq_session']} "
                       f"overlaps this week (mixed-series week)")
    bs, be = wk.get("week_baseline_start"), wk.get("week_baseline_end")
    res["baseline"] = (bs, be)
    if bs is None:
        reasons.append("withheld: weekly baseline not established (insufficient complete post-return weeks)")
    elif be is not None:
        for it in _interruptions_overlapping(db_path, symbol, bs, be):
            reasons.append(f"withheld: baseline overlaps observed {it['cause']} interruption from "
                           f"{it['first_non_eq_session']}")
    res["allowed"] = not reasons
    return res


def story_layer1(db_path, symbol, trade_date):
    """One EQ story input: deterministic metrics plus a unified availability contract."""
    with _conn(db_path) as c:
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
    metrics = M.compute_layer1(symbol, trade_date, db=db_path, primary_scope="EQ")
    d, w = metrics["daily"], metrics["weekly"]
    daily = gate_daily(db_path, symbol, trade_date, 20, require_series="EQ")
    weekly = gate_weekly(db_path, symbol, trade_date, require_series="EQ")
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
    delivery_value, delivery_reason = delivery_visible(db_path, symbol, trade_date)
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
