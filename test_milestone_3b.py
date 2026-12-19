"""Ratio ordering, completeness population, unresolved sessions and quarantine symmetry.
Written before the fix."""
import unittest

import pandas as pd

import metrics_v2 as M
import test_metrics_v2 as T


class CurrentWeekVerificationFirst(unittest.TestCase):

    def test_unverified_current_week_withholds_ratios_even_with_a_full_baseline(self):
        prior = T.trading_days("2026-01-05", 120)               # verified 2026 weeks, ends on a Friday
        while pd.Timestamp(prior[-1]).dayofweek != 4:
            prior = prior[:-1]
        cur = T.trading_days("2027-01-04", 5)                    # current week: outside coverage
        rows = T.flat_rows(prior + cur, price=100.0, vol=1000.0, dq=990.0)
        w = M.compute_layer1("T", cur[-1], db=T.make_db(rows), primary_scope="ALL")["weekly"]
        self.assertGreaterEqual(w["prior_weeks_used"], 20)       # the baseline is sufficient
        self.assertEqual(w["week_status"], "unverified_calendar")
        self.assertIsNotNone(w["wtd_high"])                      # observed values are kept under WTD keys
        self.assertIsNotNone(w["wtd_close"])
        self.assertIsNone(w["week_high"])
        self.assertIsNone(w["week_close"])
        for key in ("wtd_volume_ratio", "wtd_dly_qty_ratio", "wtd_range_ratio"):
            self.assertIsNone(w[key], key)
        self.assertIsNone(w["week_volume_ratio"])
        self.assertIsNone(w["week_dly_qty_ratio"])
        self.assertIsNone(w["week_range_ratio"])
        self.assertEqual(w["week_ratio_basis"], "Unavailable: calendar unverified")


class UnresolvedSessionsInWeeks(unittest.TestCase):

    def test_unresolved_session_makes_the_week_incomplete_and_is_named(self):
        # 3 Mar 2026 (Holi) has a stored bar, so it is an unresolved session in its week
        days = [d for d in pd.bdate_range("2026-02-23", "2026-03-06").strftime("%Y-%m-%d")]
        rows = T.flat_rows(days, price=100.0, vol=1000.0, dq=990.0)
        w = M.compute_layer1("T", "2026-03-06", db=T.make_db(rows), primary_scope="ALL")["weekly"]
        self.assertEqual(w["week_status"], "incomplete_data")
        self.assertEqual(w["week_unresolved_sessions"], ["2026-03-03"])
        self.assertEqual(w["week_missing_sessions"], [])
        self.assertIn("sessions_unresolved", w["notes"])
        self.assertNotIn("unexplained_short_week", w["notes"])


class QuarantineSymmetry(unittest.TestCase):

    def test_traded_weekend_bar_is_quarantined_like_a_traded_holiday_bar(self):
        days = T.trading_days("2026-06-01", 25)
        rows = T.flat_rows(days, price=100.0, vol=1000.0, dq=990.0)
        rows.append(T.bar("2026-06-06", 100.0, 100.0, 101.0, 99.0, 100.0, 5000.0, 4950.0))   # Saturday, traded
        d = M.compute_layer1("T", "2026-06-06", db=T.make_db(rows), primary_scope="ALL")["daily"]
        self.assertEqual(d["session_type"], "unclassified_special")
        self.assertTrue(d["quarantined"])


if __name__ == "__main__":
    unittest.main()
