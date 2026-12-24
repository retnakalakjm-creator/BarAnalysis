"""Calendar provenance and eligibility, written before the fix.

holiday_table_conflicts is table-specific. calendar_conflicts covers both sources.
Weeks outside verified calendar coverage: observed prices may be shown, but the week is not
verified, cannot be a structural reference, and cannot enter a weekly baseline.
"""
import unittest

import pandas as pd

import metrics_v2 as M
import test_metrics_v2 as T


def weekday_bars(start, end, skip=()):
    days = [d for d in pd.bdate_range(start, end).strftime("%Y-%m-%d") if d not in skip]
    return T.flat_rows(days, price=100.0, vol=1000.0, dq=990.0)


class ProvenanceSplit(unittest.TestCase):

    def test_static_conflict_is_not_reported_as_table_conflict(self):
        # 15 Jan 2026 is a static holiday too (NSE/CMTR/72260): it has no bar in this fixture, so it is skipped
        db = T.make_db(weekday_bars("2026-01-05", "2026-01-30", skip=("2026-01-15",)))   # 26 Jan: static holiday with a bar
        p = M.compute_layer1("T", "2026-01-27", db=db, primary_scope="ALL")["provenance"]
        self.assertEqual(p["holiday_table_conflicts"], [])
        self.assertEqual(p["calendar_conflicts"], ["2026-01-26"])

    def test_table_conflict_is_reported_as_table_conflict(self):
        db = T.make_db(weekday_bars("2026-01-05", "2026-01-30"), holidays=["2026-01-14"])
        p = M.compute_layer1("T", "2026-01-15", db=db, primary_scope="ALL")["provenance"]
        self.assertEqual(p["holiday_table_conflicts"], ["2026-01-14"])
        self.assertIn("2026-01-14", p["calendar_conflicts"])


class UnverifiedCalendarEligibility(unittest.TestCase):

    def _two_2027_weeks(self):
        days = T.trading_days("2027-01-04", 10)                 # two full 2027 weeks
        return T.make_db(T.flat_rows(days, price=100.0, vol=1000.0, dq=990.0)), days[-1]

    def test_unverified_week_is_not_verified_complete(self):
        db, last = self._two_2027_weeks()
        w = M.compute_layer1("T", last, db=db, primary_scope="ALL")["weekly"]
        self.assertFalse(w["week_calendar_verified"])
        self.assertEqual(w["week_status"], "unverified_calendar")
        self.assertIsNotNone(w["wtd_high"])                     # observed prices may still be shown, under wtd_ names

    def test_unverified_prior_week_is_not_a_structural_reference(self):
        db, last = self._two_2027_weeks()
        w = M.compute_layer1("T", last, db=db, primary_scope="ALL")["weekly"]
        self.assertIsNone(w["prior_week_low"])
        self.assertIsNone(w["breached_prior_week_low"])
        self.assertTrue(any(n.startswith("prior_week_unverified_calendar") for n in w["notes"]))

    def test_unverified_weeks_do_not_enter_the_baseline(self):
        db, last = self._two_2027_weeks()
        w = M.compute_layer1("T", last, db=db, primary_scope="ALL")["weekly"]
        self.assertEqual(w["prior_weeks_used"], 0)

    def test_week_crossing_the_coverage_boundary_is_unverified(self):
        # the week of Mon 28 Dec 2026 runs into 2027, which is outside coverage
        rows = T.flat_rows(["2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31"], price=100.0, vol=1000.0, dq=990.0)
        w = M.compute_layer1("T", "2026-12-31", db=T.make_db(rows), primary_scope="ALL")["weekly"]
        self.assertFalse(w["week_calendar_verified"])


if __name__ == "__main__":
    unittest.main()
