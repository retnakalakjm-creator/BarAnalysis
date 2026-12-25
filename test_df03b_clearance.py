import unittest, os, sqlite3
from unittest.mock import patch
from test_metrics_v2 import make_db, flat_rows, trading_days
import milestone1 as G
import state_engine as S
from instrument_identity import transaction, clear_and_revalidate

class Clearance(unittest.TestCase):
    def setUp(self):
        self.days=trading_days('2026-09-01',25)
        self.db=make_db(flat_rows(self.days)); self.addCleanup(os.unlink,self.db)
        G.migrate_schema(self.db)
        with transaction(self.db) as c:
            c.execute("INSERT INTO instruments(isin,canonical_name,source_type,source_reference,verification_status,verified_at,verification_note) VALUES ('INE062A01020','T','fixture','fixture','verified','2026-12-25','synthetic')")
            c.execute("INSERT INTO symbol_aliases(isin,symbol,series,valid_from,source_type,source_reference,verification_status,verified_at,verification_note) VALUES ('INE062A01020','T','EQ','2026-09-01','fixture','fixture','verified','2026-12-25','synthetic')")
            c.execute("UPDATE bars SET isin='INE062A01020',identity_status='conflict' WHERE date=?",(self.days[-1],))
            c.execute("INSERT INTO conflicts(symbol,date,field,status) VALUES ('T',?,'isin','open')",(self.days[-1],))
    def clear(self):
        return clear_and_revalidate(self.db,'T',self.days[-1],reviewer='test reviewer',evidence='synthetic reference',conflict_ids=[1])
    def dump(self):
        with transaction(self.db) as c: return list(c.iterdump())
    def test_success(self):
        self.clear()
        with transaction(self.db) as c:
            self.assertEqual(c.execute('SELECT count(*) FROM identity_outcome_holds').fetchone()[0],0)
            self.assertEqual(c.execute('SELECT status FROM conflicts').fetchone()[0],'closed')
            self.assertEqual(c.execute('SELECT count(*) FROM identity_clearance_log').fetchone()[0],1)
        with self.assertRaisesRegex(ValueError,'no active hold'): self.clear()
    def test_failure_rolls_back(self):
        before=self.dump()
        with patch.object(S,'build_ledger',side_effect=RuntimeError('injected')):
            with self.assertRaisesRegex(RuntimeError,'injected'): self.clear()
        self.assertEqual(before,self.dump())
    def test_ledger_borrowed_rollback(self):
        before=self.dump()
        with self.assertRaisesRegex(RuntimeError,'injected'):
            with transaction(self.db) as c:
                S.persist_ledger(c,[])
                self.assertTrue(c.in_transaction)
                raise RuntimeError('injected')
        self.assertEqual(before,self.dump())
