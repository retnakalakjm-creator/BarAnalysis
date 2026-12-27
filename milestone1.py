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
import io
import zipfile
from decimal import Decimal, InvalidOperation
from pathlib import Path
import datetime as dt
import hashlib
import math
from db_connections import managed_connection
import sqlite3

import metrics_v2 as M
from instrument_identity import migrate_identity, resolve
from canonical_vwap import migrate_vwap, map_vwap, reconcile_vwap
from source_provenance import migrate_provenance, register_run, register_row, link_row, atomic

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
    migrate_identity(db_path)
    migrate_vwap(db_path)
    migrate_provenance(db_path)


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


PARSER_VERSION = "COMBINED_HISTORICAL_V1"


def _audit_exists(c, table, sym, day, field, value, source_id):
    """Same source bytes and record number must not duplicate an audit event."""
    if table == "conflicts":
        col = "competing_source_row_id"
        predicate, args = "a.new_value IS ?", (value,)
    elif table == "enrichment_log":
        col = "source_row_id"
        predicate, args = "a.new_value IS ?", (value,)
    else:
        raise ValueError(table)
    return c.execute(f"""
        SELECT 1 FROM {table} a
        JOIN source_row_evidence old ON old.source_row_id=a.{col}
        JOIN ingest_runs ro ON ro.run_id=old.run_id
        JOIN source_row_evidence cur ON cur.source_row_id=?
        JOIN ingest_runs rc ON rc.run_id=cur.run_id
        WHERE a.symbol=? AND a.date=? AND a.field=? AND {predicate}
          AND ro.file_sha256=rc.file_sha256 AND old.row_number=cur.row_number
          AND old.row_sha256=cur.row_sha256
        LIMIT 1
    """, (source_id, sym, day, field, *args)).fetchone() is not None


def _enrich(c, sym, day, field, value, run, source_id, old=None):
    value = None if value is None else str(value)
    if _audit_exists(c, "enrichment_log", sym, day, field, value, source_id):
        return
    cur = c.execute("""INSERT INTO enrichment_log
        (symbol,date,field,old_value,new_value,run_id,applied_at)
        VALUES (?,?,?,?,?,?,?)""", (sym,day,field,old,value,run,_now()))
    link_row(c, "enrichment_log", cur.lastrowid, source_id)


def _conflict(c, sym, day, field, stored, incoming, old_run, run, old_source, source_id):
    incoming = None if incoming is None else str(incoming)
    if _audit_exists(c, "conflicts", sym, day, field, incoming, source_id):
        return False
    cur = c.execute("""INSERT INTO conflicts
        (symbol,date,field,stored_value,new_value,stored_run_id,new_run_id,status)
        VALUES (?,?,?,?,?,?,?,'open')""",
        (sym,day,field,None if stored is None else str(stored),incoming,old_run,run))
    if old_source is not None:
        link_row(c, "conflicts", cur.lastrowid, old_source, side="original")
    link_row(c, "conflicts", cur.lastrowid, source_id, side="competing")
    return True


def _field_origin(c, ex, field, value):
    """Locate the source that supplied an enriched field, when recorded."""
    row = c.execute("""SELECT e.run_id,e.source_row_id FROM enrichment_log e
        WHERE e.symbol=? AND e.date=? AND e.field=? AND e.new_value=?
          AND e.source_row_id IS NOT NULL
        ORDER BY e.enrichment_id DESC LIMIT 1""",
        (ex["symbol"],ex["date"],field,str(value))).fetchone()
    return (row[0],row[1]) if row else (ex["run_id"],ex["source_row_id"])


def _apply_identity(c, sym, day, ser, direct, run, source_id):
    ex = c.execute("SELECT * FROM bars WHERE symbol=? AND date=?", (sym,day)).fetchone()
    status, isin, alias = resolve(c, sym, ser, day, direct or ex["isin"])
    # An established ISIN is never replaced by a later source.
    if ex["isin"] is not None and isin is not None and ex["isin"] != isin:
        status, isin, alias = "conflict", None, None
    if status == "conflict":
        _, expected, _ = resolve(c, sym, ser, day)
        if ex["isin"] is not None:
            old_run, old_source = _field_origin(c,ex,"isin",ex["isin"])
            stored, competing = ex["isin"], direct if direct != ex["isin"] else expected
        else:
            # The verified alias is reference evidence, not a source CSV row.
            old_run, old_source = None, None
            stored, competing = expected, direct
        _conflict(c, sym, day, "isin", stored, competing,
                  old_run, run, old_source, source_id)
    if c.execute("SELECT 1 FROM conflicts WHERE symbol=? AND date=? AND field='isin' AND status='open'",
                 (sym,day)).fetchone():
        status, isin, alias = "conflict", None, None
    if isin is not None and ex["isin"] is None:
        src = f"verified_alias:{alias}" if status == "verified" else "source_file"
        c.execute("UPDATE bars SET isin=?,isin_source=? WHERE symbol=? AND date=?", (isin,src,sym,day))
        _enrich(c,sym,day,"isin",isin,run,source_id)
    # Do not downgrade an established verified mapping on an uninformative row.
    if status == "unresolved" and ex["identity_status"] in ("verified","source_reported"):
        return
    c.execute("UPDATE bars SET identity_status=?,identity_alias_id=? WHERE symbol=? AND date=?",
              (status,alias,sym,day))


def _apply_vwap(c, sym, day, incoming, run, source_id):
    ex = c.execute("SELECT * FROM bars WHERE symbol=? AND date=?", (sym,day)).fetchone()
    previous = (ex["vwap"],ex["vwap_method"],ex["vwap_status"])
    result = reconcile_vwap(previous, incoming)
    if result[2] == "CONFLICT" and previous[2] != "CONFLICT" and incoming[2] == "VALID":
        old_run, old_source = _field_origin(c,ex,"vwap",previous[0])
        _conflict(c,sym,day,"vwap",previous[0],incoming[0],old_run,run,
                  old_source,source_id)
    if result != previous:
        c.execute("UPDATE bars SET vwap=?,vwap_method=?,vwap_status=? WHERE symbol=? AND date=?",
                  (*result,sym,day))
        _enrich(c,sym,day,"vwap" if result[2] == "VALID" else "vwap_status",
                result[0] if result[2] == "VALID" else result[2],run,source_id)


UDIFF_PARSER_VERSION = "UDIFF_CM_V1"


def ingest_file(db_path, csv_path, run_label, primary_scope=None):
    """Import a COMBINED historical file atomically. Borrowed connections stay caller-owned."""
    return _ingest_source(db_path, csv_path, run_label, primary_scope, "COMBINED")


def ingest_udiff_cm(db_path, source_path, run_label, primary_scope=None):
    """Import a final CM UDiFF CSV or single-CSV ZIP. Delivery is not supplied."""
    return _ingest_source(db_path, source_path, run_label, primary_scope, "UDIFF_CM")


def _source_csv_bytes(data, path, product):
    if product == "UDIFF_CM" and path.suffix.lower() == ".zip":
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            members = [i for i in archive.infolist() if not i.is_dir()]
            if len(members) != 1 or not members[0].filename.lower().endswith(".csv"):
                raise ValueError("UDiFF ZIP must contain exactly one CSV")
            return archive.read(members[0])
    return data


def _udiff_record(native, number):
    """Map only CM fields. Reject unusable core observations before any write."""
    if native["Sgmt"] != "CM":
        raise ValueError(f"non-CM UDiFF record {number}")
    try:
        day = dt.date.fromisoformat(native["TradDt"])
        if day.isoformat() != native["TradDt"]:
            raise ValueError("non-canonical trading date")
        for key in ("PrvsClsgPric", "OpnPric", "HghPric", "LwPric", "ClsPric", "TtlTradgVol"):
            v = Decimal(native[key])
            if not v.is_finite() or v <= 0 or not math.isfinite(float(v)):
                raise ValueError("invalid " + key)
            if key == "TtlTradgVol" and v != v.to_integral_value():
                raise ValueError("fractional volume")
    except (ValueError, InvalidOperation, OverflowError) as exc:
        raise ValueError(f"invalid UDiFF core fields at record {number}: {exc}") from exc
    return {
        "SYMBOL": native["TckrSymb"], "SERIES": native["SctySrs"],
        "DATE1": day.strftime("%d-%b-%Y"), "ISIN": native["ISIN"],
        "PREV_CLOSE": native["PrvsClsgPric"], "OPEN_PRICE": native["OpnPric"],
        "HIGH_PRICE": native["HghPric"], "LOW_PRICE": native["LwPric"],
        "CLOSE_PRICE": native["ClsPric"], "TTL_TRD_QNTY": native["TtlTradgVol"],
    }


def _ingest_source(db_path, csv_path, run_label, primary_scope, product):
    scope = primary_scope or DEFAULT_PRIMARY_SCOPE
    if scope not in PRIMARY_SCOPES:
        raise ValueError(scope)
    borrowed = isinstance(db_path, sqlite3.Connection)
    if borrowed and not db_path.in_transaction:
        raise RuntimeError("borrowed ingestion connection requires an active transaction")
    path = Path(csv_path)
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    payload = _source_csv_bytes(data, path, product)
    reader = csv.reader(io.StringIO(payload.decode("utf-8-sig"), newline=""))
    try:
        raw_header = next(reader)
    except StopIteration:
        raise ValueError("empty historical CSV") from None
    header = [h.strip() for h in raw_header]
    if product == "COMBINED":
        required = {"SYMBOL","SERIES","DATE1","PREV_CLOSE","OPEN_PRICE","HIGH_PRICE","LOW_PRICE",
                    "CLOSE_PRICE","AVG_PRICE","TTL_TRD_QNTY","DELIV_QTY","DELIV_PER"}
        parser = PARSER_VERSION
    else:
        required = {"TckrSymb","SctySrs","TradDt","ISIN","PrvsClsgPric","OpnPric","HghPric",
                    "LwPric","ClsPric","TtlTradgVol","TtlTrfVal","Sgmt"}
        parser = UDIFF_PARSER_VERSION
    if len(set(header)) != len(header) or not required <= set(header):
        raise ValueError("invalid historical CSV header")
    rows = list(reader)
    for number, row in enumerate(rows, 2):
        if len(row) != len(header):
            raise ValueError(f"malformed CSV record {number}: expected {len(header)} fields, got {len(row)}")
    ix = {h:i for i,h in enumerate(header)}
    if product == "UDIFF_CM":
        seen = set()
        for number, row in enumerate(rows, 2):
            key = tuple(row[ix[k]].strip() for k in ("TradDt", "TckrSymb", "SctySrs"))
            if key in seen:
                raise ValueError(f"duplicate UDiFF observation at record {number}: {key}")
            seen.add(key)
    counts = dict(non_eq_observations=0, inserted=0, corroborated=0, enriched=0,
                  enrichment_withheld=0, conflicts=0, placeholders=0, invalid_delivery=0, rows=0)
    with _conn(db_path) as c:
        if not c.in_transaction:
            c.execute("BEGIN IMMEDIATE")
        # The savepoint also rolls back a failed operation when a caller catches
        # the exception inside its own transaction.
        with atomic(c):
            already = c.execute("SELECT 1 FROM ingest_runs WHERE run_id=?", (run_label,)).fetchone()
            register_run(c, run_label, path.name, digest, len(rows), product, parser + ":" + scope)
            if already:
                n = c.execute("SELECT count(*) FROM source_row_evidence WHERE run_id=?", (run_label,)).fetchone()[0]
                if n != len(rows):
                    raise ValueError("incomplete prior import evidence")
                counts["rows"] = n
                return counts
            for number, row in enumerate(rows, 2):
                counts["rows"] += 1
                source_id = register_row(c,run_label,number,raw_header,row)
                native = {h:row[i].strip() for h,i in ix.items()}
                record = native if product == "COMBINED" else _udiff_record(native, number)
                sym, ser = record["SYMBOL"], record["SERIES"].upper()
                if not sym or not ser:
                    raise ValueError(f"missing symbol or series at CSV record {number}")
                d = _date(record["DATE1"])
                if scope == "EQ" and ser != "EQ":
                    fingerprint = hashlib.sha256(",".join(row).encode("utf-8")).hexdigest()
                    cur = c.execute("""INSERT OR IGNORE INTO non_eq_observations
                        (symbol,date,series,run_id,row_sha256) VALUES (?,?,?,?,?)""",
                        (sym,d,ser,run_label,fingerprint))
                    if cur.rowcount:
                        link_row(c,"non_eq_observations",cur.lastrowid,source_id)
                    counts["non_eq_observations"] += 1
                    continue
                new = {k:_num(record[v])[0] for k,v in (
                    ("prev_close","PREV_CLOSE"),("open","OPEN_PRICE"),("high","HIGH_PRICE"),
                    ("low","LOW_PRICE"),("close","CLOSE_PRICE"),("volume","TTL_TRD_QNTY"))}
                if product == "COMBINED":
                    dq_raw, dp_raw = record["DELIV_QTY"],record["DELIV_PER"]
                    dq, ds = _num(dq_raw)
                    dp, ps = _num(dp_raw)
                    status = _delivery_class(dq,ds,dp,ps,new["volume"])
                    if status in ("placeholder","partial_placeholder"):
                        counts["placeholders"] += 1
                    if status.startswith("invalid"):
                        counts["invalid_delivery"] += 1
                    if status not in ("ok","pct_mismatch"):
                        dq, dp = None, None
                else:
                    # UDiFF has no delivery fields. Leave any existing delivery untouched.
                    dq_raw = dp_raw = dq = dp = status = None
                new.update(deliv_qty=dq,deliv_pct=dp,series=ser)
                vwap = map_vwap(native, product)
                direct = record.get("ISIN") or None
                ex = c.execute("SELECT * FROM bars WHERE symbol=? AND date=?", (sym,d)).fetchone()
                if ex is None:
                    c.execute("""INSERT INTO bars(symbol,date,prev_close,open,high,low,close,volume,
                        deliv_qty,deliv_pct,series,series_source,delivery_status,run_id,
                        deliv_qty_token,deliv_pct_token,vwap,vwap_method,vwap_status)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,'source_file',?,?,?,?,?,?,?)""",
                        (sym,d,new["prev_close"],new["open"],new["high"],new["low"],new["close"],
                         new["volume"],dq,dp,ser,status,run_label,dq_raw,dp_raw,*vwap))
                    link_row(c,"bars",(sym,d),source_id)
                    _apply_identity(c,sym,d,ser,direct,run_label,source_id)
                    counts["inserted"] += 1
                    continue
                differs = []
                for fld in PRICE_VOLUME_FIELDS:
                    old, val = ex[fld],new[fld]
                    if old is not None and val is not None and abs(old-val)>1e-9:
                        differs.append((fld,old,val))
                matches = (ex["series"] in (None, ser) and
                           all(ex[k] is not None and new[k] is not None for k in ("close","volume")) and not differs)
                dl_differs = []
                for fld, tok in ((("deliv_qty",dq_raw),("deliv_pct",dp_raw)) if product == "COMBINED" else ()):
                    old, val = ex[fld],new[fld]
                    if old is not None and val is not None and abs(old-val)>1e-9:
                        dl_differs.append((fld,old,val))
                    elif old is not None and val is None:
                        dl_differs.append((fld,old,tok or status))
                if product == "COMBINED" and ex["delivery_status"] is not None and ex["delivery_status"] != status:
                    dl_differs.append(("delivery_status",ex["delivery_status"],status))
                # Delivery depends on the dated series and traded volume.
                # A separate OHLC disagreement must not erase the combined
                # source's Delivery evidence before an MTO comparison.
                delivery_only = (product == "COMBINED" and not matches
                    and ex["series"] == ser and ex["volume"] is not None
                    and ex["volume"] == new["volume"] and status == "ok" and not dl_differs
                    and ex["delivery_status"] in (None,"ok","placeholder","partial_placeholder")
                    and not c.execute("""SELECT 1 FROM conflicts WHERE symbol=? AND date=?
                        AND status='open' AND field IN ('series','volume','deliv_qty','deliv_pct','delivery_status')""",
                        (sym,d)).fetchone()
                    and not c.execute("""SELECT 1 FROM quarantine WHERE trade_date=?
                        AND field_group='delivery' AND status='active'""",(d,)).fetchone())
                if matches:
                    fills = [(fld,new[fld]) for fld in ("series",*DELIVERY_FIELDS)
                             if ex[fld] is None and new[fld] is not None]
                    if status is not None and ex["delivery_status"] is None:
                        fills.append(("delivery_status",status))
                    if fills:
                        sets = ",".join(f"{fld}=?" for fld,_ in fills)
                        args = [val for _,val in fills]
                        if ex["series"] is None:
                            sets += ",series_source=?"
                            args.append("source_file")
                        c.execute(f"UPDATE bars SET {sets} WHERE symbol=? AND date=?", (*args,sym,d))
                        for fld,val in fills:
                            _enrich(c,sym,d,fld,val,run_label,source_id)
                        counts["enriched"] += 1
                    if product == "COMBINED" and ex["deliv_qty_token"] is None:
                        c.execute("UPDATE bars SET deliv_qty_token=?,deliv_pct_token=? WHERE symbol=? AND date=?",
                                  (dq_raw,dp_raw,sym,d))
                    _apply_identity(c,sym,d,ser,direct,run_label,source_id)
                elif delivery_only:
                    fills = [(fld,new[fld]) for fld in DELIVERY_FIELDS if ex[fld] is None]
                    if ex["delivery_status"] != "ok":
                        fills.append(("delivery_status","ok"))
                    if fills:
                        sets = ",".join(f"{fld}=?" for fld,_ in fills)
                        c.execute(f"UPDATE bars SET {sets},deliv_qty_token=?,deliv_pct_token=? WHERE symbol=? AND date=?",
                                  (*[val for _,val in fills],dq_raw,dp_raw,sym,d))
                        for fld,val in fills:
                            _enrich(c,sym,d,fld,val,run_label,source_id)
                        counts["enriched"] += 1
                elif ex["series"] is None or (product == "COMBINED" and (
                        ex["delivery_status"] is None or (ex["deliv_qty"] is None and dq is not None))):
                    _enrich(c,sym,d,"*","match not verified (core fields missing or price/volume differ)",
                            run_label,source_id,old="withheld")
                    counts["enrichment_withheld"] += 1
                if ex["series"] is not None and ex["series"] != ser:
                    differs.append(("series",ex["series"],ser))
                for fld, old, val in differs + dl_differs:
                    old_run, old_sid = _field_origin(c,ex,fld,old)
                    counts["conflicts"] += _conflict(c,sym,d,fld,old,val,old_run,run_label,
                                                       old_sid,source_id)
                # A disagreement in reported VWAP remains visible even when the
                # price/volume comparison fails. A new value fills only a match.
                if matches or (ex["series"] in (None, ser) and ex["vwap_status"] in ("VALID","CONFLICT") and vwap[2] == "VALID"):
                    _apply_vwap(c,sym,d,vwap,run_label,source_id)
                if not differs and not dl_differs and matches:
                    counts["corroborated"] += 1
            symbol_index = ix["SYMBOL" if product == "COMBINED" else "TckrSymb"]
            for sym in sorted({r[symbol_index].strip() for r in rows}):
                derive_transitions(c,sym)
                if scope == "EQ":
                    _refresh_interruptions(c,sym)
    return counts


# ---------- calendar ----------





# ---------- calendar ----------

MTO_PARSER_VERSION = "MTO_DELIVERY_V1"
_MTO_MONTHS = {name: i for i, name in enumerate(
    ("JAN","FEB","MAR","APR","MAY","JUN","JUL","AUG","SEP","OCT","NOV","DEC"), 1)}


def _mto_parse(data):
    """Validate the complete source before writing. Keep original CSV tokens."""
    import re
    from source_provenance import MTO_HEADER
    try:
        records = list(csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True))
        if len(records) < 4 or records[0] != ["Security Wise Delivery Position - Compulsory Rolling Settlement"]:
            raise ValueError("invalid MTO title")
        control = records[1]
        if (len(control) != 5 or control[:2] != ["10","MTO"] or
            not re.fullmatch(r"[0-9]{8}", control[2]) or
            not re.fullmatch(r"[0-9]+", control[3]) or
            not re.fullmatch(r"[0-9]+", control[4])):
            raise ValueError("invalid MTO control record")
        day = dt.datetime.strptime(control[2], "%d%m%Y").date()
        match = re.fullmatch(r"Trade Date <([0-9]{2})-([A-Z]{3})-([0-9]{4})>,Settlement Type <N>",
                             ",".join(records[2]))
        if not match or dt.date(int(match[3]), _MTO_MONTHS.get(match[2], 0), int(match[1])) != day:
            raise ValueError("MTO trade date or settlement mismatch")
        if tuple(records[3]) != MTO_HEADER:
            raise ValueError("invalid MTO header")
        rows = records[4:]
        if int(control[4]) != len(rows):
            raise ValueError("MTO declared record count mismatch")
        seen = set()
        parsed = []
        for number, row in enumerate(rows, 5):
            if len(row) != 7 or row[0] != "20" or row[1] != str(number-4):
                raise ValueError(f"invalid MTO record or serial at line {number}")
            sym, series = row[2].strip(), row[3].strip()
            if not sym or not series or (sym,series) in seen:
                raise ValueError(f"missing or duplicate MTO identity at line {number}")
            seen.add((sym,series))
            if not all(re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", x) for x in row[4:]):
                raise ValueError(f"invalid MTO numeric token at line {number}")
            vol, qty, pct = map(Decimal, row[4:])
            if (vol <= 0 or vol != vol.to_integral_value() or qty != qty.to_integral_value()
                or qty > vol or pct > 100 or not all(math.isfinite(float(v)) for v in (vol,qty,pct))):
                raise ValueError(f"invalid MTO quantities at line {number}")
            parsed.append((number,row,sym,series,float(vol),float(qty),float(pct)))
        return day.isoformat(), records[3], parsed
    except (UnicodeError, csv.Error, InvalidOperation, OverflowError) as exc:
        raise ValueError("invalid MTO source") from exc


def ingest_mto(db_path, source_path, run_label, primary_scope=None):
    """Attach MTO Delivery to matching price bars. Never create price bars.

    Non-EQ and unmatched records remain available as source evidence. Existing
    values and active quarantines are preserved. Borrowed transactions stay owned
    by the caller.
    """
    return _ingest_mto(db_path, source_path, run_label, primary_scope, replay=False)


def reconcile_mto(db_path, source_path, run_label, primary_scope=None):
    """Re-evaluate a registered MTO source after price arrival.

    The original file must be supplied again. Its immutable run metadata and
    every stored source row are checked before any changes can be committed.
    Ordinary repeat ingestion remains a no-op.
    """
    return _ingest_mto(db_path, source_path, run_label, primary_scope, replay=True)


def _ingest_mto(db_path, source_path, run_label, primary_scope, *, replay):
    scope = primary_scope or DEFAULT_PRIMARY_SCOPE
    if scope not in PRIMARY_SCOPES:
        raise ValueError(scope)
    if isinstance(db_path, sqlite3.Connection) and not db_path.in_transaction:
        raise RuntimeError("borrowed ingestion connection requires an active transaction")
    path = Path(source_path)
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    day, header, rows = _mto_parse(data)
    counts = dict(rows=len(rows), non_eq=0, unmatched=0, enriched=0, corroborated=0,
                  conflicts=0, invalid_delivery=0, quarantined=0)
    with _conn(db_path) as c:
        if not c.in_transaction:
            c.execute("BEGIN IMMEDIATE")
        with atomic(c):
            already = c.execute("SELECT 1 FROM ingest_runs WHERE run_id=?", (run_label,)).fetchone()
            if replay and not already:
                raise ValueError("MTO replay requires a registered run")
            register_run(c,run_label,path.name,digest,len(rows),"MTO",MTO_PARSER_VERSION+":"+scope)
            if already:
                n = c.execute("SELECT count(*) FROM source_row_evidence WHERE run_id=?", (run_label,)).fetchone()[0]
                if n != len(rows):
                    raise ValueError("incomplete prior import evidence")
                if not replay:
                    return counts
            quarantined = bool(c.execute("""SELECT 1 FROM quarantine WHERE trade_date=?
                AND field_group='delivery' AND status='active'""", (day,)).fetchone())
            for number, row, sym, series, vol, qty, pct in rows:
                sid = register_row(c,run_label,number,header,row)
                if series != "EQ":
                    counts["non_eq"] += 1
                    if scope == "EQ":
                        continue
                ex = c.execute("SELECT * FROM bars WHERE symbol=? AND date=?", (sym,day)).fetchone()
                if ex is None or ex["series"] != series:
                    counts["unmatched"] += 1
                    continue
                if quarantined:
                    counts["quarantined"] += 1
                    continue
                status = _delivery_class(qty,"numeric",pct,"numeric",vol)
                if ex["volume"] != vol:
                    old_run, old_sid = _field_origin(c,ex,"volume",ex["volume"])
                    counts["conflicts"] += _conflict(c,sym,day,"delivery_status",
                        f"traded_volume={ex['volume']}",f"traded_volume={vol}",
                        old_run,run_label,old_sid,sid)
                    continue
                if status != "ok":
                    counts["invalid_delivery"] += 1
                    if ex["delivery_status"] == "ok":
                        old_run, old_sid = _field_origin(c,ex,"delivery_status","ok")
                        counts["conflicts"] += _conflict(c,sym,day,"delivery_status","ok",
                            status,old_run,run_label,old_sid,sid)
                    continue
                differences = [(field,ex[field],value) for field,value in
                               (("deliv_qty",qty),("deliv_pct",pct))
                               if ex[field] is not None and abs(ex[field]-value)>1e-9]
                if differences:
                    for field, old, value in differences:
                        old_run, old_sid = _field_origin(c,ex,field,old)
                        counts["conflicts"] += _conflict(c,sym,day,field,old,value,
                                                         old_run,run_label,old_sid,sid)
                    continue
                # A previously open Delivery conflict cannot be cleared by another import.
                if c.execute("""SELECT 1 FROM conflicts WHERE symbol=? AND date=? AND status='open'
                    AND field IN ('deliv_qty','deliv_pct','delivery_status','volume','series')""",
                    (sym,day)).fetchone():
                    continue
                fills = [(field,value) for field,value in (("deliv_qty",qty),("deliv_pct",pct))
                         if ex[field] is None]
                if ex["delivery_status"] != "ok":
                    if ex["delivery_status"] not in (None,"placeholder","partial_placeholder"):
                        continue
                    fills.append(("delivery_status","ok"))
                if fills:
                    sets = ",".join(field+"=?" for field,_ in fills)
                    c.execute(f"UPDATE bars SET {sets},deliv_qty_token=?,deliv_pct_token=? WHERE symbol=? AND date=?",
                              (*[value for _,value in fills],row[5],row[6],sym,day))
                    for field,value in fills:
                        _enrich(c,sym,day,field,value,run_label,sid)
                    counts["enriched"] += 1
                else:
                    counts["corroborated"] += 1
    return counts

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
        if not isinstance(db_path, sqlite3.Connection):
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
        if not isinstance(db_path, sqlite3.Connection):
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
    return _gate_daily(db_path, symbol, trade_date, window_sessions, require_series,
                       story_eq=False)


def gate_story_daily(db_path, symbol, trade_date):
    """Gate 1 EQ-segment eligibility for canonical story publication only."""
    return _gate_daily(db_path, symbol, trade_date, 20, "EQ", story_eq=True)


def _story_interruptions_overlapping(db_path, symbol, lo, hi):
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


def gate_story_weekly(db_path, symbol, week_date, wk):
    """Gate 1 weekly publication verdict from the already-computed EQ candle."""
    _require_schema(db_path)
    res = {"week_date": week_date, "allowed": False, "reasons": [], "baseline": None}
    reasons = res["reasons"]
    res["week_status"] = wk.get("week_status")
    if wk.get("week_partial"):
        reasons.append(f"withheld: week in progress ({wk.get('week_status')}), not a complete weekly candle")
    if wk.get("week_data_complete") is False:
        reasons.append("withheld: weekly data incomplete")
    week_mon = (dt.date.fromisoformat(week_date) - dt.timedelta(days=dt.date.fromisoformat(week_date).weekday())).isoformat()
    week_fri = (dt.date.fromisoformat(week_mon) + dt.timedelta(days=4)).isoformat()
    # Only include sessions at or before the requested reading date.
    for it in _story_interruptions_overlapping(db_path, symbol, week_mon, min(week_fri, week_date)):
        reasons.append(f"withheld: observed {it['cause']} interruption from {it['first_non_eq_session']} "
                       f"overlaps this week (mixed-series week)")
    bs, be = wk.get("week_baseline_start"), wk.get("week_baseline_end")
    res["baseline"] = (bs, be)
    if bs is None:
        reasons.append("withheld: weekly baseline not established (insufficient complete post-return weeks)")
    elif be is not None:
        for it in _story_interruptions_overlapping(db_path, symbol, bs, be):
            reasons.append(f"withheld: baseline overlaps observed {it['cause']} interruption from "
                           f"{it['first_non_eq_session']}")
    res["allowed"] = not reasons
    return res


def _gate_daily(db_path, symbol, trade_date, window_sessions, require_series, *, story_eq):
    _require_schema(db_path)
    if require_series is None and DEFAULT_PRIMARY_SCOPE == "EQ":
        require_series = "EQ"    # primary path: EQ only. Pass require_series explicitly to override.
    holidays = _engine_holidays(db_path)
    shared, pvo, dlo, obs = [], [], [], []
    res = {"trade_date": trade_date, "observations": obs,
           "price_volume": {"allowed": False, "reasons": shared + pvo},
           "delivery": {"allowed": False, "reasons": shared + dlo, "integrity_sessions": [],
                        "usable": None, "required_usable": None}}
    try:
        df = (M.load_bars(symbol, trade_date, db_path, primary_scope="EQ")
              if story_eq else M.load_quality_observations(symbol, trade_date, db_path))
    except ValueError:
        shared.append("withheld: trade date has no primary EQ bar" if story_eq else "withheld: trade date has no stored bar")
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
        if story_eq:
            # Gate 1: non-EQ rows are absent from the primary series; unknowns
            # remain visible as unknown. Legacy quality-gate callers are unchanged.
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
