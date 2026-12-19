"""Experimental source-file knowledge journal and scratch reconstruction.

One canonical full source file per trade date; replace and retract are explicit.
This module is an isolated pilot, not the production ingestion path.
"""
import csv
import datetime as dt
import io
import json
import os
import sqlite3
import tempfile

import milestone1 as M


def _now():
    return dt.datetime.now(dt.timezone.utc)


def _stamp(value):
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError('knowledge time must have a timezone')
    return value.astimezone(dt.timezone.utc).isoformat(timespec='microseconds')


def initialize(path):
    with sqlite3.connect(path) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS journal_files(
            revision INTEGER PRIMARY KEY, trade_date TEXT NOT NULL, action TEXT NOT NULL,
            known_at TEXT NOT NULL, source TEXT NOT NULL, reason TEXT NOT NULL,
            previous_revision INTEGER, bytes BLOB,
            FOREIGN KEY(previous_revision) REFERENCES journal_files(revision));
        CREATE TABLE IF NOT EXISTS journal_rows(
            revision INTEGER NOT NULL, row_no INTEGER NOT NULL, symbol TEXT NOT NULL,
            series TEXT NOT NULL, raw_values TEXT NOT NULL,
            PRIMARY KEY(revision,row_no), FOREIGN KEY(revision) REFERENCES journal_files(revision));
        CREATE TABLE IF NOT EXISTS journal_seals(revision INTEGER PRIMARY KEY,
            FOREIGN KEY(revision) REFERENCES journal_files(revision));
        CREATE TRIGGER IF NOT EXISTS journal_validate_transition BEFORE INSERT ON journal_files
        WHEN NEW.previous_revision IS NOT (SELECT revision FROM journal_files
             WHERE trade_date=NEW.trade_date ORDER BY revision DESC LIMIT 1)
          OR NOT (
             (NEW.action='initial' AND NEW.previous_revision IS NULL) OR
             (NEW.action IN ('replace','retract') AND
              (SELECT action FROM journal_files WHERE revision=NEW.previous_revision) IN ('initial','replace','reinstate')) OR
             (NEW.action='reinstate' AND
              (SELECT action FROM journal_files WHERE revision=NEW.previous_revision)='retract'))
        BEGIN SELECT RAISE(ABORT,'invalid journal transition'); END;
        CREATE TRIGGER IF NOT EXISTS journal_rows_sealed BEFORE INSERT ON journal_rows
        WHEN EXISTS(SELECT 1 FROM journal_seals WHERE revision=NEW.revision)
        BEGIN SELECT RAISE(ABORT,'journal revision is sealed'); END;
        CREATE TRIGGER IF NOT EXISTS journal_seals_no_update BEFORE UPDATE ON journal_seals
        BEGIN SELECT RAISE(ABORT,'journal seals are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS journal_seals_no_delete BEFORE DELETE ON journal_seals
        BEGIN SELECT RAISE(ABORT,'journal seals are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS journal_seals_no_replace BEFORE INSERT ON journal_seals
        WHEN EXISTS(SELECT 1 FROM journal_seals WHERE revision=NEW.revision)
        BEGIN SELECT RAISE(ABORT,'journal seals are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS journal_files_no_replace BEFORE INSERT ON journal_files
        WHEN EXISTS(SELECT 1 FROM journal_files WHERE revision=NEW.revision)
        BEGIN SELECT RAISE(ABORT,'journal is append-only'); END;
        CREATE TRIGGER IF NOT EXISTS journal_rows_no_replace BEFORE INSERT ON journal_rows
        WHEN EXISTS(SELECT 1 FROM journal_rows WHERE revision=NEW.revision AND row_no=NEW.row_no)
        BEGIN SELECT RAISE(ABORT,'journal is append-only'); END;
        CREATE TRIGGER IF NOT EXISTS journal_files_no_update BEFORE UPDATE ON journal_files
        BEGIN SELECT RAISE(ABORT,'journal is append-only'); END;
        CREATE TRIGGER IF NOT EXISTS journal_files_no_delete BEFORE DELETE ON journal_files
        BEGIN SELECT RAISE(ABORT,'journal is append-only'); END;
        CREATE TRIGGER IF NOT EXISTS journal_rows_no_update BEFORE UPDATE ON journal_rows
        BEGIN SELECT RAISE(ABORT,'journal is append-only'); END;
        CREATE TRIGGER IF NOT EXISTS journal_rows_no_delete BEFORE DELETE ON journal_rows
        BEGIN SELECT RAISE(ABORT,'journal is append-only'); END;
        """)


def _parse_source(data, trade_date):
    rows = []
    if data is not None:
        reader = csv.DictReader(io.StringIO(data.decode('utf-8-sig'), newline=''))
        required = {'SYMBOL','SERIES','DATE1','PREV_CLOSE','OPEN_PRICE','HIGH_PRICE','LOW_PRICE',
                    'CLOSE_PRICE','TTL_TRD_QNTY','DELIV_QTY','DELIV_PER'}
        if not reader.fieldnames:
            raise ValueError('source has no header')
        reader.fieldnames = [h.strip() for h in reader.fieldnames]
        if len(set(reader.fieldnames)) != len(reader.fieldnames) or not required.issubset(reader.fieldnames):
            raise ValueError('source has duplicate or missing required columns')
        seen = set()
        for line, row in enumerate(reader, 2):
            if None in row or any(v is None for v in row.values()) or M._date(row['DATE1']) != trade_date:
                raise ValueError('invalid row or trade date')
            key = (row['SYMBOL'].strip(), row['SERIES'].strip().upper())
            if not all(key) or key in seen:
                raise ValueError('empty or duplicated source key')
            seen.add(key)
            rows.append((line, key[0], key[1], json.dumps(row, sort_keys=True, ensure_ascii=False)))
        if not rows:
            raise ValueError('source contains no observations')
    return rows


def append(path, trade_date, action, source, reason, data=None, linked_retraction_id=None):
    """Record the time of this operation, not the purported historical source time."""
    trade = dt.date.fromisoformat(trade_date)
    if action not in ('initial', 'replace', 'retract', 'reinstate') or not source.strip() or not reason.strip():
        raise ValueError('action, source and reason are required')
    if (action == 'retract') != (data is None):
        raise ValueError('source bytes required except for retract')
    if linked_retraction_id is not None and action != 'reinstate':
        raise ValueError('retraction link applies only to reinstatement')
    if data is not None:
        data = bytes(data)  # Freeze caller-owned buffers before validating or storing.
    rows = _parse_source(data, trade_date)
    with sqlite3.connect(path, isolation_level=None) as c:
        c.execute('PRAGMA foreign_keys=ON')
        c.execute('BEGIN IMMEDIATE')
        prev = c.execute('SELECT revision,action FROM journal_files WHERE trade_date=? ORDER BY revision DESC LIMIT 1',
                         (trade_date,)).fetchone()
        valid = ((action == 'initial' and not prev) or
                 (action in ('replace', 'retract') and prev and prev[1] != 'retract') or
                 (action == 'reinstate' and prev and prev[1] == 'retract'))
        if not valid:
            raise ValueError('action does not match source history')
        if action == 'reinstate' and linked_retraction_id is not None and linked_retraction_id != prev[0]:
            raise ValueError('retraction link must identify the current retraction for this trade date')
        now = _now()
        stamp = _stamp(now)
        nse_date = now.astimezone(dt.timezone(dt.timedelta(hours=5, minutes=30))).date()
        if nse_date < trade:
            raise ValueError('knowledge time precedes trade date in NSE local time')
        last = c.execute('SELECT known_at FROM journal_files ORDER BY revision DESC LIMIT 1').fetchone()
        if last and stamp <= last[0]:
            raise ValueError('knowledge clock did not advance')
        cur = c.execute('INSERT INTO journal_files(trade_date,action,known_at,source,reason,previous_revision,bytes) '
                        'VALUES (?,?,?,?,?,?,?)',
                        (trade_date, action, stamp, source, reason, prev[0] if prev else None, data))
        revision = cur.lastrowid
        c.executemany('INSERT INTO journal_rows VALUES (?,?,?,?,?)',
                      [(revision, *row) for row in rows])
        stored = c.execute('SELECT row_no,symbol,series,raw_values FROM journal_rows '
                           'WHERE revision=? ORDER BY row_no', (revision,)).fetchall()
        if stored != _parse_source(data, trade_date):
            raise ValueError('journal rows do not match source bytes')
        c.execute('INSERT INTO journal_seals VALUES (?)', (revision,))
        c.commit()
    return revision, stamp


def reconstruct(journal, db, effective_date, known_at):
    """Build a NEW scratch DB from complete file revisions known at cutoff.

    The caller supplies the evidence journal, not a mutable production database.
    No old data or calendar availability is inferred. Existing parser rules apply.
    """
    dt.date.fromisoformat(effective_date)
    cutoff = _stamp(dt.datetime.fromisoformat(known_at))
    if os.path.exists(db):
        raise ValueError('reconstruction target must not exist')
    with sqlite3.connect(journal) as c:
        files = c.execute("""SELECT f.revision,f.bytes,f.trade_date,f.known_at,f.source FROM journal_files f JOIN journal_seals s ON s.revision=f.revision
            WHERE f.trade_date<=? AND f.known_at<=?
            AND f.revision=(SELECT MAX(x.revision) FROM journal_files x
                            WHERE x.trade_date=f.trade_date AND x.known_at<=?
                            AND EXISTS(SELECT 1 FROM journal_seals z WHERE z.revision=x.revision))
            AND f.action!='retract' ORDER BY f.trade_date""", (effective_date,cutoff,cutoff)).fetchall()
        for rev, raw, trade_date, _, _ in files:
            actual = c.execute('SELECT row_no,symbol,series,raw_values FROM journal_rows '
                               'WHERE revision=? ORDER BY row_no', (rev,)).fetchall()
            if actual != _parse_source(raw, trade_date):
                raise ValueError('journal rows do not match source bytes')
    parent = os.path.dirname(os.path.abspath(db))
    fd, scratch = tempfile.mkstemp(prefix='.baranalysis-', suffix='.db', dir=parent)
    os.close(fd)
    try:
        with sqlite3.connect(scratch) as c:
            c.executescript("""CREATE TABLE bars(symbol TEXT,date TEXT,prev_close REAL,open REAL,high REAL,
            low REAL,close REAL,volume REAL,deliv_qty REAL,deliv_pct REAL,PRIMARY KEY(symbol,date));
            CREATE TABLE holidays(date TEXT PRIMARY KEY);
            CREATE TABLE reconstruction_sources(run_id TEXT PRIMARY KEY, revision INTEGER NOT NULL,
                trade_date TEXT NOT NULL, known_at TEXT NOT NULL, source TEXT NOT NULL);""")
        M.migrate_schema(scratch)
        with tempfile.TemporaryDirectory() as tmp:
            for rev, raw, trade_date, recorded_at, source in files:
                path = os.path.join(tmp, f'{rev}.csv')
                with open(path, 'wb') as f:
                    f.write(raw)
                M.ingest_file(scratch, path, f'journal-{rev}', primary_scope='EQ')
                with sqlite3.connect(scratch) as c:
                    c.execute('UPDATE ingest_runs SET imported_at=? WHERE run_id=?',
                              (recorded_at, f'journal-{rev}'))
                    c.execute('INSERT INTO reconstruction_sources VALUES (?,?,?,?,?)',
                              (f'journal-{rev}', rev, trade_date, recorded_at, source))
        # Hard-link in the same directory prevents replacing an existing target.
        os.link(scratch, db)
    finally:
        os.unlink(scratch)
    return [r[0] for r in files]
