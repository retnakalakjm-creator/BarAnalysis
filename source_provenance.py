"""DF-03D: source evidence storage; no production parser integration."""
import sqlite3, hashlib, json, re
from contextlib import contextmanager
from datetime import datetime, timezone

@contextmanager
def atomic(db):
    owned = not isinstance(db, sqlite3.Connection)
    c = sqlite3.connect(db) if owned else db
    try:
        if owned:
            c.execute('BEGIN IMMEDIATE')
        elif not c.in_transaction:
            raise RuntimeError('borrowed connection requires active transaction')
        c.execute('SAVEPOINT provenance_operation')
        try:
            yield c
        except BaseException:
            c.execute('ROLLBACK TO provenance_operation')
            c.execute('RELEASE provenance_operation')
            raise
        else:
            c.execute('RELEASE provenance_operation')
        if owned: c.commit()
    except BaseException:
        if owned: c.rollback()
        raise
    finally:
        if owned: c.close()


def migrate_provenance(db):
    with atomic(db) as c:
        c.execute('''CREATE TABLE IF NOT EXISTS source_row_evidence (
            source_row_id INTEGER PRIMARY KEY, run_id TEXT NOT NULL REFERENCES ingest_runs(run_id),
            row_number INTEGER NOT NULL CHECK(row_number>=2), raw_tokens TEXT NOT NULL,
            row_sha256 TEXT NOT NULL, UNIQUE(run_id,row_number))''')
        for table, columns in {'ingest_runs': [('product_type','TEXT'),('parser_version','TEXT')],
            'bars':[('source_row_id','INTEGER REFERENCES source_row_evidence(source_row_id)')],
            'non_eq_observations':[('source_row_id','INTEGER REFERENCES source_row_evidence(source_row_id)')],
            'enrichment_log':[('source_row_id','INTEGER REFERENCES source_row_evidence(source_row_id)')],
            'conflicts':[(k,'INTEGER REFERENCES source_row_evidence(source_row_id)') for k in ('original_source_row_id','competing_source_row_id')]}.items():
            existing={r[1] for r in c.execute(f'PRAGMA table_info({table})')}
            for name,typ in columns:
                if name not in existing: c.execute(f'ALTER TABLE {table} ADD COLUMN {name} {typ}')
        c.execute('INSERT OR IGNORE INTO schema_version(version) VALUES (7)')


def register_run(db, run_id, file_name, file_sha256, row_count, product_type=None, parser_version=None):
    if not all(isinstance(x,str) and x.strip() for x in (run_id,file_name)) or not re.fullmatch('[0-9a-f]{64}',file_sha256) or type(row_count) is not int or row_count<0:
        raise ValueError('invalid run metadata')
    if (product_type is None)!=(parser_version is None) or any(x is not None and (not isinstance(x,str) or not x.strip()) for x in (product_type,parser_version)):
        raise ValueError('product and parser must be supplied together')
    metadata=(file_name,file_sha256,row_count,product_type,parser_version)
    with atomic(db) as c:
        old=c.execute('SELECT file_name,file_sha256,row_count,product_type,parser_version FROM ingest_runs WHERE run_id=?',(run_id,)).fetchone()
        if old is not None:
            if tuple(old)!=metadata: raise ValueError('import run identity mismatch')
            return run_id
        c.execute('INSERT INTO ingest_runs(run_id,file_name,file_sha256,row_count,product_type,parser_version,imported_at) VALUES (?,?,?,?,?,?,?)',(run_id,*metadata,datetime.now(timezone.utc).isoformat()))
        return run_id


# NSE MTO omits the series label from its six-column header.
MTO_HEADER = ("Record Type", "Sr No", "Name of Security", "Quantity Traded",
              "Deliverable Quantity(gross across client level)",
              "% of Deliverable Quantity to Traded Quantity")


def register_row(db, run_id, row_number, header, values):
    if type(row_number) is not int or row_number<2 or not isinstance(header,(list,tuple)) or not isinstance(values,(list,tuple)) or not header or not all(isinstance(x,str) for x in (*header,*values)):
        raise ValueError('invalid CSV record')
    raw=json.dumps([list(header),list(values)],ensure_ascii=False,separators=(',',':'))
    digest=hashlib.sha256(raw.encode('utf-8')).hexdigest()
    with atomic(db) as c:
        run=c.execute('SELECT product_type,parser_version FROM ingest_runs WHERE run_id=?',(run_id,)).fetchone()
        if run is None or None in tuple(run): raise ValueError('documented import run required')
        if len(header)!=len(values) and not (
            run[0]=='MTO' and tuple(header)==MTO_HEADER and len(values)==7 and values[0]=='20'
        ):
            raise ValueError('invalid CSV record')
        old=c.execute('SELECT source_row_id,raw_tokens,row_sha256 FROM source_row_evidence WHERE run_id=? AND row_number=?',(run_id,row_number)).fetchone()
        if old:
            if tuple(old)[1:]!=(raw,digest): raise ValueError('source record mismatch')
            return old[0]
        return c.execute('INSERT INTO source_row_evidence(run_id,row_number,raw_tokens,row_sha256) VALUES (?,?,?,?)',(run_id,row_number,raw,digest)).lastrowid


def link_row(db, table, key, source_row_id, *, side=None):
    specs={'bars':('symbol,date','source_row_id','run_id'), 'non_eq_observations':('obs_id','source_row_id','run_id'), 'enrichment_log':('enrichment_id','source_row_id','run_id')}
    if table=='conflicts' and side in ('original','competing'):
        spec=('conflict_id',side+'_source_row_id','stored_run_id' if side=='original' else 'new_run_id')
    elif table in specs and side is None: spec=specs[table]
    else: raise ValueError('unsupported link')
    keys,col,runcol=spec
    keys=keys.split(','); key=tuple(key) if isinstance(key,(tuple,list)) else (key,)
    if len(key)!=len(keys): raise ValueError('invalid target key')
    where=' AND '.join(k+'=?' for k in keys)
    with atomic(db) as c:
        src=c.execute('SELECT run_id FROM source_row_evidence WHERE source_row_id=?',(source_row_id,)).fetchone()
        target=c.execute(f'SELECT {col},{runcol} FROM {table} WHERE {where}',key).fetchone()
        if src is None or target is None or target[1]!=src[0]: raise ValueError('source/target run mismatch')
        if target[0] is not None and target[0]!=source_row_id: raise ValueError('source link already established')
        c.execute(f'UPDATE {table} SET {col}=? WHERE {where}',(source_row_id,*key))
