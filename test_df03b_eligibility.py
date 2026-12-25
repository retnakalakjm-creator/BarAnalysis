import os, sqlite3, unittest
from contextlib import closing
from test_metrics_v2 import make_db, flat_rows, trading_days
import metrics_v2 as M
import milestone1 as G
import state_engine as S

class Eligibility(unittest.TestCase):
    def setUp(self):
        self.days=trading_days('2026-09-01',30)
        self.db=make_db(flat_rows(self.days))
        self.addCleanup(os.unlink,self.db)
        G.migrate_schema(self.db)
    def status(self, day, status):
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('UPDATE bars SET identity_status=? WHERE date=?',(status,day))
    def test_measured_withheld(self):
        for status in ('source_reported','unresolved','ambiguous','conflict'):
            with self.subTest(status=status):
                self.status(self.days[-1],status)
                d=M.compute_equity('T',self.days[-1],self.db)
                self.assertTrue(d['daily']['quarantined'])
                self.assertIsNone(d['daily']['spread_ratio'])
                self.assertIsNone(d['daily']['dly_pct'])
                self.assertEqual(d['weekly']['week_status'],'unavailable')
                self.assertIsNone(G.delivery_visible(self.db,'T',self.days[-1])[0])
                g=G.gate_story_daily(self.db,'T',self.days[-1])
                self.assertFalse(g['price_volume']['allowed']); self.assertFalse(g['delivery']['allowed'])
    def test_no_bridge(self):
        self.status(self.days[-3],'conflict')
        d=M.compute_equity('T',self.days[-1],self.db)['daily']
        self.assertIsNone(d['spread_ratio'])
        self.assertLess(d['baseline_sessions_used'],20)
    def test_lifecycle_and_outcome_withheld(self):
        self.status(self.days[-2],'ambiguous')
        with self.assertRaisesRegex(ValueError,'identity under review'):
            S.replay(self.db,'T',self.days[-1])
        with self.assertRaisesRegex(ValueError,'identity under review'):
            S.build_ledger(self.db,'T',self.days[-1],[])
    def test_legacy_and_verified_unchanged(self):
        a=M.compute_equity('T',self.days[-1],self.db)
        self.status(self.days[-1],'verified')
        self.assertEqual(a,M.compute_equity('T',self.days[-1],self.db))
