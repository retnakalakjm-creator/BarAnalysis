"""R13: beta and excess return use the same return basis across a special-session boundary.
Targeted test: a history that includes the 8 Nov 2026 Muhurat. Written before the decision to close."""
import sqlite3
import unittest

import metrics_v2 as M
import test_metrics_v2 as T


def _history_with_muhurat():
    days = [d for d in T.trading_days("2026-08-03", 200) if d <= "2026-11-06"]
    # Muhurat, then 9 Nov, which enters the sample as the interval 8 Nov to 9 Nov, then 11 Nov (10 Nov is a holiday)
    days += ["2026-11-08", "2026-11-09", "2026-11-11"]
    rows, idx = [], {}
    prev_s, prev_i = 100.0, 100.0
    for i, d in enumerate(days):
        if i == 0:
            rows.append(T.bar(d, 100.0, 100.0, 100.5, 99.5, 100.0, 1000.0, 990.0))
            idx[d] = 100.0
            continue
        r = 0.01 if i % 2 else -0.01
        cs = prev_s * (1 + 2 * r)                             # stock move is twice the index move
        ci = prev_i * (1 + r)
        rows.append(T.bar(d, prev_s, prev_s, max(prev_s, cs) + 0.1, min(prev_s, cs) - 0.1, cs, 1000.0, 990.0))
        idx[d] = ci
        prev_s, prev_i = cs, ci
    return rows, days, idx


class BetaAcrossSpecialBoundary(unittest.TestCase):

    def _db(self):
        rows, days, idx = _history_with_muhurat()
        db = T.make_db(rows)
        c = sqlite3.connect(db)
        c.execute("CREATE TABLE IF NOT EXISTS index_bars (name TEXT, date TEXT, close REAL, PRIMARY KEY (name, date))")
        c.executemany("INSERT INTO index_bars VALUES (?,?,?)", [("NIFTY 50", d, v) for d, v in idx.items()])
        c.commit(); c.close()
        return db

    def test_beta_is_consistent_across_the_muhurat_boundary(self):
        d = M.compute_layer1("T", "2026-11-11", db=self._db(), primary_scope="ALL")["daily"]
        self.assertEqual(d["index_reference_session"], "2026-11-09")
        self.assertIsNotNone(d["beta_60"])
        self.assertAlmostEqual(d["beta_60"], 2.0, places=6)     # no mixed intervals: beta is exactly 2

    def test_excess_return_is_zero_across_the_boundary(self):
        d = M.compute_layer1("T", "2026-11-11", db=self._db(), primary_scope="ALL")["daily"]
        self.assertIsNotNone(d["excess_return_pct"])
        self.assertAlmostEqual(d["excess_return_pct"], 0.0, places=6)   # stock 2x index, same interval


if __name__ == "__main__":
    unittest.main()
