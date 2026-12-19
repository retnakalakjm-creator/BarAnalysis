"""Regression fixtures for metrics_v2.py.

Each test builds a small synthetic database inside a temporary folder, so the suite
runs on any PC without market data. Expected values are written out by hand.

Run:   python -m unittest -v test_metrics_v2
Optional real-data check: set VSA_DB=path\\to\\vsa.db before running.

Two tests are marked expectedFailure. They document open defects (P1-1 and P1-5),
so the suite stays green now and turns red the moment a fix changes behaviour.
"""
import json
import os
import sqlite3
import tempfile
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

SCHEMA = ("CREATE TABLE bars (symbol TEXT, date TEXT, prev_close REAL, open REAL, high REAL, "
          "low REAL, close REAL, volume REAL, deliv_qty REAL, deliv_pct REAL, "
          "PRIMARY KEY (symbol, date))")


def make_db(rows, holidays=None, *, series_aware=True):
    """Synthetic ordinary-equity rows are explicitly EQ; opt out for legacy-schema tests."""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    c = sqlite3.connect(path)
    c.execute(SCHEMA)
    c.executemany("INSERT INTO bars VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
    if series_aware:
        c.execute("ALTER TABLE bars ADD COLUMN series TEXT DEFAULT 'EQ'")
        # Synthetic EQ histories explicitly have no observed interruption.
        c.execute("""CREATE TABLE series_interruptions (
            interruption_id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, observed_series TEXT,
            first_non_eq_session TEXT, last_eq_before TEXT, first_eq_after TEXT, status TEXT,
            cause TEXT, source_run_id TEXT)""")
    if holidays is not None:
        c.execute("CREATE TABLE holidays (date TEXT PRIMARY KEY)")
        c.executemany("INSERT INTO holidays VALUES (?)", [(h,) for h in holidays])
    c.commit()
    c.close()
    return path


def bar(d, prev, o, h, l, c, vol, dq, sym="T"):
    dp = dq / vol * 100 if (vol and dq is not None) else None
    return (sym, d, prev, o, h, l, c, vol, dq, dp)


def trading_days(start, n):
    """n consecutive trading days (weekdays, not calendar holidays, not Muhurat)."""
    out, d = [], pd.Timestamp(start)
    while len(out) < n:
        s = d.strftime("%Y-%m-%d")
        if d.dayofweek < 5 and s not in M.HOLIDAYS_ALL and s not in M.SPECIAL_SESSIONS:
            out.append(s)
        d += pd.Timedelta(days=1)
    return out


def flat_rows(days, price=100.0, vol=1000.0, dq=990.0):
    rows, prev = [], price
    for s in days:
        rows.append(bar(s, prev, prev, prev + 1, prev - 1, prev, vol, dq))
    return rows


class DailyFixtures(unittest.TestCase):

    # --- Muhurat, previous-session reference ---------------------------------
    def test_muhurat_stored_gaps_use_both_references(self):
        rows = [bar("2024-10-31", 200.0, 200, 202, 199, 201.0, 1000, 500),
                bar("2024-11-01", 201.0, 201, 201.5, 200.5, 201.2, 10, 5),
                bar("2024-11-04", 201.2, 202, 204, 201, 203, 1100, 600)]
        r = M.compute_layer1("T", "2024-11-04", db=make_db(rows), primary_scope="ALL")["daily"]
        # decision: direction and gap use the immediately previous trading session (1 Nov Muhurat, 201.2)
        self.assertEqual(r["direction"], "advanced")
        self.assertEqual(r["previous_normal_session"], "2024-10-31")
        self.assertEqual(r["intervening_special_sessions"], ["2024-11-01"])
        self.assertAlmostEqual(r["gap_pct"], (202 - 201.2) / 201.2 * 100, places=9)
        self.assertAlmostEqual(r["gap_vs_exchange_prev_close_pct"], (202 - 201.2) / 201.2 * 100, places=9)
        self.assertFalse(r["quarantined"])
        self.assertIsNone(r["known_special_session_not_stored"])

    def test_muhurat_absent_routes_to_known_special_note(self):
        rows = [bar("2024-10-31", 200.0, 200, 202, 199, 201.0, 1000, 500),
                bar("2024-11-04", 201.2, 202, 204, 201, 203, 1100, 600)]
        r = M.compute_layer1("T", "2024-11-04", db=make_db(rows), primary_scope="ALL")["daily"]
        self.assertEqual(r["known_special_session_not_stored"], "2024-11-01")
        self.assertIn("known_special_session_not_stored", r["notes"])
        self.assertNotIn("previous_session_missing", r["notes"])
        # decision (direction uses the immediately previous trading session, no fallback):
        # the Muhurat is not stored, so the return is withheld rather than taken from 31 Oct
        self.assertIsNone(r["direction"])
        self.assertIn("return_reference_missing", r["notes"])
        self.assertEqual(r["previous_normal_session"], "2024-10-31")     # context survives
        self.assertIsNone(r["gap_vs_exchange_prev_close_pct"])
        self.assertEqual(r["intervening_special_sessions"], ["2024-11-01"])
        self.assertFalse(r["quarantined"])

    def test_muhurat_day_itself_suppresses_derived_fields(self):
        rows = [bar("2024-10-31", 200.0, 200, 202, 199, 201.0, 1000, 500),
                bar("2024-11-01", 201.0, 201, 201.5, 200.5, 201.2, 10, 5)]
        r = M.compute_layer1("T", "2024-11-01", db=make_db(rows), primary_scope="ALL")["daily"]
        self.assertEqual(r["session_type"], "muhurat")
        self.assertIsNone(r["volume_ratio"])
        self.assertIsNone(r["direction"])
        self.assertIn("special_session_suppressed", r["notes"])
        self.assertEqual(r["open"], 201)          # raw facts are kept
        self.assertEqual(r["close"], 201.2)

    # --- holidays and calendar -------------------------------------------------
    def test_stored_holiday_bar_is_classified_and_excluded(self):
        rows = [bar("2025-10-20", 199.0, 200, 202, 199, 201.0, 1000, 500),
                bar("2025-10-21", 201.0, 201, 201.5, 200.5, 201.2, 10, 5),
                bar("2025-10-22", 201.2, 202, 203, 201, 202.5, 900, 400)]
        db = make_db(rows)
        h = M.compute_layer1("T", "2025-10-22", db=db, primary_scope="ALL")["daily"]
        self.assertEqual(h["session_type"], "unresolved_special")   # milestone 3: a stored bar is a session to investigate
        self.assertTrue(h["quarantined"])
        self.assertIn("stored_bar_on_holiday_unresolved", h["notes"])

    def test_day_after_stored_holiday_uses_last_normal_session(self):
        rows = [bar("2025-10-20", 199.0, 200, 202, 199, 201.0, 1000, 500),
                bar("2025-10-21", 201.0, 201, 201.5, 200.5, 201.2, 10, 5),
                bar("2025-10-22", 201.2, 202, 203, 201, 202.5, 900, 400),
                bar("2025-10-23", 202.5, 203, 205, 202, 204, 1100, 600)]   # prev close = the 22 Oct close
        r = M.compute_layer1("T", "2025-10-23", db=make_db(rows), primary_scope="ALL")["daily"]
        self.assertEqual(r["previous_normal_session"], "2025-10-20")
        self.assertEqual(r["intervening_special_sessions"], ["2025-10-21"])
        self.assertEqual(r["direction"], "advanced")

    def test_day_after_holiday_is_not_reported_missing(self):
        rows = [bar("2025-04-11", 99.0, 100, 102, 99, 101, 1000, 500),
                bar("2025-04-15", 101.0, 101, 103, 100, 102.5, 1200, 600)]
        r = M.compute_layer1("T", "2025-04-15", db=make_db(rows), primary_scope="ALL")["daily"]
        self.assertEqual(r["previous_normal_session"], "2025-04-11")
        self.assertNotIn("previous_session_missing", r["notes"])
        self.assertEqual(r["direction"], "advanced")
        self.assertTrue(r["calendar_covered"])

    def test_outside_calendar_coverage_is_flagged_not_missing(self):
        rows = [bar("2023-04-28", 99.0, 100, 101, 99, 100, 1000, 500),
                bar("2023-05-02", 100.0, 100, 102, 99.5, 101, 1000, 500)]
        r = M.compute_layer1("T", "2023-05-02", db=make_db(rows), primary_scope="ALL")["daily"]
        self.assertFalse(r["calendar_covered"])
        self.assertIn("calendar_unverified", r["notes"])
        self.assertNotIn("previous_session_missing", r["notes"])
        self.assertIsNone(r["missing_sessions"])
        self.assertIsNone(r["direction"])                 # P0-4: no returns without a verified calendar
        self.assertIsNone(r["close_to_close_pct"])
        self.assertIsNone(r["gap_pct"])

    # --- validity gates ----------------------------------------------------------
    def test_previous_close_mismatch_quarantines(self):
        rows = [bar("2026-09-23", 99, 100, 101, 99, 100, 1000, 500),
                bar("2026-09-24", 100, 100, 101, 99, 99.5, 1000, 500),
                bar("2026-09-25", 49.5, 50, 51, 49, 50, 1000, 500)]     # file prev close halved
        r = M.compute_layer1("T", "2026-09-25", db=make_db(rows), primary_scope="ALL")["daily"]
        self.assertTrue(r["quarantined"])
        self.assertIn("prev_close_mismatch", r["notes"])
        self.assertIsNone(r["direction"])

    def test_close_outside_range_is_invalid(self):
        rows = [bar("2026-09-23", 99, 100, 101, 99, 100, 1000, 500),
                bar("2026-09-24", 100, 100, 101, 99, 102, 1000, 500)]   # close above high
        r = M.compute_layer1("T", "2026-09-24", db=make_db(rows), primary_scope="ALL")["daily"]
        self.assertFalse(r["ohlc_valid"])
        self.assertTrue(r["quarantined"])
        self.assertIsNone(r["close_location_pct"])

    def test_narrow_range_gives_no_close_location(self):
        rows = [bar("2026-09-23", 99, 100, 101, 99, 100, 1000, 500),
                bar("2026-09-24", 100, 100, 100.1, 100.0, 100.05, 1000, 500)]
        r = M.compute_layer1("T", "2026-09-24", db=make_db(rows), primary_scope="ALL")["daily"]
        self.assertIsNone(r["close_location_pct"])
        self.assertIn("narrow_range_no_close_location", r["notes"])

    def test_zero_range_bar_is_flagged(self):
        rows = [bar("2026-09-23", 99, 100, 101, 99, 100, 1000, 500),
                bar("2026-09-24", 100, 100, 100, 100, 100, 1000, 500)]
        r = M.compute_layer1("T", "2026-09-24", db=make_db(rows), primary_scope="ALL")["daily"]
        self.assertTrue(r["zero_range_bar"])
        self.assertIsNone(r["close_location_pct"])

    # --- delivery ------------------------------------------------------------------
    def test_pinned_delivery_gives_no_zscore(self):
        days = trading_days("2026-06-01", 25)
        db = make_db(flat_rows(days, dq=990.0))            # delivery exactly 99% every day
        r = M.compute_layer1("T", days[-1], db=db, primary_scope="ALL")["daily"]
        self.assertIsNone(r["dly_pct_zscore"])
        self.assertIn("delivery_low_variance_no_zscore", r["notes"])

    @synthetic_calendar
    def test_short_history_still_reports_raw_facts(self):
        days = trading_days("2026-06-01", 5)
        r = M.compute_layer1("T", days[-1], db=make_db(flat_rows(days)), primary_scope="ALL")["daily"]
        self.assertIsNotNone(r["dly_pct"])                 # raw delivery, no baseline needed
        self.assertIsNone(r["volume_ratio"])
        self.assertIsNotNone(r["close"])

    # --- weekly ----------------------------------------------------------------------
    def _weekly_db(self, drop_delivery_on=None):
        prior = trading_days("2027-01-04", 120)              # about 24 full weeks, volume 1000
        while pd.Timestamp(prior[-1]).dayofweek != 4:   # end on a Friday: the prior week is complete
            prior = prior[:-1]
        last = pd.Timestamp(prior[-1])
        cur_mon = last - pd.Timedelta(days=int(last.dayofweek)) + pd.Timedelta(days=7)
        cur = [cur_mon.strftime("%Y-%m-%d"), (cur_mon + pd.Timedelta(days=1)).strftime("%Y-%m-%d")]
        rows = flat_rows(prior + cur, vol=1000.0, dq=990.0)
        if drop_delivery_on:
            rows = [(r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], None, None)
                    if r[1] == drop_delivery_on else r for r in rows]
        wed = (cur_mon + pd.Timedelta(days=2)).strftime("%Y-%m-%d")
        holidays = [wed, (cur_mon + pd.Timedelta(days=3)).strftime("%Y-%m-%d"),
                    (cur_mon + pd.Timedelta(days=4)).strftime("%Y-%m-%d")]
        return make_db(rows, holidays=holidays), cur[1]

    @synthetic_calendar
    def test_short_complete_week_uses_per_session_volume(self):
        db, tue = self._weekly_db()
        w = M.compute_layer1("T", tue, db=db, primary_scope="ALL")["weekly"]
        self.assertEqual(w["week_status"], "complete")
        self.assertEqual(w["week_sessions"], 2)
        self.assertAlmostEqual(w["week_volume_ratio"], 1.0, places=9)
        self.assertIn("holiday_shortened_week", w["notes"])

    @synthetic_calendar
    def test_partial_delivery_reports_coverage(self):
        prior = trading_days("2027-01-04", 120)
        while pd.Timestamp(prior[-1]).dayofweek != 4:   # end on a Friday: the prior week is complete
            prior = prior[:-1]
        last = pd.Timestamp(prior[-1])
        cur_mon = last - pd.Timedelta(days=int(last.dayofweek)) + pd.Timedelta(days=7)
        mon, tue = cur_mon.strftime("%Y-%m-%d"), (cur_mon + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        rows = flat_rows(prior + [mon, tue], vol=1000.0, dq=990.0)
        rows = [(r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], None, None) if r[1] == tue else r
                for r in rows]
        holidays = [(cur_mon + pd.Timedelta(days=k)).strftime("%Y-%m-%d") for k in (2, 3, 4)]
        db = make_db(rows, holidays=holidays)
        w = M.compute_layer1("T", tue, db=db, primary_scope="ALL")["weekly"]
        self.assertEqual(w["week_delivery_sessions"], 1)
        self.assertIn("delivery_partial", w["notes"])
        self.assertAlmostEqual(w["week_dly_pct"], 99.0, places=9)

    def test_weekly_break_is_not_reported_as_short_baseline(self):
        prior = trading_days("2026-01-05", 120)           # inside the covered calendar
        while pd.Timestamp(prior[-1]).dayofweek != 4:   # end on a Friday: the prior week is complete
            prior = prior[:-1]
        last = pd.Timestamp(prior[-1])
        cur_mon = last - pd.Timedelta(days=int(last.dayofweek)) + pd.Timedelta(days=7)
        mon, tue = cur_mon.strftime("%Y-%m-%d"), (cur_mon + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        rows = flat_rows(prior + [mon, tue], vol=1000.0, dq=990.0)
        k = len(prior) - 60                       # a corporate-action break about 12 weeks back
        r = rows[k]
        rows[k] = (r[0], r[1], r[2] / 2, r[3], r[4], r[5], r[6], r[7], r[8], r[9])
        holidays = [(cur_mon + pd.Timedelta(days=j)).strftime("%Y-%m-%d") for j in (2, 3, 4)]
        w = M.compute_layer1("T", tue, db=make_db(rows, holidays=holidays), primary_scope="ALL")["weekly"]
        self.assertIn("baseline_spans_corporate_action", w["notes"])
        self.assertNotIn("short_week_baseline_20_of_20", w["notes"])
        self.assertNotIn("short_week_baseline_0_of_20", w["notes"])
        self.assertIn("corporate-action", w["week_ratio_basis"])
        self.assertIsNone(w["week_volume_ratio"])

    def test_file_delivery_pct_mismatch_is_flagged(self):
        days = trading_days("2026-06-01", 25)
        rows = flat_rows(days, vol=1000.0, dq=900.0)                 # recomputed delivery 90%
        last = rows[-1]
        rows[-1] = (last[0], last[1], last[2], last[3], last[4], last[5], last[6], last[7], last[8], 99.0)
        r = M.compute_layer1("T", days[-1], db=make_db(rows), primary_scope="ALL")["daily"]
        self.assertTrue(r["delivery_pct_mismatch"])
        self.assertIn("delivery_pct_mismatch", r["notes"])

    def test_direct_calls_return_plain_values(self):
        days = trading_days("2026-06-01", 25)
        db = make_db(flat_rows(days))
        import sqlite3 as _s
        with _s.connect(db) as c:
            c.row_factory = _s.Row
            df = M.load_bars("T", days[-1], db, primary_scope="ALL")
        d = M.daily_metrics(df)
        w = M.weekly_metrics(df)
        json.dumps(d)                                                # must not need default=str
        json.dumps(w)

    def test_atr_breach_depth_and_reclaim(self):
        days = trading_days("2026-06-01", 25)
        rows = flat_rows(days[:-1], price=100.0, vol=1000.0, dq=990.0)   # ATR 2.0, 20-bar low 99
        rows.append(bar(days[-1], 100.0, 100.0, 101.0, 95.0, 99.5, 1000.0, 990.0))
        d = M.compute_layer1("T", days[-1], db=make_db(rows), primary_scope="ALL")["daily"]
        self.assertAlmostEqual(d["atr_14"], 2.0, places=9)
        self.assertAlmostEqual(d["breach_low_depth_atr"], 2.0, places=9)   # (99 - 95) / 2
        self.assertTrue(d["closed_back_inside_low"])
        self.assertFalse(d["closed_back_inside_high"])

    def test_all_special_history_does_not_crash(self):
        rows = [bar("2026-11-08", 1016.0, 1016, 1025, 1015.1, 1016.0, 1951000, 938945)]
        result = M.compute_layer1("T", "2026-11-08", db=make_db(rows), primary_scope="ALL")
        self.assertEqual(result["weekly"]["week_status"], "unavailable")
        for k in M.WEEK_KEYS:
            self.assertIn(k, result["weekly"])

    # --- output -------------------------------------------------------------------------
    def test_output_is_plain_json(self):
        days = trading_days("2026-06-01", 25)
        result = M.compute_layer1("T", days[-1], db=make_db(flat_rows(days)), primary_scope="ALL")
        text = json.dumps(result)                       # no default= hook: must already be JSON-safe
        self.assertIn('"engine_version"', text)

    def test_holiday_only_weekend_status_is_stable(self):
        self.assertIn("2026-02-15", M.HOLIDAYS_ALL)     # Sunday holiday is listed
        self.assertEqual(len(M.HOLIDAYS_BY_YEAR[2026]), 19)      # 18 before NSE/CMTR/72260; 15 January 2026 added
        self.assertTrue(all(" " not in h for h in M.HOLIDAYS_ALL))


class ReportingFixtures(unittest.TestCase):
    """P1-2, P1-3, P1-4: reasons, partial-week names and fallback references."""

    @synthetic_calendar
    def test_P1_2_invalid_session_is_not_reported_as_holiday(self):
        days = trading_days("2027-02-01", 5)                 # Mon..Fri, no holidays
        rows = flat_rows(days, price=100.0, vol=1000.0, dq=990.0)
        rows = [(r[0], r[1], r[2], r[3], 99.0 if r[1] == days[3] else r[4], r[5], r[6], r[7], r[8], r[9])
                for r in rows]                               # Thursday: high below close
        w = M.compute_layer1("T", days[4], db=make_db(rows), primary_scope="ALL")["weekly"]
        # milestone 2: an invalid expected session is missing data, so the week is incomplete_data
        self.assertEqual(w["week_status"], "incomplete_data")
        self.assertIn(days[3], w["week_missing_sessions"])
        self.assertNotIn("holiday_shortened_week", w["notes"])
        self.assertEqual(w["excluded_invalid_sessions"], [days[3]])

    @synthetic_calendar
    def test_P1_3_partial_week_uses_wtd_names_only(self):
        days = trading_days("2027-02-01", 2)
        w = M.compute_layer1("T", days[1], db=make_db(flat_rows(days, dq=990.0)), primary_scope="ALL")["weekly"]
        self.assertTrue(w["week_partial"])
        self.assertIsNone(w["week_result_pct"])
        self.assertIsNone(w["week_direction"])
        self.assertIsNotNone(w["wtd_result_pct"])
        self.assertIsNotNone(w["wtd_direction"])

    def test_P1_4_invalid_previous_session_falls_back_with_staleness(self):
        days = trading_days("2026-08-03", 6)                 # inside the covered calendar
        rows = flat_rows(days, price=100.0, vol=1000.0, dq=990.0)
        rows = [(r[0], r[1], r[2], r[3], r[4], r[5], r[6] + 5 if r[1] == days[4] else r[6], r[7], r[8], r[9])
                for r in rows]                               # days[4]: close above high
        r = M.compute_layer1("T", days[5], db=make_db(rows), primary_scope="ALL")["daily"]
        # decision: an invalid immediately previous session withholds the return; no older session is used
        self.assertEqual(r["rejected_previous_session"], days[4])
        self.assertEqual(r["previous_normal_session"], days[3])        # context only
        self.assertIsNone(r["direction"])
        self.assertIsNone(r["close_to_close_pct"])
        self.assertIn("return_reference_invalid", r["notes"])


def downtrend_rows(n=25, start=100.0, step=1.0, vol=1000.0, dq=990.0, sym="T"):
    """Each session opens at the previous close and closes one point lower.

    Hand-derived for n=25 (today = index 24, last 20 prior = indices 4..23):
      true range 2.0, so ATR(14) = 2.0; 20-bar low = 76.5 (index 23, low 77 - 0.5)
    """
    rows, prices = [], [start - step * i for i in range(n)]
    days = trading_days("2026-06-01", n)
    prev = start + step
    for d, p in zip(days, prices):
        rows.append(bar(d, prev, prev, max(prev, p) + 0.5, min(prev, p) - 0.5, p, vol, dq, sym))
        prev = p
    return rows, days


class SequenceFixtures(unittest.TestCase):
    """P3-2 sequence features and P3-1 breach depths, with hand-derived expectations."""

    def setUp(self):
        self.rows, self.days = downtrend_rows()
        # today breaks the 20-bar low: low 75.5 against 76.5, closing back below it
        last = self.rows[-1]
        self.rows[-1] = (last[0], last[1], 77.0, 77.0, 77.5, 75.5, 76.0, 1000.0, 990.0, 99.0)
        self.db = make_db(self.rows)
        self.d = M.compute_layer1("T", self.days[-1], db=self.db, primary_scope="ALL")["daily"]

    def test_bars_since_20bar_low_is_one_in_a_falling_series(self):
        self.assertEqual(self.d["bars_since_20bar_low"], 1)

    def test_lower_lows_count_over_five_sessions(self):
        self.assertEqual(self.d["lower_lows_count_5"], 5)

    def test_all_down_volume_state_and_undefined_ratio(self):
        self.assertEqual(self.d["up_down_volume_state_10"], "all_down")
        self.assertEqual(self.d["up_down_volume_ratio_10"], 0.0)   # zero up volume against positive down volume

    def test_progress_per_million_shares(self):
        # close moves from 86 (10 prior sessions back) to 76 over 10 x 1000 shares
        self.assertAlmostEqual(self.d["progress_per_1m_shares_10"], -1000.0, places=6)

    def test_tests_of_20bar_low_includes_the_boundary(self):
        # lows within 0.5 ATR (1.0) of 76.5: indices 23 (76.5) and 22 (77.5)
        self.assertEqual(self.d["tests_of_20bar_low_10"], 2)

    def test_breach_depth_high_side_is_zero_when_no_breach(self):
        self.assertAlmostEqual(self.d["breach_low_depth_atr"], 0.5, places=9)
        self.assertEqual(self.d["breach_high_depth_atr"], 0.0)

    def test_no_reclaim_when_close_stays_below_the_level(self):
        self.assertFalse(self.d["closed_back_inside_low"])

    def test_all_up_state_is_not_erased(self):
        rows, days = [], None
        up_rows = []
        days = trading_days("2026-06-01", 25)
        prev = 100.0
        for i, d in enumerate(days):
            p = 100.0 + i
            up_rows.append(bar(d, prev, prev, max(prev, p) + 0.5, min(prev, p) - 0.5, p, 1000.0, 990.0))
            prev = p
        r = M.compute_layer1("T", days[-1], db=make_db(up_rows), primary_scope="ALL")["daily"]
        self.assertEqual(r["up_down_volume_state_10"], "all_up")
        self.assertIsNone(r["up_down_volume_ratio_10"])


class WeeklyDepthFixtures(unittest.TestCase):
    """P3-1 weekly breach depth, including the corporate-action gate (B1)."""

    def _flat_then_monday(self, monday_low=95.0, prior_break=False):
        prior = trading_days("2026-01-05", 120)
        while pd.Timestamp(prior[-1]).dayofweek != 4:   # end on a Friday: the prior week is complete
            prior = prior[:-1]
        last = pd.Timestamp(prior[-1])
        cur_mon = last - pd.Timedelta(days=int(last.dayofweek)) + pd.Timedelta(days=7)
        mon = cur_mon.strftime("%Y-%m-%d")
        tue = (cur_mon + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        rows = flat_rows(prior, vol=1000.0, dq=990.0)
        if prior_break:
            k = len(prior) - 60
            r = rows[k]
            rows[k] = (r[0], r[1], r[2] / 2, r[3], r[4], r[5], r[6], r[7], r[8], r[9])
        rows.append(bar(mon, 100.0, 100.0, 101.0, monday_low, 100.0, 1000.0, 990.0))
        rows.append(bar(tue, 100.0, 100.0, 101.0, 99.0, 100.0, 1000.0, 990.0))
        return rows, tue

    def test_partial_week_breach_depth_in_range_units(self):
        rows, tue = self._flat_then_monday(monday_low=95.0)
        w = M.compute_layer1("T", tue, db=make_db(rows), primary_scope="ALL")["weekly"]
        self.assertTrue(w["week_partial"])
        self.assertIsNone(w["breach_prior_week_low_depth"])          # renamed for partial weeks
        self.assertAlmostEqual(w["wtd_breach_prior_week_low_depth"], 2.0, places=9)   # (99-95)/2

    def test_corporate_action_in_baseline_withholds_weekly_depth(self):
        rows, tue = self._flat_then_monday(monday_low=95.0, prior_break=True)
        holidays = [(pd.Timestamp(tue) + pd.Timedelta(days=j)).strftime("%Y-%m-%d") for j in (1, 2, 3)]
        w = M.compute_layer1("T", tue, db=make_db(rows, holidays=holidays), primary_scope="ALL")["weekly"]
        self.assertIn("baseline_spans_corporate_action", w["notes"])
        self.assertIsNone(w["breach_prior_week_low_depth"])
        self.assertIsNone(w["wtd_breach_prior_week_low_depth"])


def add_table(db, create_sql, insert_sql, rows):
    c = sqlite3.connect(db)
    c.execute(create_sql)
    c.executemany(insert_sql, rows)
    c.commit()
    c.close()


def series_rows(days, volumes, price=100.0, dq=990.0):
    rows, prev = [], price
    for d, v in zip(days, volumes):
        rows.append(bar(d, prev, prev, prev + 1, prev - 1, prev, v, dq))
    return rows


class P3Fixtures(unittest.TestCase):
    """Remaining P3 features: series and surveillance, events, robust baselines,
    index context, materiality gate and conflict flags."""

    def test_non_eq_series_disables_delivery_metrics(self):
        days = trading_days("2026-06-01", 25)
        db = make_db(flat_rows(days))
        df = M.load_bars("T", days[-1], db, primary_scope="ALL")
        d = M._daily_metrics(df, frozenset(), {"series": "BE", "tables": {}})
        self.assertFalse(d["delivery_metrics_meaningful"])
        self.assertIsNone(d["dly_qty_ratio"])
        self.assertIsNone(d["dly_pct_zscore"])
        self.assertIn("delivery_not_meaningful", d["notes"])

    def test_asm_stage_is_reported_without_disabling_delivery(self):
        days = trading_days("2026-06-01", 25)
        db = make_db(flat_rows(days))
        add_table(db, "CREATE TABLE surveillance (symbol TEXT, date_from TEXT, date_to TEXT, stage TEXT)",
                  "INSERT INTO surveillance VALUES (?,?,?,?)", [("T", "2026-01-01", "2026-12-31", "ASM")])
        r = M.compute_layer1("T", days[-1], db=db, primary_scope="ALL")["daily"]
        self.assertEqual(r["surveillance_stage"], "ASM")
        self.assertTrue(r["delivery_metrics_meaningful"])

    def test_event_day_and_baseline_events_are_reported(self):
        days = trading_days("2026-06-01", 25)
        db = make_db(flat_rows(days))
        add_table(db, "CREATE TABLE events (symbol TEXT, date TEXT, event_type TEXT)",
                  "INSERT INTO events VALUES (?,?,?)",
                  [("T", days[10], "results"), ("T", days[-1], "results")])
        r = M.compute_layer1("T", days[-1], db=db, primary_scope="ALL")["daily"]
        self.assertTrue(r["event_day"])
        self.assertEqual(r["events_on_day"], ["results"])
        self.assertGreaterEqual(r["events_in_baseline"], 1)
        self.assertIn("event_day", r["materiality_triggers"])

    def test_median_ratio_resists_one_spike(self):
        days = trading_days("2026-06-01", 25)
        vols = [1000.0] * 25
        vols[5] = 3000.0                       # one spike inside the 20-session baseline
        db = make_db(series_rows(days, vols))
        r = M.compute_layer1("T", days[-1], db=db, primary_scope="ALL")["daily"]
        self.assertAlmostEqual(r["volume_ratio_median_20"], 1.0, places=9)     # median is 1000
        self.assertAlmostEqual(r["volume_ratio"], 1000.0 / 1100.0, places=9)  # mean is 1100

    def test_percentile_rank_of_volume(self):
        days = trading_days("2026-06-01", 85)
        # prior volumes 10..840 (no zero: a zero-volume trading session is invalid under milestone 6)
        vols = [10.0 * (i + 1) for i in range(84)] + [395.0]
        db = make_db(series_rows(days, vols))
        r = M.compute_layer1("T", days[-1], db=db, primary_scope="ALL")["daily"]
        # 39 of the 84 prior volumes (10 to 390) are at or below 395
        self.assertAlmostEqual(r["volume_pct_rank_250"], 39.0 / 84.0 * 100.0, places=9)

    def test_index_beta_and_excess_return(self):
        days = trading_days("2026-06-01", 25)
        index_closes, stock_closes, rows = [100.0], [100.0], []
        for i in range(1, 25):
            r_i = 0.01 if i % 2 else -0.01
            index_closes.append(index_closes[-1] * (1 + r_i))
            stock_closes.append(stock_closes[-1] * (1 + 2 * r_i))
        prev = 100.0
        for d, s in zip(days, stock_closes):
            rows.append(bar(d, prev, prev, max(prev, s) + 0.1, min(prev, s) - 0.1, s, 1000.0, 990.0))
            prev = s
        db = make_db(rows)
        add_table(db, "CREATE TABLE index_bars (name TEXT, date TEXT, close REAL, PRIMARY KEY (name, date))",
                  "INSERT INTO index_bars VALUES (?,?,?)",
                  [("NIFTY 50", d, c) for d, c in zip(days, index_closes)])
        r = M.compute_layer1("T", days[-1], db=db, primary_scope="ALL")["daily"]
        self.assertTrue(r["index_context_available"])
        self.assertAlmostEqual(r["beta_60"], 2.0, places=6)
        self.assertAlmostEqual(r["excess_return_pct"], 0.0, places=6)

    def test_quiet_session_abstains(self):
        days = trading_days("2026-06-01", 25)
        db = make_db(flat_rows(days))
        r = M.compute_layer1("T", days[-1], db=db, primary_scope="ALL")["daily"]
        self.assertEqual(r["materiality_triggers"], [])
        self.assertFalse(r["materiality_pass"])
        self.assertEqual(r["abstain_reason"], "no_new_evidence")

    def test_heavy_volume_up_on_weak_close_is_flagged(self):
        days = trading_days("2026-06-01", 25)
        rows = flat_rows(days[:-1])
        rows.append(bar(days[-1], 100.0, 100.0, 110.0, 99.0, 101.0, 3000.0, 990.0))
        r = M.compute_layer1("T", days[-1], db=make_db(rows), primary_scope="ALL")["daily"]
        self.assertIn("volume_high", r["materiality_triggers"])
        self.assertIn("high_effort_up_weak_close", r["conflict_flags"])
        self.assertFalse(r["abstain_reason"])


class KnownDefects(unittest.TestCase):
    """Former open defects, now ordinary tests. P1-1 and P1-5 are fixed."""

    def test_P1_5_quarantined_bar_does_not_leak_into_baseline(self):
        days = trading_days("2026-06-01", 43)
        rows = flat_rows(days[:21], vol=1000.0, dq=990.0)
        rows.append(bar(days[21], 50.0, 50, 51, 49, 50, 5000.0, 4950.0))   # quarantined, huge volume
        rows += [bar(d, 50.0, 50, 51, 49, 50, 1000.0, 990.0) for d in days[22:43]]
        # while the bar is inside the window, the ratio is withheld (P1-1)
        inside = M.compute_layer1("T", days[22], db=make_db(rows[:23]), primary_scope="ALL")["daily"]
        self.assertTrue(inside["baseline_spans_corporate_action"])
        self.assertIsNone(inside["volume_ratio"])
        # once it leaves the window, the baseline must contain only normal volume
        out = M.compute_layer1("T", days[42], db=make_db(rows), primary_scope="ALL")["daily"]
        self.assertFalse(out["baseline_spans_corporate_action"])
        self.assertAlmostEqual(out["volume_ratio"], 1.0, places=9)

    def test_P1_1_day_after_corporate_action_emits_no_ratios(self):
        days = trading_days("2026-06-01", 23)
        rows = flat_rows(days[:21], vol=1000.0, dq=990.0)
        rows.append(bar(days[21], 50.0, 50, 51, 49, 50, 1000.0, 990.0))   # 1:1 bonus-style break
        rows.append(bar(days[22], 50.0, 50, 51, 49, 50, 1000.0, 990.0))   # the day after
        r = M.compute_layer1("T", days[22], db=make_db(rows), primary_scope="ALL")["daily"]
        self.assertIsNone(r["volume_ratio"])                  # expected: adjustment window suppressed


@unittest.skipUnless(os.getenv("VSA_DB"), "set VSA_DB to a real vsa.db to run")
class RealDataRegression(unittest.TestCase):
    """Verified SBIN values from earlier checks, run against a real database."""

    def setUp(self):
        self.db = os.getenv("VSA_DB")

    def test_sbin_24_sep_2026(self):
        r = M.compute_layer1("SBIN", "2026-09-24", db=self.db, primary_scope="ALL")["daily"]
        self.assertEqual(r["direction"], "declined")
        self.assertAlmostEqual(r["close_to_close_pct"], -1.57, places=2)
        self.assertAlmostEqual(r["volume_ratio"], 1.94, places=2)
        self.assertAlmostEqual(r["close_location_pct"], 16.67, places=2)

    def test_sbin_9_nov_2026(self):
        r = M.compute_layer1("SBIN", "2026-11-09", db=self.db, primary_scope="ALL")["daily"]
        self.assertEqual(r["previous_normal_session"], "2026-11-06")
        # decision: the reference is the immediately previous trading session, the 8 Nov Muhurat (1016.00)
        self.assertEqual(r["return_reference_session"], "2026-11-08")
        self.assertAlmostEqual(r["close_to_close_pct"], (1042.0 / 1016.0 - 1) * 100, places=2)   # +2.56
        self.assertAlmostEqual((1042.0 / r["previous_normal_close"] - 1) * 100, 2.31, places=2)  # context only
        self.assertAlmostEqual(r["gap_vs_exchange_prev_close_pct"], 1.38, places=2)
        self.assertEqual(r["intervening_special_sessions"], ["2026-11-08"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
