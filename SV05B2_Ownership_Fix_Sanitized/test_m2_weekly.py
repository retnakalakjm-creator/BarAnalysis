"""Milestone 2 (R1, R2): weekly completeness and prior-week validity. Written before the fix."""
import unittest

import pandas as pd

import metrics_v2 as M

from unittest import mock as _mock
import functools as _functools

SYNTHETIC_COVERAGE = frozenset({2024, 2025, 2026, 2027})   # explicit test calendar for 2027 fixtures


def synthetic_calendar(fn):
    """Run one synthetic test with an explicit calendar that covers 2027. The production
    calendar is unchanged. These fixtures are synthetic, not NSE data."""
    @_functools.wraps(fn)
    def wrapper(self):
        with _mock.patch.object(M, "COVERAGE_YEARS", SYNTHETIC_COVERAGE):
            return fn(self)
    return wrapper

import test_metrics_v2 as T


def _weeks_db(cur_offsets, drop_prev_tuesday=False):
    prior = T.trading_days("2027-01-04", 120)                     # full weeks, no holidays in 2027
    while pd.Timestamp(prior[-1]).dayofweek != 4:   # end on a Friday: the prior week is complete
        prior = prior[:-1]
    last = pd.Timestamp(prior[-1])
    cur_mon = last - pd.Timedelta(days=int(last.dayofweek)) + pd.Timedelta(days=7)
    cur = [(cur_mon + pd.Timedelta(days=k)).strftime("%Y-%m-%d") for k in cur_offsets]
    prev_mon = cur_mon - pd.Timedelta(days=7)
    prev_tue = (prev_mon + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    rows = T.flat_rows(prior + cur, price=100.0, vol=1000.0, dq=990.0)
    if drop_prev_tuesday:
        rows = [r for r in rows if r[1] != prev_tue]
    return T.make_db(rows), cur[-1], cur_mon


class WeeklyCompleteness(unittest.TestCase):

    @synthetic_calendar
    def test_missing_tuesday_is_not_a_complete_week(self):
        # Monday, Wednesday, Thursday, Friday stored; Tuesday missing; reported on Friday
        db, fri, _ = _weeks_db(cur_offsets=[0, 2, 3, 4])
        w = M.compute_layer1("T", fri, db=db, primary_scope="ALL")["weekly"]
        self.assertNotEqual(w["week_status"], "complete")
        self.assertEqual(w["week_status"], "incomplete_data")
        self.assertEqual(len(w["week_missing_sessions"]), 1)

    @synthetic_calendar
    def test_prior_week_with_a_missing_session_is_not_a_structural_reference(self):
        db, fri, cur_mon = _weeks_db(cur_offsets=[0, 1, 2, 3, 4], drop_prev_tuesday=True)
        w = M.compute_layer1("T", fri, db=db, primary_scope="ALL")["weekly"]
        self.assertEqual(w["week_status"], "complete")
        self.assertIsNone(w["prior_week_low"])
        self.assertIsNone(w["breached_prior_week_low"])
        self.assertTrue(any(n.startswith("prior_week_incomplete") for n in w["notes"]))


    @synthetic_calendar
    def test_legitimately_shortened_prior_week_remains_a_reference(self):
        # prior week: Wednesday to Friday are holidays (listed in the holidays table), so the week is complete
        prior = T.trading_days("2027-01-04", 120)
        while pd.Timestamp(prior[-1]).dayofweek != 4:
            prior = prior[:-1]
        last = pd.Timestamp(prior[-1])
        prev_mon = last - pd.Timedelta(days=4)
        hol = [(prev_mon + pd.Timedelta(days=k)).strftime("%Y-%m-%d") for k in (2, 3, 4)]
        prior = [d for d in prior if d not in hol]
        cur_mon = last + pd.Timedelta(days=3)
        cur = [(cur_mon + pd.Timedelta(days=k)).strftime("%Y-%m-%d") for k in range(5)]
        rows = T.flat_rows(prior + cur, price=100.0, vol=1000.0, dq=990.0)
        db = T.make_db(rows, holidays=hol)
        w = M.compute_layer1("T", cur[-1], db=db, primary_scope="ALL")["weekly"]
        self.assertEqual(w["week_status"], "complete")
        self.assertIsNotNone(w["prior_week_low"])
        self.assertNotIn("incomplete_week_data", w["notes"])

    @synthetic_calendar
    def test_absent_prior_week_is_named_with_its_expected_sessions(self):
        # data starts on the Monday of the current week, so the prior week has no rows at all
        cur = T.trading_days("2027-01-04", 120)
        last = pd.Timestamp(cur[-1])
        cur_mon = last - pd.Timedelta(days=int(last.dayofweek))
        days = [(cur_mon + pd.Timedelta(days=k)).strftime("%Y-%m-%d") for k in range(5)]
        db = T.make_db(T.flat_rows(days, price=100.0, vol=1000.0, dq=990.0))
        w = M.compute_layer1("T", days[-1], db=db, primary_scope="ALL")["weekly"]
        self.assertIsNone(w["prior_week_low"])
        prev_mon = (cur_mon - pd.Timedelta(days=7)).strftime("%Y-%m-%d")
        self.assertIn(f"prior_week_missing_{prev_mon}_expected_5", w["notes"])

if __name__ == "__main__":
    unittest.main()
