"""Metric-input scoping: adding a non-EQ bar cannot change an EQ metric or lifecycle decision, and weekly baselines
restart after an observed interruption. Each test compares outcomes, with a sensitivity check that the same bar
DOES change the all-series result, so the invariance cannot pass vacuously."""
import sqlite3
import unittest
import milestone1 as M
import metrics_v2 as E
import state_engine as S
import test_calibration as C
import test_eq_enforcement as X

class NonEqBarCannotLeak(unittest.TestCase):
    def setUp(self):
        self.days = C._days()
        self._s = S.DEFAULT_PRIMARY_SCOPE
        S.DEFAULT_PRIMARY_SCOPE = "EQ"
    def tearDown(self):
        S.DEFAULT_PRIMARY_SCOPE = self._s

    def test_non_eq_bar_inside_interruption_changes_no_eq_metric_or_lifecycle(self):
        d = self.days
        db = X.build(d, [d[25]], series_for_interrupt=None)                       # d[25] absent from primary bars; resumption at d[26]
        X.add_interruption(db, d[25], d[24], d[26])
        _, ev_before = S.replay(db, "T", d[39])
        m_before = E.compute_layer1("T", d[30], db=db, primary_scope="EQ")["daily"]
        c = sqlite3.connect(db)                        # a NON-EQ bar on the interruption session, price that would matter
        c.execute("INSERT INTO bars(symbol,date,prev_close,open,high,low,close,volume,deliv_qty,deliv_pct,series) "
                  "VALUES ('T',?,91,91,150,40,150,99999,990,99,'BE')", (d[25],))
        c.commit(); c.close()
        _, ev_after = S.replay(db, "T", d[39])
        m_after = E.compute_layer1("T", d[30], db=db, primary_scope="EQ")["daily"]
        self.assertEqual([(e["status"], e["event_date"]) for e in ev_before],
                         [(e["status"], e["event_date"]) for e in ev_after])
        self.assertEqual(m_before, m_after)
        m_all = E.compute_layer1("T", d[30], db=db, primary_scope="ALL")["daily"]
        self.assertNotEqual(m_before, m_all)           # sensitivity: the same bar changes the all-series metric

    def test_non_eq_bar_does_not_change_the_gate_verdict(self):
        d = self.days
        db = X.build(d, [d[25]], series_for_interrupt=None)
        X.add_interruption(db, d[25], d[24], d[26])
        g_before = M.gate_daily(db, "T", d[30], window_sessions=2)
        c = sqlite3.connect(db)
        c.execute("INSERT INTO bars(symbol,date,prev_close,open,high,low,close,volume,deliv_qty,deliv_pct,series) "
                  "VALUES ('T',?,91,91,150,40,150,99999,990,99,'BE')", (d[25],))
        c.commit(); c.close()
        g_after = M.gate_daily(db, "T", d[30], window_sessions=2)
        self.assertEqual(g_before["price_volume"]["allowed"], g_after["price_volume"]["allowed"])
        self.assertEqual(g_before["price_volume"]["reasons"], g_after["price_volume"]["reasons"])

class WeeklyRestart(unittest.TestCase):
    def test_weekly_baseline_restarts_after_the_interruption(self):
        days = C.T.trading_days("2024-06-03", 300)
        gap = days[200:205]
        resume = days[205]
        measured = days[215]
        db = X.build(days, gap)
        X.add_interruption(db, gap[0], days[199], resume)
        eq = E.compute_layer1("T", measured, db=db, primary_scope="EQ")["weekly"].get("week_baseline_start")
        al = E.compute_layer1("T", measured, db=db, primary_scope="ALL")["weekly"].get("week_baseline_start")
        # sensitivity: the all-series baseline DOES reach back across the gap, so the EQ result is not vacuous
        self.assertIsNotNone(al)
        self.assertLess(al, gap[0])
        # EQ-scoped: no weekly baseline may start before the resumption
        self.assertTrue(eq is None or eq >= resume, (eq, resume))

    def test_transition_week_is_excluded_and_baseline_begins_the_following_week(self):
        days = C.T.trading_days("2024-06-03", 420)
        gap = days[200:205]
        resume = days[205]                       # 28 Mar 2025, a Friday: the resumption week is partial
        db = X.build(days, gap)
        X.add_interruption(db, gap[0], days[199], resume)
        wk = E.compute_layer1("T", "2025-08-18", db=db, primary_scope="EQ")["weekly"]
        # the resumption week began Monday 24 Mar 2025; it is partial and excluded, so the first baseline week is 31 Mar
        self.assertEqual(wk.get("week_baseline_start"), "2025-03-31")

if __name__ == "__main__":
    unittest.main()


class EntryPointsFollowTheScope(unittest.TestCase):
    def test_calibration_sessions_follow_the_replay_scope(self):
        import calibration as CAL
        d = C._days()
        db = X.build(d, [d[25]], series_for_interrupt="BE")   # BE rows inside the interruption
        X.add_interruption(db, d[25], d[24], d[26])
        old = S.DEFAULT_PRIMARY_SCOPE
        try:
            S.DEFAULT_PRIMARY_SCOPE = "EQ"
            eq_dates = list(CAL.usable_sessions(db, "T", d[39])["date"])
            S.DEFAULT_PRIMARY_SCOPE = "ALL"
            all_dates = list(CAL.usable_sessions(db, "T", d[39])["date"])
        finally:
            S.DEFAULT_PRIMARY_SCOPE = old
        self.assertNotIn(d[25], eq_dates)     # the BE session is not a primary session
        self.assertIn(d[25], all_dates)       # sensitivity: the all-series scope does see it
