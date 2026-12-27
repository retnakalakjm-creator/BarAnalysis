import sqlite3, tempfile, unittest
from pathlib import Path
from contextlib import closing
from instrument_identity import migrate_identity, transaction, resolve

class SupersessionTests(unittest.TestCase):
    def test_reference_history(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.db'
            with closing(sqlite3.connect(p)) as c, c:
                c.execute('CREATE TABLE bars(symbol,date,series,isin,isin_source)')
            migrate_identity(p)
            with transaction(p) as c:
                for isin in ('INE062A01020','INE989C01038'):
                    c.execute("INSERT INTO instruments(isin,canonical_name,source_type,source_reference,verification_status,verified_at,verification_note) VALUES (?,?,'fixture','fixture','verified','2026-12-25T00:00:00Z','test')",(isin,isin))
                def add(id,isin,symbol,series,prior=None,status='verified'):
                    c.execute("INSERT INTO symbol_aliases(alias_id,isin,symbol,series,valid_from,source_type,source_reference,verification_status,verified_at,verification_note,supersedes_id) VALUES (?,?,?,?,'2024-12-03','fixture','fixture',?,'2026-12-25T00:00:00Z','test',?)",(id,isin,symbol,series,status,prior))
                add(1,'INE062A01020','ABC','EQ')
                add(2,'INE989C01038','ABC','EQ',1,'pending')
                self.assertEqual(resolve(c,'ABC','EQ','2026-01-01')[1],'INE062A01020')
                with self.assertRaises(sqlite3.IntegrityError): add(3,'INE989C01038','OTHER','EQ',1)
                with self.assertRaises(sqlite3.IntegrityError): add(3,'INE989C01038','ABC','BE',1)
                add(3,'INE989C01038','ABC','EQ',1)
                self.assertEqual(resolve(c,'ABC','EQ','2026-01-01'),('verified','INE989C01038',3))
                with self.assertRaises(sqlite3.IntegrityError): add(4,'INE062A01020','ABC','EQ',1)
                with self.assertRaises(sqlite3.IntegrityError): c.execute("INSERT OR REPLACE INTO symbol_aliases SELECT * FROM symbol_aliases WHERE alias_id=1")
                self.assertEqual(c.execute('SELECT isin FROM symbol_aliases WHERE alias_id=1').fetchone()[0],'INE062A01020')
