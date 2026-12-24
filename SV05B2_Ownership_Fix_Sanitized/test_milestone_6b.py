"""Milestone 6 review follow-ups: output meaning of ohlc_valid, zero-volume delivery, declared keys,
and the coverage thresholds (20-session and 250-session). Written before the fix."""
import unittest

import metrics_v2 as M
import test_metrics_v2 as T


def _row(day, prev=100.0, o=100.0, h=101.0, l=99.0, c=100.0, vol=1000.0, dq=990.0):
    return T.bar(day, prev, o, h, l, c, vol, dq)


class OhlcMeaning(unittest.TestCase):

    def test_zero_volume_bar_with_valid_ohlc_reports_ohlc_valid_true(self):
        days = T.trading_days("2026-06-01", 25)
        rows = [_row(d) for d in days[:-1]] + [_row(days[-1], vol=0.0, dq=0.0)]
        d = M.compute_layer1("T", days[-1], db=T.make_db(rows), primary_scope="ALL")["daily"]
        self.assertTrue(d["ohlc_valid"])
        self.assertFalse(d["volume_valid"])
        self.assertTrue(d["quarantined"])


class ZeroVolumeDelivery(unittest.TestCase):

    def test_positive_delivery_on_zero_volume_is_invalid_delivery(self):
        days = T.trading_days("2026-06-01", 5)
        rows = [_row(d) for d in days[:-1]] + [_row(days[-1], vol=0.0, dq=100.0)]
        df = M.load_bars("T", days[-1], db=T.make_db(rows), primary_scope="ALL").set_index("date")
        self.assertEqual(df.loc[days[-1], "delivery_status"], "invalid")
        self.assertFalse(df.loc[days[-1], "clean"])


class DeclaredKeys(unittest.TestCase):

    def test_coverage_field_is_present_even_when_no_baseline_exists(self):
        days = T.trading_days("2026-06-01", 5)
        rows = [_row(d) for d in days]
        d = M.compute_layer1("T", days[-1], db=T.make_db(rows), primary_scope="ALL")["daily"]
        self.assertIn("baseline_delivery_sessions_used", d)
        self.assertIsNone(d["baseline_delivery_sessions_used"])
        self.assertIn("delivery_coverage_250", d)
        self.assertIn("volume_valid", d)


class TwentySessionThreshold(unittest.TestCase):

    def _run(self, covered_count):
        days = T.trading_days("2026-06-01", 25)
        rows = []
        for i, d in enumerate(days[:-1]):
            # baseline sessions are days 4 to 23; cover the first covered_count of them
            rows.append(_row(d, dq=990.0 if (4 <= i < 4 + covered_count) else None))
        rows.append(_row(days[-1], dq=990.0))
        return M.compute_layer1("T", days[-1], db=T.make_db(rows), primary_scope="ALL")["daily"]

    def test_fifteen_of_twenty_withholds_delivery_ratios(self):
        m = self._run(15)
        self.assertEqual(m["baseline_delivery_sessions_used"], 15)
        self.assertIsNone(m["dly_qty_ratio"])

    def test_sixteen_of_twenty_publishes_delivery_ratios(self):
        m = self._run(16)
        self.assertEqual(m["baseline_delivery_sessions_used"], 16)
        self.assertIsNotNone(m["dly_qty_ratio"])


class TwoHundredFiftyThreshold(unittest.TestCase):

    def _run(self, covered_prior):
        days = T.trading_days("2026-01-05", 120)                     # 119 prior sessions + today
        rows = []
        for i, d in enumerate(days[:-1]):
            dq = (500.0 + 3.0 * i) if i < covered_prior else None     # varied, so the z/percentile is defined
            rows.append(_row(d, dq=dq))
        rows.append(_row(days[-1], dq=600.0))
        return M.compute_layer1("T", days[-1], db=T.make_db(rows), primary_scope="ALL")["daily"]

    def test_below_eighty_percent_withholds_the_percentile_and_says_so(self):
        m = self._run(95)                                            # 95 of 119 = 79.8%
        self.assertEqual(m["delivery_coverage_250"], 95)
        self.assertIsNone(m["delivery_pct_rank_250"])
        self.assertIn("delivery_250_insufficient", m["notes"])

    def test_at_eighty_percent_publishes_the_percentile(self):
        m = self._run(96)                                            # 96 of 119 = 80.7%
        self.assertEqual(m["delivery_coverage_250"], 96)
        self.assertIsNotNone(m["delivery_pct_rank_250"])


if __name__ == "__main__":
    unittest.main()
