"""DF-03B isolated identity extension. No market calculations."""
import sqlite3
from datetime import date, datetime, timezone
from contextlib import contextmanager
import re

STATUSES = ('verified','source_reported','unresolved','ambiguous','conflict')
EVIDENCE = '''source_type TEXT NOT NULL, source_reference TEXT NOT NULL,
 source_sha256 TEXT, verification_status TEXT NOT NULL CHECK(verification_status IN ('pending','verified','rejected','superseded')),
 verified_at TEXT, verification_note TEXT, run_id TEXT,
 CHECK(verification_status != 'verified' OR (verified_at IS NOT NULL AND verification_note IS NOT NULL))'''
# SQLite table constraints must follow column definitions.
EVIDENCE = EVIDENCE.split(',\n CHECK')[0]
INTERVAL = "valid_from TEXT NOT NULL, valid_until TEXT, CHECK(valid_until IS NULL OR valid_until > valid_from)"

@contextmanager
def transaction(path):
    c = sqlite3.connect(path, isolation_level=None)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    try:
        c.execute('BEGIN IMMEDIATE')
        yield c
        c.commit()
    except BaseException:
        c.rollback()
        raise
    finally:
        c.close()

def migrate_identity(path, *, _failure_hook=None):
    """Apply after existing milestone1 migration, on a disposable copy only."""
    with transaction(path) as c:
        cols = {r[1] for r in c.execute('PRAGMA table_info(bars)')}
        if not {'symbol','date','series','isin','isin_source'} <= cols:
            raise ValueError('Existing milestone1 schema required')
        c.execute(f'''CREATE TABLE IF NOT EXISTS instruments (
          instrument_id INTEGER PRIMARY KEY, isin TEXT NOT NULL, canonical_name TEXT NOT NULL,
          supersedes_id INTEGER REFERENCES instruments(instrument_id), {EVIDENCE})''')
        c.execute(f'''CREATE TABLE IF NOT EXISTS symbol_aliases (
          alias_id INTEGER PRIMARY KEY, isin TEXT NOT NULL, symbol TEXT NOT NULL, series TEXT NOT NULL,
          supersedes_id INTEGER REFERENCES symbol_aliases(alias_id), {EVIDENCE}, {INTERVAL})''')
        c.execute(f'''CREATE TABLE IF NOT EXISTS instrument_classifications (
          classification_id INTEGER PRIMARY KEY, isin TEXT NOT NULL, source_instrument_type TEXT NOT NULL,
          normalized_class TEXT NOT NULL CHECK(normalized_class IN ('ordinary_equity','ETF','REIT','InvIT','debt','other','unknown')),
          classification_rule_version TEXT NOT NULL,
          supersedes_id INTEGER REFERENCES instrument_classifications(classification_id), {EVIDENCE}, {INTERVAL})''')
        if 'identity_status' not in cols:
            c.execute("ALTER TABLE bars ADD COLUMN identity_status TEXT CHECK(identity_status IN ('verified','source_reported','unresolved','ambiguous','conflict'))")
        if 'identity_alias_id' not in cols:
            c.execute('ALTER TABLE bars ADD COLUMN identity_alias_id INTEGER REFERENCES symbol_aliases(alias_id)')
        c.execute('CREATE INDEX IF NOT EXISTS identity_alias_lookup ON symbol_aliases(symbol,series,valid_from,valid_until)')
        c.execute('CREATE INDEX IF NOT EXISTS identity_class_lookup ON instrument_classifications(isin,valid_from,valid_until)')
        for table, pk in [('instruments','instrument_id'),('symbol_aliases','alias_id'),('instrument_classifications','classification_id')]:
            c.execute(f'''CREATE TRIGGER IF NOT EXISTS {table}_verified_metadata BEFORE INSERT ON {table}
                WHEN NEW.verification_status='verified' AND (NEW.verified_at IS NULL OR trim(NEW.verified_at)='' OR NEW.verification_note IS NULL OR trim(NEW.verification_note)='' OR trim(NEW.source_reference)='' OR trim(NEW.source_type)='')
                BEGIN SELECT RAISE(ABORT,'verified reference requires evidence'); END''')
            c.execute(f'''CREATE TRIGGER IF NOT EXISTS {table}_immutable_update BEFORE UPDATE ON {table}
                BEGIN SELECT RAISE(ABORT,'reference records are immutable'); END''')
            c.execute(f'''CREATE TRIGGER IF NOT EXISTS {table}_immutable_delete BEFORE DELETE ON {table}
                BEGIN SELECT RAISE(ABORT,'reference records are immutable'); END''')
            c.execute(f'''CREATE TRIGGER IF NOT EXISTS {table}_supersession BEFORE INSERT ON {table}
                WHEN NEW.supersedes_id IS NOT NULL AND (NEW.supersedes_id=NEW.{pk} OR NOT EXISTS (SELECT 1 FROM {table} WHERE {pk}=NEW.supersedes_id))
                BEGIN SELECT RAISE(ABORT,'invalid supersession predecessor'); END''')
            scope = ('symbol','series') if table == 'symbol_aliases' else ('isin',)
            same_scope = ' AND '.join(f'p.{field}=NEW.{field}' for field in scope)
            c.execute(f"""CREATE TRIGGER IF NOT EXISTS {table}_replacement_guard BEFORE INSERT ON {table}
                WHEN EXISTS (SELECT 1 FROM {table} WHERE {pk}=NEW.{pk})
                BEGIN SELECT RAISE(ABORT,'reference ID already exists'); END""")
            c.execute(f"""CREATE TRIGGER IF NOT EXISTS {table}_supersession_scope BEFORE INSERT ON {table}
                WHEN NEW.supersedes_id IS NOT NULL AND (
                    NOT EXISTS (SELECT 1 FROM {table} p WHERE p.{pk}=NEW.supersedes_id AND {same_scope})
                    OR (NEW.verification_status='verified' AND EXISTS (SELECT 1 FROM {table} p WHERE p.supersedes_id=NEW.supersedes_id AND p.verification_status='verified')))
                BEGIN SELECT RAISE(ABORT,'invalid supersession scope or verified fork'); END""")
            # A verified replacement must target the original verified record directly,
            # not a pending branch of that record. Partial replacements are not supported.
            interval_guard = (" OR p.valid_from<>NEW.valid_from OR p.valid_until IS NOT NEW.valid_until"
                              if table != 'instruments' else '')
            c.execute(f"""CREATE TRIGGER IF NOT EXISTS {table}_verified_replacement_v2 BEFORE INSERT ON {table}
                WHEN NEW.verification_status='verified' AND NEW.supersedes_id IS NOT NULL AND EXISTS (
                    SELECT 1 FROM {table} p WHERE p.{pk}=NEW.supersedes_id AND
                    ((p.verification_status!='verified' AND p.supersedes_id IS NOT NULL){interval_guard}))
                BEGIN SELECT RAISE(ABORT,'partial replacement or indirect pending branch'); END""")
            if table != 'instruments':
                c.execute(f"""CREATE TRIGGER IF NOT EXISTS {table}_date_guard BEFORE INSERT ON {table}
                    WHEN length(NEW.valid_from)!=10 OR date(NEW.valid_from,'+0 days') IS NOT NEW.valid_from
                    OR (NEW.valid_until IS NOT NULL AND (length(NEW.valid_until)!=10 OR date(NEW.valid_until,'+0 days') IS NOT NEW.valid_until))
                    BEGIN SELECT RAISE(ABORT,'invalid reference date'); END""")
        if _failure_hook is not None:
            _failure_hook()
        if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_version'").fetchone():
            c.execute('INSERT OR IGNORE INTO schema_version(version) VALUES (5)')

def valid_isin(value):
    if not isinstance(value,str) or not re.fullmatch(r'[A-Z]{2}[A-Z0-9]{9}[0-9]',value): return False
    digits = ''.join(str(ord(x)-55) if x.isalpha() else x for x in value)
    return sum(sum(map(int,str(int(x)*(1+i%2)))) for i,x in enumerate(reversed(digits))) % 10 == 0

def day(value):
    if date.fromisoformat(value).isoformat()!=value: raise ValueError('ISO trading date required')
    return value

def resolve(c,symbol,series,trading_date,direct_isin=None):
    day(trading_date)
    rows = [] if not series else list(c.execute('''SELECT a.alias_id,a.isin FROM symbol_aliases a
      WHERE a.symbol=? AND a.series=? AND a.valid_from<=? AND (a.valid_until IS NULL OR ?<a.valid_until)
      AND a.verification_status='verified' AND a.verified_at IS NOT NULL AND a.verification_note IS NOT NULL
      AND EXISTS (SELECT 1 FROM instruments i WHERE i.isin=a.isin AND i.verification_status='verified' AND i.verified_at IS NOT NULL AND i.verification_note IS NOT NULL
        AND NOT EXISTS (SELECT 1 FROM instruments j WHERE j.supersedes_id=i.instrument_id AND j.verification_status='verified'))
      AND NOT EXISTS (SELECT 1 FROM symbol_aliases b WHERE b.supersedes_id=a.alias_id AND b.verification_status='verified') ORDER BY a.alias_id''',(symbol,series,trading_date,trading_date)))
    ids = {r[1] for r in rows if valid_isin(r[1])}
    if len(ids)>1: return ('ambiguous',None,None)
    if ids:
        isin=next(iter(ids))
        if direct_isin is not None and direct_isin!=isin: return ('conflict',None,None)
        return ('verified',isin,next(r[0] for r in rows if r[1]==isin))
    return ('source_reported',direct_isin,None) if valid_isin(direct_isin) else ('unresolved',None,None)

def classify(c,isin,trading_date):
    day(trading_date)
    rows=list(c.execute('''SELECT a.normalized_class,a.classification_rule_version,a.classification_id FROM instrument_classifications a
      WHERE a.isin=? AND a.valid_from<=? AND (a.valid_until IS NULL OR ?<a.valid_until) AND a.verification_status='verified'
      AND a.verified_at IS NOT NULL AND a.verification_note IS NOT NULL
      AND NOT EXISTS (SELECT 1 FROM instrument_classifications b WHERE b.supersedes_id=a.classification_id AND b.verification_status='verified') ORDER BY a.classification_id''',(isin,trading_date,trading_date)))
    classes={(r[0],r[1]) for r in rows}
    return ('verified',rows[0][0],rows[0][1],rows[0][2]) if len(classes)==1 else ('ambiguous' if classes else 'unresolved','unknown',None,None)

def assess_bar(path,symbol,trading_date):
    """Explicit selected-row assessment; never changes an established ISIN."""
    with transaction(path) as c:
        row=c.execute('SELECT series,isin,run_id FROM bars WHERE symbol=? AND date=?',(symbol,trading_date)).fetchone()
        if row is None: raise KeyError((symbol,trading_date))
        status,isin,alias=resolve(c,symbol,row[0],trading_date,row[1])
        if status=='verified' and row[1] is None:
            c.execute('UPDATE bars SET isin=?,isin_source=? WHERE symbol=? AND date=?',(isin,f'verified_alias:{alias}',symbol,trading_date))
            c.execute('INSERT INTO enrichment_log(symbol,date,field,old_value,new_value,run_id,applied_at) VALUES (?,?,?,?,?,?,?)',(symbol,trading_date,'isin',None,isin,c.execute('SELECT run_id FROM symbol_aliases WHERE alias_id=?',(alias,)).fetchone()[0],datetime.now(timezone.utc).isoformat()))
        if status=='conflict':
            _,expected,ref=resolve(c,symbol,row[0],trading_date)
            c.execute('''INSERT INTO conflicts(symbol,date,field,stored_value,new_value,stored_run_id,new_run_id,status,resolution_note)
              SELECT ?,?,?,?,?,?,NULL,'open',? WHERE NOT EXISTS (SELECT 1 FROM conflicts WHERE symbol=? AND date=? AND field='isin' AND stored_value=? AND new_value=? AND status='open')''',(symbol,trading_date,'isin',row[1],expected,row[2],f'verified alias {ref}',symbol,trading_date,row[1],expected))
        # A new reference assessment is not reviewer authorization to close an
        # existing conflict. Keep the effective identity withheld until review.
        if c.execute("SELECT 1 FROM conflicts WHERE symbol=? AND date=? AND field='isin' AND status='open'", (symbol,trading_date)).fetchone():
            status,isin,alias='conflict',None,None
        c.execute('UPDATE bars SET identity_status=?,identity_alias_id=? WHERE symbol=? AND date=?',(status,alias,symbol,trading_date))
        return status,isin,alias
