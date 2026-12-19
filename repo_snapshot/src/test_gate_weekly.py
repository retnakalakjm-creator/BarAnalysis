"""Weekly gate integration on the EQ primary path: restart after an observed interruption, the resumption week,
an in-progress week, and an established baseline that does not overlap the interruption. Each test checks reasons."""
import datetime as dt
import unittest
import milestone1 as M
import metrics_v2 as E
import state_engine as S
import test_calibration as C
import test_eq_enforcement as X

def friday_at_or_after(days, i):
    """First Friday on or after index i: the last session of a complete Monday-to-Friday week."""
    for j in range(i, len(days)):
        if dt.date.fromisoformat(days[j]).weekday() == 4:
            return j
    raise ValueError("no Friday")

class WeeklyGateRestart(unittest.TestCase):
    def setUp(self):
        self.days = C.T.trading_days("2024-06-03", 420)
        self.gap = self.days[200:205]
        self.resume = self.days[205]
        self.db = X.build(self.days, self.gap)
        X.add_interruption(self.db, self.gap[0], self.days[199], self.resume)
        self._m = M.DEFAULT_PRIMARY_SCOPE; M.DEFAULT_PRIMARY_SCOPE = "EQ"
    def tearDown(self):
        M.DEFAULT_PRIMARY_SCOPE = self._m

    def test_resumption_week_is_withheld_as_a_mixed_week(self):
        g = M.gate_weekly(self.db, "T", self.resume)
        self.assertFalse(g["allowed"])
        self.assertTrue(any("overlaps this week" in r or "in progress" in r or "not established" in r
                            for r in g["reasons"]), g["reasons"])

    def test_week_in_progress_is_withheld(self):
        # a Tuesday is always mid-week: the week to date is not a complete candle, whatever the baseline
        tue = next(self.days[j] for j in range(330, len(self.days))
                   if dt.date.fromisoformat(self.days[j]).weekday() == 1)
        g = M.gate_weekly(self.db, "T", tue)
        self.assertFalse(g["allowed"])
        self.assertTrue(any("in progress" in r for r in g["reasons"]), g["reasons"])

    def test_early_post_return_week_has_no_established_baseline(self):
        # two weeks after resumption: too few complete post-return weeks for a 20-week baseline
        d = self.days[215]
        g = M.gate_weekly(self.db, "T", d)
        self.assertFalse(g["allowed"])
        self.assertTrue(any("not established" in r or "in progress" in r for r in g["reasons"]), g["reasons"])

    def test_later_week_is_allowed_and_its_baseline_starts_after_resumption(self):
        later = self.days[friday_at_or_after(self.days, 330)]   # well over 20 complete post-return weeks later
        g = M.gate_weekly(self.db, "T", later)
        self.assertTrue(g["allowed"], g["reasons"])
        bs, be = g["baseline"]
        self.assertIsNotNone(bs)
        self.assertGreaterEqual(bs, self.resume)  # restart: no baseline week before the resumption

    def test_sensitivity_all_series_baseline_would_cross_the_gap(self):
        early = self.days[friday_at_or_after(self.days, 215)]   # about two weeks after resumption
        all_wk = E.compute_layer1("T", early, db=self.db, primary_scope="ALL")["weekly"]
        eq_wk = E.compute_layer1("T", early, db=self.db, primary_scope="EQ")["weekly"]
        self.assertIsNotNone(all_wk.get("week_baseline_start"))
        self.assertLess(all_wk["week_baseline_start"], self.gap[0])   # all-series baseline crosses the gap
        self.assertIsNone(eq_wk.get("week_baseline_start"))            # EQ restart: no baseline yet

if __name__ == "__main__":
    unittest.main()
