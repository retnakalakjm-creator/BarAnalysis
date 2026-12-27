import unittest,tempfile,sqlite3
from contextlib import closing
from pathlib import Path
import milestone1 as m
from instrument_identity import transaction
class Workflow(unittest.TestCase):
 def test_existing_migration_entrypoint(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'copy.db'
   with closing(sqlite3.connect(p)) as c:
    c.executescript('CREATE TABLE bars(symbol TEXT,date TEXT,close REAL,PRIMARY KEY(symbol,date)); INSERT INTO bars VALUES("SBIN","2026-12-11",1141); CREATE TABLE state_events_v3(payload TEXT); INSERT INTO state_events_v3 VALUES("original");')
   m.migrate_schema(p); m.migrate_schema(p)
   with transaction(p) as c:
    self.assertEqual(tuple(c.execute('SELECT close,isin,identity_status,identity_alias_id FROM bars').fetchone()),(1141,None,None,None))
    self.assertEqual([r[0] for r in c.execute('SELECT version FROM schema_version ORDER BY version')],[4,5,6,7])
    self.assertEqual(c.execute('SELECT payload FROM state_events_v3').fetchone()[0],'original')
