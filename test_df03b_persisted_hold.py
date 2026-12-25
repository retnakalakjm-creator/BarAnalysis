import unittest, tempfile, sqlite3
from pathlib import Path
from contextlib import closing
from instrument_identity import migrate_identity
import state_engine as S

class PersistedHold(unittest.TestCase):
    def test_existing_view_and_sticky_hold(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.db'
            with closing(sqlite3.connect(p)) as c, c:
                c.execute('CREATE TABLE bars(symbol,date,series,isin,isin_source)')
                c.execute('CREATE TABLE conflicts(symbol,date,field,status)')
                c.execute('CREATE TABLE outcomes(symbol)')
                c.executemany('INSERT INTO outcomes VALUES (?)',[('A',),('B',)])
                c.execute('CREATE VIEW outcome_ledger_valid AS SELECT * FROM outcomes')
                c.execute("INSERT INTO bars VALUES ('A','2026-12-11','EQ',NULL,NULL)")
            migrate_identity(p)
            migrate_identity(p)
            with closing(sqlite3.connect(p)) as c, c:
                self.assertEqual(c.execute('SELECT count(*) FROM outcome_ledger_valid').fetchone()[0],2)
                c.execute("UPDATE bars SET identity_status='conflict'")
                self.assertEqual(c.execute('SELECT symbol FROM outcome_ledger_valid').fetchall(),[('B',)])
                c.execute("UPDATE bars SET identity_status='verified'")
                self.assertEqual(c.execute('SELECT symbol FROM outcome_ledger_valid').fetchall(),[('B',)])
                self.assertEqual(c.execute('SELECT count(*) FROM outcomes').fetchone()[0],2)
                c.execute("INSERT INTO conflicts VALUES ('B','2026-12-11','isin','open')")
                c.execute("UPDATE conflicts SET status='closed'")
                self.assertEqual(c.execute('SELECT count(*) FROM outcome_ledger_valid').fetchone()[0],0)
