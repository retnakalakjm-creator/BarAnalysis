"""EQ-only flow (rev 3.11): default EQ ingestion, evidence-backed interruptions, same-day alternates, resumption,
baseline restart in the gate, and INTERRUPTED lifecycle in replay. Each test checks the outcome and the reason."""
import os, shutil, sqlite3, tempfile, unittest
import milestone1 as M
import state_engine as S
import test_milestone1 as B
import test_calibration as C
import datetime as dt

class EqBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = os.path.join(self.tmp, "w.db")
        B.legacy_db(self.db)
        M.migrate_schema(self.db)
        self._scope = M.DEFAULT_PRIMARY_SCOPE
        self._sscope = S.DEFAULT_PRIMARY_SCOPE
        M.DEFAULT_PRIMARY_SCOPE = "EQ"
        S.DEFAULT_PRIMARY_SCOPE = "EQ"
    def tearDown(self):
        M.DEFAULT_PRIMARY_SCOPE = self._scope
        S.DEFAULT_PRIMARY_SCOPE = self._sscope
        shutil.rmtree(self.tmp, ignore_errors=True)
    def q(self, sql, args=()):
        c = sqlite3.connect(self.db); r = c.execute(sql, args).fetchall(); c.close(); return r
    def ing(self, sym, date, series="EQ", dq="500", dp="50.00", vol=1000, label=None):
        src = dt.date.fromisoformat(date).strftime("%d-%b-%Y")
        f = B.write_src(os.path.join(self.tmp, f"{label or sym+date+series}.csv"),
                        [B.src_row(sym, series, src, 100, vol=vol, dq=dq, dp=dp)])
        return M.ingest_file(self.db, f, label or (sym + date + series))

class DefaultEqOnly(EqBase):
    def test_non_eq_row_is_not_stored_in_primary_bars(self):
        self.ing("DIA", "2026-03-02", "EQ")
        self.ing("DIA", "2026-03-04", "BE", dq="-", dp="-")
        self.assertEqual(self.q("SELECT COUNT(*) FROM bars WHERE symbol='DIA' AND series='BE'")[0][0], 0)
        self.assertEqual(self.q("SELECT COUNT(*) FROM non_eq_observations WHERE symbol='DIA' AND series='BE'")[0][0], 1)

    def test_non_eq_observation_creates_open_interruption_with_cause(self):
        self.ing("DIA", "2026-03-02", "EQ")
        self.ing("DIA", "2026-03-04", "BE", dq="-", dp="-")
        r = self.q("SELECT observed_series, first_non_eq_session, last_eq_before, first_eq_after, status, cause "
                   "FROM series_interruptions WHERE symbol='DIA'")
        self.assertEqual(r, [("BE", "2026-03-04", "2026-03-02", None, "open", "observed_non_eq_series:BE")])

class InterruptionRule(EqBase):
    def test_absent_eq_row_alone_is_not_an_interruption(self):
        self.ing("GAP", "2026-03-02", "EQ")
        self.ing("GAP", "2026-03-04", "EQ")                  # 3 Mar is a holiday; 4 Mar present, no BE observed
        self.assertEqual(self.q("SELECT COUNT(*) FROM series_interruptions WHERE symbol='GAP'")[0][0], 0)

class SimultaneousSeries(EqBase):
    def test_eq_and_non_eq_same_session_keep_eq_primary_and_record_alternate(self):
        self.ing("IIF", "2026-03-10", "EQ")
        self.ing("IIF", "2026-03-10", "T0", dq="5000", dp="100.00")
        self.assertEqual(self.q("SELECT series FROM bars WHERE symbol='IIF' AND date='2026-03-10'")[0][0], "EQ")
        self.assertEqual(self.q("SELECT COUNT(*) FROM series_interruptions WHERE symbol='IIF'")[0][0], 0)
        self.assertEqual(self.q("SELECT COUNT(*) FROM same_day_alternates WHERE symbol='IIF' AND status='under_review'")[0][0], 1)

    def test_same_day_alternate_withholds_its_session_in_the_gate(self):
        for d in ["2026-03-06", "2026-03-09"]:
            self.ing("IIF2", d, "EQ")
        self.ing("IIF2", "2026-03-10", "EQ")
        self.ing("IIF2", "2026-03-10", "T0", dq="5000", dp="100.00")
        g = M.gate_daily(self.db, "IIF2", "2026-03-10", window_sessions=2)
        self.assertFalse(g["price_volume"]["allowed"])
        self.assertTrue(any("same-day alternate series under review on 2026-03-10" in r
                            for r in g["price_volume"]["reasons"]), g["price_volume"]["reasons"])

class ResumptionAndRestart(EqBase):
    def _series(self):
        # EQ 2 Mar, BE 4 and 5 Mar, EQ resumes 6 Mar; 9 and 10 Mar EQ
        self.ing("RES", "2026-03-02", "EQ")
        self.ing("RES", "2026-03-04", "BE", dq="-", dp="-")
        self.ing("RES", "2026-03-05", "BE", dq="-", dp="-")
        for d in ["2026-03-06", "2026-03-09", "2026-03-10"]:
            self.ing("RES", d, "EQ")

    def test_resumption_closes_the_interruption(self):
        self._series()
        r = self.q("SELECT last_eq_before, first_eq_after, status FROM series_interruptions WHERE symbol='RES'")
        self.assertEqual(r, [("2026-03-02", "2026-03-06", "closed")])

    def test_baseline_overlapping_the_interruption_is_withheld(self):
        self._series()
        g = M.gate_daily(self.db, "RES", "2026-03-09", window_sessions=2)   # baseline 6 and 5 Mar: includes BE 5 Mar
        self.assertFalse(g["price_volume"]["allowed"])
        self.assertTrue(any("interruption from 2026-03-04 overlaps" in r for r in g["price_volume"]["reasons"]),
                        g["price_volume"]["reasons"])

    def test_baseline_entirely_after_resumption_is_not_withheld_by_the_interruption(self):
        self._series()
        g = M.gate_daily(self.db, "RES", "2026-03-10", window_sessions=2)   # baseline 9 and 6 Mar, both after resumption
        self.assertFalse(any("interruption" in r for r in g["price_volume"]["reasons"]), g["price_volume"]["reasons"])

class InterruptedLifecycle(unittest.TestCase):
    def test_candidate_spanning_an_observed_interruption_is_interrupted_with_no_outcome(self):
        days = C._days()
        db = C._db(days, [])
        # interruption begins the session after the candidate opens and resumes at days[26]
        M.migrate_schema(db)
        c = sqlite3.connect(db)
        c.execute("""INSERT INTO series_interruptions(symbol, observed_series, first_non_eq_session, last_eq_before,
                     first_eq_after, status, cause, source_run_id) VALUES ('T','BE',?,?,?,'closed','test','t')""",
                  (days[25], days[24], days[26]))
        c.commit(); c.close()
        state, events = S.replay(db, "T", days[39], primary_scope="ALL")   # synthetic fixture: no series labels
        statuses = [e["status"] for e in events]
        self.assertIn(S.INTERRUPTED, statuses)
        self.assertNotIn(S.CONFIRMED, statuses)
        self.assertNotIn(S.FAILED, statuses)

if __name__ == "__main__":
    unittest.main()
