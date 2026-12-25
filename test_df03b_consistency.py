import sqlite3, tempfile, unittest
from pathlib import Path
from contextlib import closing
from instrument_identity import migrate_identity, transaction, resolve, classify

class Consistency(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.p=Path(self.tmp.name)/'fixture.db'
        with closing(sqlite3.connect(self.p)) as c, c:
            c.execute('CREATE TABLE bars(symbol,date,series,isin,isin_source)')
        migrate_identity(self.p)
    def alias(self,c,id,start='2024-12-03',end=None,prior=None,status='verified'):
        c.execute("""INSERT INTO symbol_aliases(alias_id,isin,symbol,series,valid_from,valid_until,supersedes_id,source_type,source_reference,verification_status,verified_at,verification_note) VALUES (?,'INE062A01020','SBIN','EQ',?,?,?,'fixture','fixture',?,'2026-12-25','test')""",(id,start,end,prior,status))
    def test_indirect_pending_branch(self):
        with transaction(self.p) as c:
            self.alias(c,1); self.alias(c,2,prior=1,status='pending'); self.alias(c,3,prior=1)
            with self.assertRaises(sqlite3.IntegrityError): self.alias(c,4,prior=2)
    def test_partial_replacement_rejected(self):
        with transaction(self.p) as c:
            self.alias(c,1)
            with self.assertRaises(sqlite3.IntegrityError): self.alias(c,2,start='2025-01-01',prior=1)
            self.assertEqual(c.execute('SELECT count(*) FROM symbol_aliases').fetchone()[0],1)
    def test_invalid_dates(self):
        with transaction(self.p) as c:
            for start in ('2026-02-30','2026-1-01','garbage'):
                with self.subTest(start=start), self.assertRaises(sqlite3.IntegrityError): self.alias(c,1,start=start)
    def test_classification_rule_disagreement(self):
        with transaction(self.p) as c:
            for version in ('v1','v2'):
                c.execute("""INSERT INTO instrument_classifications(isin,source_instrument_type,normalized_class,classification_rule_version,valid_from,source_type,source_reference,verification_status,verified_at,verification_note) VALUES ('INE062A01020','STK','ordinary_equity',?,'2024-12-03','fixture','fixture','verified','2026-12-25','test')""",(version,))
            self.assertEqual(classify(c,'INE062A01020','2026-01-01'),('ambiguous','unknown',None,None))
