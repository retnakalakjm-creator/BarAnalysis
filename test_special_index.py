"""Index return on a special current session: calculated from the calendar and valid index closes,
independently of the stock's observed-only path. Written before the fix."""
import sqlite3
import unittest

import metrics_v2 as M
import test_metrics_v2 as T
from test_direction_reference import _nov_rows


class MuhuratIndexReturn(unittest.TestCase):

    def _db(self, idx):
        db = T.make_db(_nov_rows())
        c = sqlite3.connect(db)
        c.execute("CREATE TABLE IF NOT EXISTS index_bars (name TEXT, date TEXT, close REAL, PRIMARY KEY (name, date))")
        c.executemany("INSERT INTO index_bars VALUES (?,?,?)", [("NIFTY 50", d, v) for d, v in idx.items()])
        c.commit(); c.close()
        return db

    def test_muhurat_session_reports_the_index_return_from_the_previous_trading_session(self):
        idx = {"2026-11-06": 100.0, "2026-11-08": 102.0, "2026-11-09": 103.0}
        d = M.compute_layer1("T", "2026-11-08", db=self._db(idx), primary_scope="ALL")["daily"]
        self.assertEqual(d["session_type"], "muhurat")
        self.assertEqual(d["index_reference_session"], "2026-11-06")
        self.assertAlmostEqual(d["index_c2c_pct"], (102.0 / 100.0 - 1) * 100, places=9)
        # the stock's own derived fields stay observed-only on a special session
        self.assertIsNone(d["direction"])
        self.assertIsNone(d["close_to_close_pct"])

    def test_muhurat_session_without_a_valid_index_reference_withholds_the_index_return(self):
        idx = {"2026-11-08": 102.0}                       # no index close on 6 Nov
        d = M.compute_layer1("T", "2026-11-08", db=self._db(idx), primary_scope="ALL")["daily"]
        self.assertIsNone(d["index_c2c_pct"])


if __name__ == "__main__":
    unittest.main()
