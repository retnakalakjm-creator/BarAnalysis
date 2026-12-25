import sqlite3, tempfile, unittest
from contextlib import closing
from pathlib import Path
import milestone1 as m
from instrument_identity import migrate_identity

class Scope(unittest.TestCase):
    def test_baseline_delta_preservation_rollback_idempotence(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'fresh.db'
            with closing(sqlite3.connect(p)) as c, c:
                c.executescript('''CREATE TABLE bars(symbol TEXT,date TEXT,close REAL,PRIMARY KEY(symbol,date));
                INSERT INTO bars VALUES('SBIN','2026-12-11',1141);
                CREATE TABLE state_events_v3(payload TEXT); INSERT INTO state_events_v3 VALUES('event');
                CREATE TABLE outcome_ledger_v2(payload TEXT); INSERT INTO outcome_ledger_v2 VALUES('outcome');
                CREATE TABLE reports(text TEXT); INSERT INTO reports VALUES('story');
                CREATE VIEW outcome_ledger_valid AS SELECT * FROM outcome_ledger_v2;
                CREATE VIEW state_events_valid AS SELECT * FROM state_events_v3;''')
            # Run the exact baseline migration body, excluding the additive call.
            import inspect, textwrap
            src=textwrap.dedent(inspect.getsource(m.migrate_schema)).replace('    migrate_identity(db_path)\n','')
            ns=dict(vars(m)); exec(src,ns); ns['migrate_schema'](p)
            def snapshot():
                with closing(sqlite3.connect(p)) as c:
                    objects=c.execute('SELECT type,name,sql FROM sqlite_master ORDER BY type,name').fetchall()
                    cols=[r[1] for r in c.execute('PRAGMA table_info(bars)')]
                    rows={t:c.execute('SELECT * FROM '+t).fetchall() for t in ('state_events_v3','outcome_ledger_v2','reports','outcome_ledger_valid','state_events_valid')}
                    bars=c.execute('SELECT '+','.join(cols[:len(original_cols)])+' FROM bars').fetchall()
                    return objects,cols,rows,bars,list(c.iterdump())
            with closing(sqlite3.connect(p)) as c: original_cols=[r[1] for r in c.execute('PRAGMA table_info(bars)')]
            before=snapshot()
            def fail(): raise RuntimeError('injected')
            with self.assertRaises(RuntimeError): migrate_identity(p,_failure_hook=fail)
            self.assertEqual(snapshot(),before)
            m.migrate_schema(p); after=snapshot(); m.migrate_schema(p); self.assertEqual(snapshot(),after)
            old={(t,n):sql for t,n,sql in before[0]}; new={(t,n):sql for t,n,sql in after[0]}
            self.assertEqual({n for t,n in new.keys()-old.keys() if t=='table'},{'instruments','symbol_aliases','instrument_classifications'})
            self.assertEqual(after[1],before[1]+['identity_status','identity_alias_id'])
            self.assertEqual(after[2:4],before[2:4])
            self.assertEqual({k:v for k,v in old.items() if k[0]=='view'},{k:v for k,v in new.items() if k[0]=='view'})
            self.assertFalse(any('identity_outcome' in n or 'identity_clearance' in n for t,n in new))
