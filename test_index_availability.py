"""The index return depends on the index closes and the calendar, not on the stock bar's validity.
Written before the fix."""
import sqlite3
import unittest

import metrics_v2 as M
import test_metrics_v2 as T


def _index_db(rows, idx):
    db = T.make_db(rows)
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE IF NOT EXISTS index_bars (name TEXT, date TEXT, close REAL, PRIMARY KEY (name, date))")
    c.executemany("INSERT INTO index_bars VALUES (?,?,?)", [("NIFTY 50", d, v) for d, v in idx.items()])
    c.commit(); c.close()
    return db


class IndexReturnAvailability(unittest.TestCase):

    def _days_and_index(self):
        days = T.trading_days("2026-06-01", 25)
        idx = {d: 100.0 + i * 0.1 for i, d in enumerate(days)}
        return days, idx

    def test_index_return_is_reported_when_the_stock_bar_is_invalid(self):
        days, idx = self._days_and_index()
        rows = T.flat_rows(days[:-1], price=100.0, vol=1000.0, dq=990.0)
        rows.append(T.bar(days[-1], 100.0, 100.0, 101.0, 99.0, 100.0, 0.0, 0.0))   # today's stock bar: zero volume
        d = M.compute_layer1("T", days[-1], db=_index_db(rows, idx), primary_scope="ALL")["daily"]
        self.assertFalse(d["volume_valid"])
        self.assertIsNotNone(d["index_c2c_pct"])
        self.assertEqual(d["index_reference_session"], days[-2])
        self.assertIsNone(d["excess_return_pct"])                  # the excess needs the stock's return

    def test_index_return_is_reported_when_the_baseline_spans_a_corporate_action(self):
        days, idx = self._days_and_index()
        rows = T.flat_rows(days[:-1], price=100.0, vol=1000.0, dq=990.0)
        k = 10
        r = rows[k]
        rows[k] = (r[0], r[1], r[2] / 2, r[3], r[4], r[5], r[6], r[7], r[8], r[9])   # price break inside the window
        rows.append(T.bar(days[-1], 100.0, 100.0, 101.0, 99.0, 100.0, 1000.0, 990.0))
        d = M.compute_layer1("T", days[-1], db=_index_db(rows, idx), primary_scope="ALL")["daily"]
        self.assertIn("baseline_spans_corporate_action", d["notes"])
        self.assertIsNotNone(d["index_c2c_pct"])

    def test_invalid_index_close_withholds_the_index_return(self):
        days, idx = self._days_and_index()
        idx[days[-2]] = 0.0                                          # a zero index close is not a valid reference
        rows = T.flat_rows(days, price=100.0, vol=1000.0, dq=990.0)
        d = M.compute_layer1("T", days[-1], db=_index_db(rows, idx), primary_scope="ALL")["daily"]
        self.assertIsNone(d["index_c2c_pct"])


if __name__ == "__main__":
    unittest.main()
