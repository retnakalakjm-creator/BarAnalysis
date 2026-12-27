from contextlib import closing
import sqlite3, tempfile, unittest
from pathlib import Path
from instrument_identity import migrate_identity, transaction

class MigrationTests(unittest.TestCase):
    def test_ddl_rollback_and_version(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'copy.db'
            with closing(sqlite3.connect(p)) as c, c:
                c.executescript('CREATE TABLE bars(symbol,date,series,isin,isin_source); CREATE TABLE schema_version(version INTEGER PRIMARY KEY); INSERT INTO schema_version VALUES(4); INSERT INTO bars VALUES("SBIN","2026-12-11","EQ",NULL,NULL);')
                before=list(c.iterdump())
            def fail(): raise RuntimeError('injected migration failure')
            with self.assertRaises(RuntimeError): migrate_identity(p,_failure_hook=fail)
            with closing(sqlite3.connect(p)) as c, c: self.assertEqual(before,list(c.iterdump()))
            migrate_identity(p); migrate_identity(p)
            with closing(sqlite3.connect(p)) as c, c:
                self.assertEqual(c.execute('SELECT version FROM schema_version ORDER BY version').fetchall(),[(4,),(5,)])
                self.assertEqual(c.execute('SELECT identity_status FROM bars').fetchone(),(None,))
            with transaction(p) as c:
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute("INSERT INTO instruments(isin,canonical_name,source_type,source_reference,verification_status) VALUES('INE062A01020','SBIN','fixture','fixture','verified')")
                c.execute("INSERT INTO instruments(isin,canonical_name,source_type,source_reference,verification_status) VALUES('INE062A01020','SBIN','fixture','fixture','pending')")
                with self.assertRaises(sqlite3.IntegrityError): c.execute('DELETE FROM instruments')
                with self.assertRaises(sqlite3.IntegrityError): c.execute("UPDATE instruments SET canonical_name='changed'")
                with self.assertRaises(sqlite3.IntegrityError): c.execute("INSERT INTO instruments(instrument_id,isin,canonical_name,source_type,source_reference,verification_status,supersedes_id) VALUES(2,'INE062A01020','SBIN','fixture','fixture','pending',2)")
