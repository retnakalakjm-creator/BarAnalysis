"""R12: partial-week aggregates use wtd_ names; complete-week aggregates use week_ names. Written
before the fix. Status flags, anchors and baseline statistics keep their names in both states."""
import unittest

import pandas as pd

import metrics_v2 as M
import test_metrics_v2 as T

AGGREGATES = {
    "high": "week_high", "low": "week_low", "close": "week_close", "sessions": "week_sessions",
    "delivery_sessions": "week_delivery_sessions", "volume_ratio": "week_volume_ratio",
    "dly_qty_ratio": "week_dly_qty_ratio", "range_ratio": "week_range_ratio",
}


def _db():
    days = T.trading_days("2026-06-01", 25)
    return T.make_db(T.flat_rows(days, price=100.0, vol=1000.0, dq=990.0)), days


class PartialWeekNames(unittest.TestCase):

    def test_partial_week_aggregates_are_wtd_and_the_week_names_are_blank(self):
        db, days = _db()
        w = M.compute_layer1("T", days[-3], db=db, primary_scope="ALL")["weekly"]
        self.assertTrue(w["week_partial"])
        for stem, complete_name in AGGREGATES.items():
            wtd_name = "wtd_" + complete_name[len("week_"):]
            self.assertIsNone(w[complete_name], complete_name)
            self.assertIn(wtd_name, w, wtd_name)
        self.assertEqual(w["wtd_high"], 101.0)
        self.assertEqual(w["wtd_low"], 99.0)
        self.assertEqual(w["wtd_sessions"], 4)
        self.assertEqual(w["wtd_close"], 100.0)                 # the transferred close, not only the name
        self.assertEqual(w["wtd_delivery_sessions"], 4)         # the transferred delivery count

    def test_complete_week_uses_week_names_and_wtd_names_are_blank(self):
        days = T.trading_days("2026-06-01", 25)
        while pd.Timestamp(days[-1]).dayofweek != 4:            # end on a Friday: the week is complete
            days = days[:-1]
        db = T.make_db(T.flat_rows(days, price=100.0, vol=1000.0, dq=990.0))
        w = M.compute_layer1("T", days[-1], db=db, primary_scope="ALL")["weekly"]
        self.assertFalse(w["week_partial"])
        self.assertIsNotNone(w["week_high"])
        self.assertIsNotNone(w["week_sessions"])
        for complete_name in AGGREGATES.values():
            wtd_name = "wtd_" + complete_name[len("week_"):]
            self.assertIsNone(w[wtd_name], wtd_name)

    def test_status_flags_and_baseline_statistics_keep_their_names_when_partial(self):
        db, days = _db()
        w = M.compute_layer1("T", days[-3], db=db, primary_scope="ALL")["weekly"]
        for name in ["week_start", "week_status", "week_partial", "week_missing_sessions",
                     "week_unresolved_sessions", "week_data_complete", "week_calendar_verified",
                     "week_anchor", "week_anchor_close", "week_dly_pct_median_20", "week_ratio_basis"]:
            self.assertIn(name, w, name)

    def test_partial_week_with_full_history_keeps_anchor_and_baseline_populated(self):
        # a long history ending on a Friday, then Monday and Tuesday of the next week: a partial week
        prior = T.trading_days("2026-01-05", 120)
        while pd.Timestamp(prior[-1]).dayofweek != 4:
            prior = prior[:-1]
        last = pd.Timestamp(prior[-1])
        cur = [(last + pd.Timedelta(days=3 + k)).strftime("%Y-%m-%d") for k in range(2)]
        db = T.make_db(T.flat_rows(prior + cur, price=100.0, vol=1000.0, dq=990.0))
        w = M.compute_layer1("T", cur[-1], db=db, primary_scope="ALL")["weekly"]
        self.assertTrue(w["week_partial"])
        self.assertIsNotNone(w["week_anchor"])                  # the prior week's reference survives the rename
        self.assertIsNotNone(w["week_anchor_close"])
        self.assertIsNotNone(w["week_dly_pct_median_20"])        # the baseline statistic survives
        self.assertIsNotNone(w["week_baseline_start"])
        self.assertIsNotNone(w["wtd_close"])                     # and the partial measurement is transferred
        self.assertIsNone(w["week_close"])

    def test_every_partial_measurement_key_is_declared(self):
        for wtd_name in ["wtd_high", "wtd_low", "wtd_close", "wtd_sessions", "wtd_delivery_sessions",
                         "wtd_volume_ratio", "wtd_dly_qty_ratio", "wtd_range_ratio"]:
            self.assertIn(wtd_name, M.WEEK_KEYS, wtd_name)


if __name__ == "__main__":
    unittest.main()
