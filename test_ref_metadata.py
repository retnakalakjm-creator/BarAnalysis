"""The calendar reference date is reported whenever the calendar is covered, even with no index data.
Written before the fix."""
import unittest

import metrics_v2 as M
import test_metrics_v2 as T


class ReferenceMetadataWithoutIndex(unittest.TestCase):

    def test_reference_session_is_kept_when_no_index_table_exists(self):
        days = T.trading_days("2026-06-01", 25)
        d = M.compute_layer1("T", days[-1], db=T.make_db(T.flat_rows(days, price=100.0, vol=1000.0, dq=990.0)), primary_scope="ALL")["daily"]
        self.assertEqual(d["index_reference_session"], days[-2])
        self.assertIsNone(d["index_c2c_pct"])

    def test_reference_session_is_kept_when_today_has_no_index_close(self):
        import sqlite3
        days = T.trading_days("2026-06-01", 25)
        db = T.make_db(T.flat_rows(days, price=100.0, vol=1000.0, dq=990.0))
        c = sqlite3.connect(db)
        c.execute("CREATE TABLE index_bars (name TEXT, date TEXT, close REAL, PRIMARY KEY (name, date))")
        c.execute("INSERT INTO index_bars VALUES ('NIFTY 50', ?, 100.0)", (days[-2],))
        c.commit(); c.close()
        d = M.compute_layer1("T", days[-1], db=db, primary_scope="ALL")["daily"]
        self.assertEqual(d["index_reference_session"], days[-2])
        self.assertIsNone(d["index_c2c_pct"])


if __name__ == "__main__":
    unittest.main()
