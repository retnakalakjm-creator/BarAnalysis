"""Experimental version-partitioned event snapshots in a separate SQLite store."""
import json
import hashlib
import sqlite3


def initialize(db):
    with sqlite3.connect(db) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS version_runs(
            run_id INTEGER PRIMARY KEY, symbol TEXT NOT NULL, rules_version TEXT NOT NULL,
            as_of TEXT NOT NULL, source_key TEXT UNIQUE,
            recorded_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')));
        CREATE TABLE IF NOT EXISTS version_members(
            run_id INTEGER NOT NULL, position INTEGER NOT NULL, event_json TEXT NOT NULL,
            PRIMARY KEY(run_id,position), FOREIGN KEY(run_id) REFERENCES version_runs(run_id));
        CREATE TABLE IF NOT EXISTS version_active(symbol TEXT PRIMARY KEY,run_id INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS version_seals(run_id INTEGER PRIMARY KEY);
        CREATE TRIGGER IF NOT EXISTS members_sealed BEFORE INSERT ON version_members
        WHEN EXISTS(SELECT 1 FROM version_seals WHERE run_id=NEW.run_id)
        BEGIN SELECT RAISE(ABORT,'event run is sealed'); END;
        CREATE TRIGGER IF NOT EXISTS seals_no_update BEFORE UPDATE ON version_seals
        BEGIN SELECT RAISE(ABORT,'event seals are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS seals_no_delete BEFORE DELETE ON version_seals
        BEGIN SELECT RAISE(ABORT,'event seals are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS seals_no_replace BEFORE INSERT ON version_seals
        WHEN EXISTS(SELECT 1 FROM version_seals WHERE run_id=NEW.run_id)
        BEGIN SELECT RAISE(ABORT,'event seals are append-only'); END;
        CREATE TABLE IF NOT EXISTS version_activations(
            activation_id INTEGER PRIMARY KEY, symbol TEXT NOT NULL, previous_run INTEGER,
            new_run INTEGER NOT NULL, reason TEXT NOT NULL,
            activated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')));
        DROP TRIGGER IF EXISTS activations_validate;
        CREATE TRIGGER activations_validate BEFORE INSERT ON version_activations
        WHEN length(trim(NEW.reason,
             char(9)||char(10)||char(11)||char(12)||char(13)||char(28)||char(29)||char(30)||char(31)||
             char(32)||char(133)||char(160)||char(5760)||char(8192)||char(8193)||char(8194)||
             char(8195)||char(8196)||char(8197)||char(8198)||char(8199)||char(8200)||char(8201)||
             char(8202)||char(8232)||char(8233)||char(8239)||char(8287)||char(12288)))=0 OR NOT EXISTS(
            SELECT 1 FROM version_runs r JOIN version_seals s ON s.run_id=r.run_id
            WHERE r.run_id=NEW.new_run AND r.symbol=NEW.symbol)
          OR NEW.previous_run IS NOT (SELECT run_id FROM version_active WHERE symbol=NEW.symbol)
          OR NEW.previous_run IS NEW.new_run
        BEGIN SELECT RAISE(ABORT,'invalid activation record'); END;
        CREATE TRIGGER IF NOT EXISTS active_audit_insert BEFORE INSERT ON version_active
        WHEN EXISTS(SELECT 1 FROM version_active WHERE symbol=NEW.symbol)
          OR NOT EXISTS(SELECT 1 FROM version_activations a WHERE a.symbol=NEW.symbol
             AND a.activation_id=(SELECT max(activation_id) FROM version_activations WHERE symbol=NEW.symbol)
             AND a.previous_run IS NULL AND a.new_run=NEW.run_id)
        BEGIN SELECT RAISE(ABORT,'activation audit required'); END;
        CREATE TRIGGER IF NOT EXISTS active_audit_update BEFORE UPDATE ON version_active
        WHEN NEW.symbol != OLD.symbol OR NOT EXISTS(SELECT 1 FROM version_activations a
             WHERE a.symbol=OLD.symbol AND a.activation_id=(SELECT max(activation_id)
             FROM version_activations WHERE symbol=OLD.symbol)
             AND a.previous_run=OLD.run_id AND a.new_run=NEW.run_id)
        BEGIN SELECT RAISE(ABORT,'activation audit required'); END;
        CREATE TRIGGER IF NOT EXISTS active_no_delete BEFORE DELETE ON version_active
        BEGIN SELECT RAISE(ABORT,'activation audit required'); END;
        CREATE TRIGGER IF NOT EXISTS versions_no_replace BEFORE INSERT ON version_runs
        WHEN EXISTS(SELECT 1 FROM version_runs WHERE run_id=NEW.run_id OR source_key=NEW.source_key)
        BEGIN SELECT RAISE(ABORT,'event runs are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS members_no_replace BEFORE INSERT ON version_members
        WHEN EXISTS(SELECT 1 FROM version_members WHERE run_id=NEW.run_id AND position=NEW.position)
        BEGIN SELECT RAISE(ABORT,'event membership is append-only'); END;
        CREATE TRIGGER IF NOT EXISTS versions_no_update BEFORE UPDATE ON version_runs
        BEGIN SELECT RAISE(ABORT,'event runs are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS versions_no_delete BEFORE DELETE ON version_runs
        BEGIN SELECT RAISE(ABORT,'event runs are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS members_no_update BEFORE UPDATE ON version_members
        BEGIN SELECT RAISE(ABORT,'event membership is append-only'); END;
        CREATE TRIGGER IF NOT EXISTS members_no_delete BEFORE DELETE ON version_members
        BEGIN SELECT RAISE(ABORT,'event membership is append-only'); END;
        CREATE TRIGGER IF NOT EXISTS activations_no_update BEFORE UPDATE ON version_activations
        BEGIN SELECT RAISE(ABORT,'activation history is append-only'); END;
        CREATE TRIGGER IF NOT EXISTS activations_no_delete BEFORE DELETE ON version_activations
        BEGIN SELECT RAISE(ABORT,'activation history is append-only'); END;
        CREATE TRIGGER IF NOT EXISTS activations_no_replace BEFORE INSERT ON version_activations
        WHEN EXISTS(SELECT 1 FROM version_activations WHERE activation_id=NEW.activation_id)
        BEGIN SELECT RAISE(ABORT,'activation history is append-only'); END;
        """)


def record(db, symbol, version, as_of, events, source_key=None):
    if not symbol or not version or not as_of:
        raise ValueError('symbol, rules version and as-of are required')
    if any(e.get('symbol') != symbol or e.get('rules_version') != version for e in events):
        raise ValueError('event does not match run scope')
    with sqlite3.connect(db) as c:
        if source_key:
            existing = c.execute('SELECT run_id FROM version_runs WHERE source_key=?', (source_key,)).fetchone()
            if existing:
                old = c.execute('SELECT symbol,rules_version,as_of FROM version_runs WHERE run_id=?',
                                (existing[0],)).fetchone()
                members = [json.loads(r[0]) for r in c.execute(
                    'SELECT event_json FROM version_members WHERE run_id=? ORDER BY position', (existing[0],))]
                if old != (symbol,version,as_of) or members != events:
                    raise ValueError('source key already refers to different content')
                return existing[0]
        cur = c.execute('INSERT INTO version_runs(symbol,rules_version,as_of,source_key) VALUES (?,?,?,?)',
                        (symbol,version,as_of,source_key))
        run_id = cur.lastrowid
        c.executemany('INSERT INTO version_members VALUES (?,?,?)',
                      [(run_id,i,json.dumps(e,sort_keys=True,ensure_ascii=False)) for i,e in enumerate(events)])
        c.execute('INSERT INTO version_seals VALUES (?)', (run_id,))
    return run_id


def activate(db, symbol, run_id, reason):
    if not reason.strip():
        raise ValueError('activation reason is required')
    with sqlite3.connect(db) as c:
        c.execute('BEGIN IMMEDIATE')
        if not c.execute('SELECT 1 FROM version_runs r JOIN version_seals s ON s.run_id=r.run_id '
                         'WHERE r.symbol=? AND r.run_id=?', (symbol,run_id)).fetchone():
            raise ValueError('run is not available for this symbol')
        old = c.execute('SELECT run_id FROM version_active WHERE symbol=?', (symbol,)).fetchone()
        if old and old[0] == run_id:
            return False
        c.execute('INSERT INTO version_activations(symbol,previous_run,new_run,reason) VALUES (?,?,?,?)',
                  (symbol,old[0] if old else None,run_id,reason))
        if old:
            c.execute('UPDATE version_active SET run_id=? WHERE symbol=?', (run_id,symbol))
        else:
            c.execute('INSERT INTO version_active(symbol,run_id) VALUES (?,?)', (symbol,run_id))
    return True


def events_for_run(db, run_id):
    with sqlite3.connect(db) as c:
        return [json.loads(r[0]) for r in c.execute('SELECT event_json FROM version_members WHERE run_id=? '
                                                     'ORDER BY position', (run_id,))]


def import_legacy_run(target, legacy, run_seq, source_name, *, hash_format):
    """Copy one legacy run and its exact membership; does not activate it."""
    if hash_format != 'sha256-json-v1':
        raise ValueError('unknown legacy hash format')
    uri = 'file:' + legacy + '?mode=ro'
    with sqlite3.connect(uri, uri=True) as c:
        c.row_factory = sqlite3.Row
        c.execute('BEGIN')
        run = c.execute('SELECT * FROM state_event_runs WHERE run_seq=?', (run_seq,)).fetchone()
        if run is None:
            raise ValueError('legacy run not found')
        member_count = c.execute('SELECT count(*) FROM state_event_membership WHERE run_seq=?', (run_seq,)).fetchone()[0]
        rows = c.execute("""SELECT l.* FROM state_event_log l JOIN state_event_membership m
            ON m.symbol=l.symbol AND m.candidate_id=l.candidate_id AND m.event_date=l.event_date
            AND m.status=l.status AND m.rules_version=l.rules_version AND m.values_hash=l.values_hash
            WHERE m.run_seq=? ORDER BY l.event_date,l.candidate_id,l.status,l.values_hash""", (run_seq,)).fetchall()
    events = [dict(r) for r in rows]
    for e in events:
        e['payload'] = json.loads(e['payload'])
        basis = json.dumps([e['candidate_id'],e['event_date'],e['status'],e['level'],e['evidence'],
                            e['payload'],e['rules_version']], sort_keys=True, default=str)
        if hashlib.sha256(basis.encode()).hexdigest() != e['values_hash']:
            raise ValueError('legacy event content hash mismatch')
    if member_count != run['n_events'] or len(events) != member_count:
        raise ValueError('legacy membership count mismatch')
    snapshot = hashlib.sha256((run['symbol'] + run['as_of'] + '|' +
                               '|'.join(sorted(e['values_hash'] for e in events))).encode()).hexdigest()
    if snapshot != run['snapshot_hash']:
        raise ValueError('legacy snapshot hash mismatch')
    return record(target,run['symbol'],run['rules_version'],run['as_of'],events,
                  source_key=f'{source_name}:{run_seq}:{hash_format}')
