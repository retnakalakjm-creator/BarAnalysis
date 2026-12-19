"""Calendar reuse, prior-week diagnostics, special-session reasons, baseline provenance.
Written before the fix."""
import unittest
from unittest import mock

import pandas as pd

import metrics_v2 as M
import test_metrics_v2 as T


class CalendarResolvedOnce(unittest.TestCase):

    def test_compute_layer1_resolves_the_calendar_once(self):
        days = T.trading_days("2026-06-01", 25)
        db = T.make_db(T.flat_rows(days, price=100.0, vol=1000.0, dq=990.0))
        real = M._calendar
        with mock.patch.object(M, "_calendar", side_effect=real) as spy:
            M.compute_layer1("T", days[-1], db=db, primary_scope="ALL")
        self.assertEqual(spy.call_count, 1)


class PriorWeekDiagnostic(unittest.TestCase):

    def test_prior_week_knocked_out_by_an_unresolved_session_names_it(self):
        # week of 2 Mar 2026 holds a stored bar on 3 Mar (Holi): unresolved, not missing.
        # The following week is the one being read; its prior week is the March week.
        days = pd.bdate_range("2026-02-23", "2026-03-13").strftime("%Y-%m-%d").tolist()
        rows = T.flat_rows(days, price=100.0, vol=1000.0, dq=990.0)
        w = M.compute_layer1("T", "2026-03-13", db=T.make_db(rows), primary_scope="ALL")["weekly"]
        self.assertIsNone(w["prior_week_low"])
        self.assertTrue(any("unresolved_1" in n and "missing_0" in n for n in w["notes"]), w["notes"])


class SpecialSessionReason(unittest.TestCase):

    def test_muhurat_week_names_the_muhurat_exclusion(self):
        days = ["2024-10-28", "2024-10-29", "2024-10-30", "2024-10-31"]
        rows = T.flat_rows(days, price=100.0, vol=1000.0, dq=990.0)
        rows.append(T.bar("2024-11-01", 100.0, 100.0, 101.0, 99.0, 100.0, 10.0, 5.0))   # Muhurat, traded
        w = M.compute_layer1("T", "2024-11-01", db=T.make_db(rows), primary_scope="ALL")["weekly"]
        self.assertEqual(w["week_status"], "complete")
        self.assertEqual(w["excluded_special_sessions"], ["2024-11-01"])
        self.assertIn("special_session_excluded", w["notes"])
        self.assertNotIn("unexplained_short_week", w["notes"])


class BaselineProvenance(unittest.TestCase):

    def test_baseline_provenance_survives_withheld_ratios(self):
        prior = T.trading_days("2026-01-05", 120)
        while pd.Timestamp(prior[-1]).dayofweek != 4:
            prior = prior[:-1]
        cur = T.trading_days("2027-01-04", 5)
        rows = T.flat_rows(prior + cur, price=100.0, vol=1000.0, dq=990.0)
        w = M.compute_layer1("T", cur[-1], db=T.make_db(rows), primary_scope="ALL")["weekly"]
        self.assertEqual(w["week_ratio_basis"], "Unavailable: calendar unverified")
        self.assertIsNotNone(w["week_baseline_start"])
        self.assertIsNotNone(w["week_baseline_full_delivery_weeks"])


if __name__ == "__main__":
    unittest.main()
