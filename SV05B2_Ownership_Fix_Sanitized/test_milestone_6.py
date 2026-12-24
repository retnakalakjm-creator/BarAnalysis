"""Milestone 6 (R10, R11): volume and delivery validation; delivery coverage in daily baselines.
Written before the fix. Delivery participation is never read as direction."""
import unittest

import pandas as pd

import metrics_v2 as M
import test_metrics_v2 as T


def _row(day, prev=100.0, o=100.0, h=101.0, l=99.0, c=100.0, vol=1000.0, dq=990.0):
    return T.bar(day, prev, o, h, l, c, vol, dq)


def _loaded(rows, day):
    return M.load_bars("T", day, db=T.make_db(rows), primary_scope="ALL").set_index("date")


class VolumeValidation(unittest.TestCase):                                  # R10

    def test_negative_volume_makes_the_bar_unclean(self):
        days = T.trading_days("2026-06-01", 5)
        rows = [_row(d) for d in days[:-1]] + [_row(days[-1], vol=-5.0, dq=None)]
        df = _loaded(rows, days[-1])
        self.assertFalse(df.loc[days[-1], "clean"])
        self.assertEqual(df.loc[days[-1], "volume_status"], "invalid")

    def test_zero_volume_on_a_trading_session_is_unclean(self):
        days = T.trading_days("2026-06-01", 5)
        rows = [_row(d) for d in days[:-1]] + [_row(days[-1], vol=0.0, dq=0.0)]
        df = _loaded(rows, days[-1])
        self.assertFalse(df.loc[days[-1], "clean"])

    def test_infinite_price_is_not_valid_ohlc(self):
        days = T.trading_days("2026-06-01", 5)
        rows = [_row(d) for d in days[:-1]] + [_row(days[-1], h=float("inf"))]
        df = _loaded(rows, days[-1])
        self.assertFalse(df.loc[days[-1], "ohlc_valid"])


class DeliveryValidation(unittest.TestCase):                                 # R10

    def _status(self, dq, vol=1000.0):
        days = T.trading_days("2026-06-01", 5)
        rows = [_row(d) for d in days[:-1]] + [_row(days[-1], vol=vol, dq=dq)]
        df = _loaded(rows, days[-1])
        return df.loc[days[-1]]

    def test_negative_delivery_is_invalid_but_the_price_bar_is_kept(self):
        r = self._status(-5.0)
        self.assertEqual(r["delivery_status"], "invalid")
        self.assertTrue(pd.isna(r["deliv_qty"]))
        self.assertTrue(r["clean"])                  # a valid OHLC bar is not rejected for its delivery

    def test_delivery_above_traded_volume_is_invalid(self):
        self.assertEqual(self._status(1500.0)["delivery_status"], "invalid")

    def test_missing_delivery_is_distinct_from_zero_delivery(self):
        missing = self._status(None)
        zero = self._status(0.0)
        self.assertEqual(missing["delivery_status"], "missing")
        self.assertTrue(pd.isna(missing["deliv_qty"]))
        self.assertEqual(zero["delivery_status"], "zero")
        self.assertEqual(zero["deliv_qty"], 0.0)
        self.assertTrue(zero["clean"])


class DeliveryBaselineCoverage(unittest.TestCase):                           # R11

    def _rows(self, covered):
        days = T.trading_days("2026-06-01", 25)
        rows = []
        for i, d in enumerate(days[:-1]):
            rows.append(_row(d, dq=990.0 if i in covered else None))
        rows.append(_row(days[-1], dq=990.0))
        return rows, days[-1]

    def test_thin_delivery_baseline_withholds_delivery_ratios(self):
        rows, day = self._rows(covered={4, 5, 6, 7, 8})            # 5 of the 20 baseline sessions (days 4-23)
        m = M.compute_layer1("T", day, db=T.make_db(rows), primary_scope="ALL")["daily"]
        self.assertEqual(m["baseline_delivery_sessions_used"], 5)
        self.assertIsNone(m["dly_qty_ratio"])
        self.assertIsNone(m["dly_pct_median_20"])
        self.assertIsNone(m["dly_pct_zscore"])
        self.assertIn("delivery_baseline_insufficient", m["notes"])

    def test_full_delivery_baseline_publishes_delivery_ratios(self):
        rows, day = self._rows(covered=set(range(24)))
        m = M.compute_layer1("T", day, db=T.make_db(rows), primary_scope="ALL")["daily"]
        self.assertEqual(m["baseline_delivery_sessions_used"], 20)
        self.assertIsNotNone(m["dly_qty_ratio"])


if __name__ == "__main__":
    unittest.main()
