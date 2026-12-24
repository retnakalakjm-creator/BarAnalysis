"""Milestone 3 (R3) and the two carried-forward cases: calendar consistency. Written before the fix.

Rule under test: a stored bar on a date that either calendar source lists as a holiday is a
session, classified unresolved_special and surfaced for investigation. A holiday with no stored
bar remains a holiday. Every part of the engine uses the same effective calendar.
"""
import unittest

import pandas as pd

import metrics_v2 as M
import test_metrics_v2 as T


def weekday_bars(start, end, skip=()):
    days = [d for d in pd.bdate_range(start, end).strftime("%Y-%m-%d") if d not in skip]
    return T.flat_rows(days, price=100.0, vol=1000.0, dq=990.0)


class StoredBarOverridesHoliday(unittest.TestCase):

    def test_static_holiday_with_stored_bar_is_unresolved_special(self):
        rows = weekday_bars("2026-01-05", "2026-01-30")          # 26 Jan 2026 is a static holiday
        db = T.make_db(rows)
        d = M.compute_layer1("T", "2026-01-26", db=db, primary_scope="ALL")["daily"]
        self.assertEqual(d["session_type"], "unresolved_special")
        self.assertTrue(d["special_session"])
        self.assertIn("stored_bar_on_holiday_unresolved", d["notes"])
        self.assertIn("2026-01-26", M.compute_layer1("T", "2026-01-27", db=db, primary_scope="ALL")["provenance"]["calendar_conflicts"])

    def test_table_holiday_with_stored_bar_gets_the_same_treatment(self):
        rows = weekday_bars("2026-01-05", "2026-01-30")
        db = T.make_db(rows, holidays=["2026-01-14"])            # manual mark on a traded day
        d = M.compute_layer1("T", "2026-01-14", db=db, primary_scope="ALL")["daily"]
        self.assertEqual(d["session_type"], "unresolved_special")
        self.assertIn("2026-01-14", M.compute_layer1("T", "2026-01-15", db=db, primary_scope="ALL")["provenance"]["calendar_conflicts"])

    def test_holiday_with_no_stored_bar_remains_a_holiday(self):
        # 3 Mar 2026 (Holi) is a static holiday; its week has no special session, so it closes on Friday
        rows = weekday_bars("2026-02-23", "2026-03-06", skip=("2026-03-03",))
        db = T.make_db(rows)
        w = M.compute_layer1("T", "2026-03-06", db=db, primary_scope="ALL")["weekly"]
        self.assertEqual(w["week_status"], "complete")
        self.assertEqual(w["week_missing_sessions"], [])
        self.assertIn("2026-03-03", w["holidays_in_week"])

    def test_day_after_unresolved_bar_uses_it_as_provisional_reference(self):
        rows = weekday_bars("2026-01-05", "2026-01-30")
        db = T.make_db(rows)
        d = M.compute_layer1("T", "2026-01-27", db=db, primary_scope="ALL")["daily"]
        self.assertEqual(d["prev_stored_session"], "2026-01-26")
        self.assertTrue(d["reference_provisional"])


class SundaySpecialSessionCompleteness(unittest.TestCase):

    def test_friday_reading_is_not_complete_while_the_sunday_special_session_is_pending(self):
        rows = weekday_bars("2026-11-02", "2026-11-06")          # Mon to Fri stored; Muhurat (Sun 8 Nov) not yet
        db = T.make_db(rows)
        w = M.compute_layer1("T", "2026-11-06", db=db, primary_scope="ALL")["weekly"]
        self.assertEqual(w["week_status"], "week to date")
        self.assertNotEqual(w["week_status"], "complete")

    def test_sunday_special_session_stored_completes_the_week(self):
        rows = weekday_bars("2026-11-02", "2026-11-06")
        rows.append(T.bar("2026-11-08", 100.0, 100.0, 101.0, 99.0, 100.0, 1000.0, 990.0))   # consistent with the flat series
        db = T.make_db(rows)
        w = M.compute_layer1("T", "2026-11-08", db=db, primary_scope="ALL")["weekly"]
        self.assertEqual(w["week_status"], "complete")
        self.assertEqual(w["week_missing_sessions"], [])


class CalendarCoverageFlag(unittest.TestCase):

    def test_week_inside_coverage_is_verified(self):
        rows = weekday_bars("2026-01-05", "2026-01-30", skip=("2026-01-26",))
        w = M.compute_layer1("T", "2026-01-30", db=T.make_db(rows), primary_scope="ALL")["weekly"]
        self.assertTrue(w["week_calendar_verified"])

    def test_week_outside_coverage_is_flagged_unverified(self):
        rows = weekday_bars("2027-01-04", "2027-01-08")
        w = M.compute_layer1("T", "2027-01-08", db=T.make_db(rows), primary_scope="ALL")["weekly"]
        self.assertFalse(w["week_calendar_verified"])
        self.assertIn("calendar_unverified", w["notes"])


if __name__ == "__main__":
    unittest.main()
