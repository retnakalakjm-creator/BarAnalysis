from contextlib import closing
import unittest, sqlite3, tempfile
from pathlib import Path
from instrument_identity import *
class Tests(unittest.TestCase):
 def setUp(self):
    self.tmp=tempfile.TemporaryDirectory(); self.p=Path(self.tmp.name)/'test.db'
    with closing(sqlite3.connect(self.p)) as c, c:
      c.executescript('''CREATE TABLE bars(symbol,date,series,isin,isin_source,run_id,close,PRIMARY KEY(symbol,date)); CREATE TABLE enrichment_log(symbol,date,field,old_value,new_value,run_id,applied_at); CREATE TABLE conflicts(symbol,date,field,stored_value,new_value,stored_run_id,new_run_id,status,resolution_note); CREATE TABLE state_events_v3(payload); INSERT INTO state_events_v3 VALUES ('original'); INSERT INTO bars VALUES ('DIACABS','2024-12-03','EQ',NULL,NULL,NULL,100);''')
    migrate_identity(self.p)
 def tearDown(self): self.tmp.cleanup()
 def add(self,c,isin='INE989C01038',symbol='DIACABS',series='EQ',start='2024-12-03',end=None):
    c.execute("INSERT INTO instruments(isin,canonical_name,source_type,source_reference,verification_status,verified_at,verification_note) VALUES (?,?,'fixture','fixture','verified','2026-12-25T00:00:00Z','synthetic')",(isin,symbol))
    c.execute("INSERT INTO symbol_aliases(isin,symbol,series,valid_from,valid_until,source_type,source_reference,verification_status,verified_at,verification_note) VALUES (?,?,?,?,?,'fixture','fixture','verified','2026-12-25T00:00:00Z','synthetic')",(isin,symbol,series,start,end))
 def test_boundary(self):
    with transaction(self.p) as c:
      self.add(c); self.assertEqual(resolve(c,'DIACABS','EQ','2024-12-02')[0],'unresolved'); self.assertEqual(resolve(c,'DIACABS','EQ','2024-12-03')[0],'verified')
 def test_ambiguity(self):
    with transaction(self.p) as c:
      self.add(c); self.add(c); self.assertEqual(resolve(c,'DIACABS','EQ','2024-12-03')[0],'verified'); self.add(c,'INE062A01020'); self.assertEqual(resolve(c,'DIACABS','EQ','2024-12-03')[0],'ambiguous')
 def test_series(self):
    with transaction(self.p) as c:
      self.add(c); self.assertEqual(resolve(c,'DIACABS',None,'2024-12-03')[0],'unresolved'); self.assertEqual(resolve(c,'DIACABS','BE','2024-12-03')[0],'unresolved'); self.add(c,series='BE'); self.assertEqual(resolve(c,'DIACABS','BE','2024-12-03')[0],'verified')
 def test_direct(self):
    with transaction(self.p) as c:
      self.assertEqual(resolve(c,'SBIN','EQ','2024-12-03','INE062A01020')[0],'source_reported'); self.add(c); self.assertEqual(resolve(c,'DIACABS','EQ','2024-12-03','INE062A01020')[0],'conflict')
 def test_enrich(self):
    with transaction(self.p) as c: self.add(c)
    self.assertEqual(assess_bar(self.p,'DIACABS','2024-12-03')[0],'verified'); assess_bar(self.p,'DIACABS','2024-12-03')
    with transaction(self.p) as c: self.assertEqual(c.execute('SELECT count(*) FROM enrichment_log').fetchone()[0],1)
 def test_preserve(self):
    migrate_identity(self.p)
    with transaction(self.p) as c:
      self.assertEqual(tuple(c.execute('SELECT close,isin,identity_status FROM bars').fetchone()),(100,None,None)); self.assertEqual(c.execute('SELECT payload FROM state_events_v3').fetchone()[0],'original')
 def test_rollback(self):
    with self.assertRaises(RuntimeError):
      with transaction(self.p) as c: self.add(c); raise RuntimeError()
    with transaction(self.p) as c: self.assertEqual(c.execute('SELECT count(*) FROM instruments').fetchone()[0],0)
 def test_classification(self):
    with transaction(self.p) as c: self.assertEqual(classify(c,'INE062A01020','2024-12-03')[1],'unknown')
if __name__=='__main__': unittest.main()
