"""Index follow-ups: finite index closes; beta from calendar-consistent intervals only; the output
contract with a real beta and a corporate-action case. Written before the fix."""
import sqlite3
import unittest

import metrics_v2 as M
import test_metrics_v2 as T
import test_output_consistency as C
from test_index_availability import _index_db


def _flat_stock(days):
    return T.flat_rows(days, price=100.0, vol=1000.0, dq=990.0)


class FiniteIndexCloses(unittest.TestCase):

    def _days_idx(self):
        days = T.trading_days("2026-06-01", 25)
        idx = {d: 100.0 for d in days}
        return days, idx

    def test_infinite_reference_close_withholds_the_index_return(self):
        days, idx = self._days_idx()
        idx[days[-2]] = float("inf")
        d = M.compute_layer1("T", days[-1], db=_index_db(_flat_stock(days), idx), primary_scope="ALL")["daily"]
        self.assertIsNone(d["index_c2c_pct"])

    def test_infinite_current_close_withholds_the_index_return(self):
        days, idx = self._days_idx()
        idx[days[-1]] = float("inf")
        d = M.compute_layer1("T", days[-1], db=_index_db(_flat_stock(days), idx), primary_scope="ALL")["daily"]
        self.assertIsNone(d["index_c2c_pct"])


def _alternating_db(n=60, index_mult=1.0):
    """Stock returns = 2 x index returns on alternating days: beta 2, excess return 0."""
    days = T.trading_days("2026-01-05", n)
    idx = {days[0]: 100.0}
    stock_rows, prev_s, prev_i = [], 100.0, 100.0
    for i, d in enumerate(days):
        if i == 0:
            stock_rows.append(T.bar(d, 100.0, 100.0, 101.0, 99.0, 100.0, 1000.0, 990.0))
            continue
        r = 0.01 if i % 2 else -0.01
        ci = prev_i * (1 + r * index_mult)
        cs = prev_s * (1 + 2 * r * index_mult)
        stock_rows.append(T.bar(d, prev_s, prev_s, max(prev_s, cs) + 0.1, min(prev_s, cs) - 0.1, cs, 1000.0, 990.0))
        idx[d] = ci
        prev_i, prev_s = ci, cs
    return T.make_db(stock_rows), days, idx


class CalendarConsistentBeta(unittest.TestCase):

    def test_beta_is_estimated_from_matching_intervals(self):
        db, days, idx = _alternating_db()
        # remove one index observation mid-history; that day cannot contribute to the beta
        del idx[days[30]]
        db = _index_db_from(db, idx)
        d = M.compute_layer1("T", days[-1], db=db, primary_scope="ALL")["daily"]
        self.assertIsNotNone(d["beta_60"])
        self.assertAlmostEqual(d["beta_60"], 2.0, places=6)

    def test_missing_index_observation_is_not_bridged(self):
        db, days, idx = _alternating_db()
        del idx[days[30]]
        db = _index_db_from(db, idx)
        r = M.compute_layer1("T", days[-1], db=db, primary_scope="ALL")["daily"]
        # the next session after the missing one must not be measured from the session before it
        self.assertIsNotNone(r["beta_60"])
        self.assertAlmostEqual(r["beta_60"], 2.0, places=6)


def _index_db_from(db, idx):
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE IF NOT EXISTS index_bars (name TEXT, date TEXT, close REAL, PRIMARY KEY (name, date))")
    c.execute("DELETE FROM index_bars")
    c.executemany("INSERT INTO index_bars VALUES (?,?,?)", [("NIFTY 50", d, v) for d, v in idx.items()])
    c.commit(); c.close()
    return db


class OutputContractMatrix(unittest.TestCase):

    def test_beta_and_excess_return_are_produced_in_the_matrix(self):
        db, days, idx = _alternating_db()
        db = _index_db_from(db, idx)
        d = M.compute_layer1("T", days[-1], db=db, primary_scope="ALL")["daily"]
        self.assertIsNotNone(d["beta_60"])
        self.assertIsNotNone(d["index_c2c_pct"])
        self.assertIsNotNone(d["excess_return_pct"])
        self.assertAlmostEqual(d["excess_return_pct"], 0.0, places=6)

    def test_corporate_action_scenario_is_in_the_matrix(self):
        names = [n for n, _, _ in C._scenarios()]
        self.assertIn("corporate_action_in_window", names)

    def test_non_null_close_to_close_requires_reference_session_and_close(self):
        for name, db, day in C._scenarios():
            d = M.compute_layer1("T", day, db=db, primary_scope="ALL")["daily"]
            if d["close_to_close_pct"] is not None:
                self.assertIsNotNone(d["return_reference_session"], name)
                self.assertIsNotNone(d["return_reference_close"], name)


if __name__ == "__main__":
    unittest.main()
