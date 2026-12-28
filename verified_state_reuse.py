"""Experimental, opt-in lifecycle cache. The source is always opened read-only.

The sidecar is a local performance cache, not an authority or audit journal.
Only use a trusted sidecar. No application route uses this module by default.
"""
from contextlib import closing
from pathlib import Path
from time import perf_counter
import hashlib
import importlib
import json
import sqlite3
import sys

import numpy as np
import pandas as pd
import state_engine as engine

FORMAT = "mp02a-v1"
# These are the tables read by the frozen replay and Layer 1 implementation.
# Include complete rows for conservative invalidation. Global tables are
# deliberately not restricted to the cutoff.
SCOPED = ("bars", "series_transitions", "series_interruptions",
          "conflicts", "surveillance", "events")
GLOBAL = ("holidays", "quarantine", "index_bars")
MODULES = ("state_engine", "metrics_v2", "db_connections", "milestone1",
           "instrument_identity", "canonical_vwap", "source_provenance")


def encode(value):
    def default(x):
        if isinstance(x, bytes):
            return {"__sqlite_blob_hex__": x.hex()}
        raise TypeError(f"Unsupported value: {type(x).__name__}")
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False, default=default).encode()


def code_identity():
    hashes = {}
    for name in MODULES:
        module = importlib.import_module(name)
        hashes[name] = hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest()
    hashes["cache"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    return {"files": hashes, "python": sys.version, "sqlite": sqlite3.sqlite_version,
            "numpy": np.__version__, "pandas": pd.__version__,
            "rules": engine.RULES}


def fingerprint(c, symbol, cutoff):
    """Must run inside the same read transaction as replay and verification."""
    if not c.in_transaction:
        raise ValueError("An open source snapshot is required")
    h = hashlib.sha256()

    def feed(value):
        b = encode(value)
        h.update(len(b).to_bytes(8, "big"))
        h.update(b)

    feed([FORMAT, symbol, cutoff, "EQ", code_identity()])
    schema = [tuple(r) for r in c.execute(
        "SELECT type,name,tbl_name,sql FROM sqlite_master "
        "WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name")]
    feed(schema)
    tables = {r[1] for r in schema if r[0] == "table"}
    for table in SCOPED + GLOBAL:
        feed([table, table in tables])
        if table not in tables:
            continue
        # Table names come only from the fixed constants above.
        if table == "bars":
            rows = c.execute('SELECT * FROM bars WHERE symbol=? AND date<=?', (symbol, cutoff))
        elif table in SCOPED:
            rows = c.execute(f'SELECT * FROM "{table}" WHERE symbol=?', (symbol,))
        else:
            rows = c.execute(f'SELECT * FROM "{table}"')
        # Stable multiset hash, independent of SQLite query order.
        hashes = sorted(hashlib.sha256(encode(tuple(row))).digest() for row in rows)
        feed(len(hashes))
        for digest in hashes:
            h.update(digest)
    return h.hexdigest()


def _checksum(key, payload):
    return hashlib.sha256(encode([FORMAT, key, payload])).hexdigest()


def get_state_on(c, cache_path, symbol, cutoff):
    """Reuse state within the caller's existing SQLite read snapshot.

    The caller owns the connection and transaction. The sidecar must be a
    separate file. The reader opens the source in read-only mode.
    """
    if not c.in_transaction:
        raise ValueError("An open source snapshot is required")
    databases = {r[1]: r[2] for r in c.execute("PRAGMA database_list")}
    if not databases.get("main"):
        raise ValueError("A file-backed source database is required")
    source = Path(databases["main"]).resolve(strict=True)
    cache = Path(cache_path).resolve()
    if source == cache or (cache.exists() and source.samefile(cache)):
        raise ValueError("Source and cache must be different files")
    start = perf_counter()
    timings = {}
    key = fingerprint(c, symbol, cutoff)
    timings["fingerprint"] = perf_counter() - start
    with closing(sqlite3.connect(cache)) as side:
        existing = {r[0] for r in side.execute(
            "SELECT name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")}
        if existing and existing != {"verified_state_cache"}:
            raise ValueError("Cache must be a dedicated MP-02A sidecar database")
        side.execute("""CREATE TABLE IF NOT EXISTS verified_state_cache (
            key TEXT PRIMARY KEY, payload TEXT NOT NULL, checksum TEXT NOT NULL)""")
        row = side.execute("SELECT payload,checksum FROM verified_state_cache WHERE key=?",
                           (key,)).fetchone()
        payload = None
        if row and _checksum(key, row[0]) == row[1]:
            try:
                value = json.loads(row[0])
                if (isinstance(value, list) and len(value) == 2
                        and isinstance(value[0], dict) and isinstance(value[1], list)
                        and value[0].get("symbol") == symbol
                        and value[0].get("as_of") == cutoff):
                    payload = value
            except (ValueError, TypeError):
                pass
        hit = payload is not None
        t = perf_counter()
        if hit:
            state, events = payload
        else:
            state, events = engine.replay(c, symbol, cutoff, primary_scope="EQ")
        timings["replay_or_load"] = perf_counter() - t
        t = perf_counter()
        engine.verify_active_replay(c, symbol, cutoff, events)
        timings["audit_check"] = perf_counter() - t
        if not hit:
            raw = encode([state, events]).decode()
            with side:
                side.execute("INSERT OR REPLACE INTO verified_state_cache VALUES (?,?,?)",
                             (key, raw, _checksum(key, raw)))
    timings["total"] = perf_counter() - start
    return state, events, hit, timings


def get_state(source_path, cache_path, symbol, cutoff):
    """Standalone read-only source wrapper for the experiment and benchmark."""
    source = Path(source_path).resolve(strict=True)
    start = perf_counter()
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as c:
        c.row_factory = sqlite3.Row
        c.execute("BEGIN")
        state, events, hit, timings = get_state_on(c, cache_path, symbol, cutoff)
        c.rollback()
    timings["total"] = perf_counter() - start
    return state, events, hit, timings
