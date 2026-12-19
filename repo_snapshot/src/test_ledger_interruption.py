"""Full state-and-ledger command during and across an observed interruption.
(1) Pre-interruption ledger history is preserved; only forward horizons that would cross the interruption are skipped.
(2) The full run() succeeds on a paused date and keeps the interrupted state and the prior evidence.
Each test checks stored outcomes, not only that run() returns."""
import os, shutil, sqlite3, tempfile, unittest
import state_engine as S
import milestone1 as M
import test_calibration as C
import test_eq_enforcement as X

class LedgerAcrossInterruption(unittest.TestCase):
    def setUp(self):
        self.d = C._days()
        self.tmp = tempfile.mkdtemp()
        self._s = S.DEFAULT_PRIMARY_SCOPE; self._m = M.DEFAULT_PRIMARY_SCOPE
        S.DEFAULT_PRIMARY_SCOPE = "EQ"; M.DEFAULT_PRIMARY_SCOPE = "EQ"
    def tearDown(self):
        S.DEFAULT_PRIMARY_SCOPE = self._s; M.DEFAULT_PRIMARY_SCOPE = self._m
        import shutil as _sh; _sh.rmtree(self.tmp, ignore_errors=True)
    def copy(self, db, name):
        p = os.path.join(self.tmp, name); shutil.copy(db, p); return p
    def q(self, p, sql, args=()):
        c = sqlite3.connect(p); r = c.execute(sql, args).fetchall(); c.close(); return r

    def test_pre_interruption_event_keeps_horizons_that_fit_and_skips_only_the_crossing_one(self):
        d = self.d
        db = X.build(d, [d[30]], series_for_interrupt=None)      # interruption d[30]..resumption d[31]
        X.add_interruption(db, d[30], d[29], d[31])
        p = self.copy(db, "pre.db")
        st = S.run(p, "T", d[39])                                 # full run, after resumption
        horizons = {r[0] for r in self.q(p, "SELECT horizon FROM outcome_ledger_v2 WHERE event_date=?", (d[24],))}
        self.assertEqual(horizons, {1, 3, 5})                     # valid pre-interruption observations preserved
        self.assertNotIn(10, horizons)                            # horizon 10 would cross d[30]: not written
        skipped = [(s["event_date"], s["horizon"], s["reason"]) for s in st["ledger_skipped"]]
        self.assertIn((d[24], 10, f"horizon crosses observed interruption from {d[30]}"), skipped)

    def test_full_run_on_a_paused_date_succeeds_and_keeps_interrupted_state_and_prior_evidence(self):
        d = self.d
        db = X.build(d, [d[25]], series_for_interrupt=None)
        X.add_interruption(db, d[25], d[24], d[26], status="closed")   # full database knows the resumption
        p = self.copy(db, "paused.db")
        st = S.run(p, "T", d[25])                                       # the paused date has no primary bar
        events = self.q(p, "SELECT status, event_date FROM state_events_valid WHERE symbol='T'")
        self.assertIn(("CANDIDATE", d[24]), events)                     # prior evidence remains
        self.assertIn((S.INTERRUPTED, d[25]), events)                   # interrupted as of the paused date
        self.assertFalse(any(s in (S.CONFIRMED, S.FAILED) for s, _ in events))
        self.assertEqual(st["as_of"], d[25])
        self.assertEqual(st["grounding_problems"], [])

    def test_paused_run_on_database_without_the_resumption_matches_the_complete_one(self):
        d = self.d
        db_full = X.build(d, [d[25]], series_for_interrupt=None)
        X.add_interruption(db_full, d[25], d[24], d[26], status="closed")
        db_part = X.build(d, [d[25]], series_for_interrupt=None)
        X.add_interruption(db_part, d[25], d[24], None, status="open")
        # the partial database holds no bars after d[24]: resumption not loaded
        conn = sqlite3.connect(db_part)
        conn.execute("DELETE FROM bars WHERE symbol='T' AND date>?", (d[24],)); conn.commit(); conn.close()
        pf = self.copy(db_full, "f.db"); pp = self.copy(db_part, "p.db")
        S.run(pf, "T", d[25]); S.run(pp, "T", d[25])
        ev_f = self.q(pf, "SELECT status, event_date FROM state_events_valid WHERE symbol='T' ORDER BY event_date")
        ev_p = self.q(pp, "SELECT status, event_date FROM state_events_valid WHERE symbol='T' ORDER BY event_date")
        self.assertEqual(ev_f, ev_p)

if __name__ == "__main__":
    unittest.main()
