"""Review follow-ups before Milestone 7: context-staleness naming, policy on special-session output,
and the assertions the review asked for. Written before the fix."""
import unittest

import metrics_v2 as M
import state_engine as S
import test_metrics_v2 as T
from test_direction_reference import _nov_rows


class ContextStalenessNames(unittest.TestCase):

    def test_staleness_is_named_as_previous_normal_context(self):
        days = T.trading_days("2026-08-03", 6)
        rows = T.flat_rows(days, price=100.0, vol=1000.0, dq=990.0)
        rows = [(r[0], r[1], r[2], r[3], r[4], r[5], r[6] + 5 if r[1] == days[4] else r[6], r[7], r[8], r[9])
                for r in rows]
        d = M.compute_layer1("T", days[5], db=T.make_db(rows), primary_scope="ALL")["daily"]
        self.assertEqual(d["previous_normal_context_stale_sessions"], 1)
        self.assertNotIn("return_reference_staleness_sessions", d)
        self.assertTrue(any(n.startswith("previous_normal_context_stale_") for n in d["notes"]))
        self.assertFalse(any(n.startswith("return_reference_stale_") for n in d["notes"]))


class SpecialDayPolicy(unittest.TestCase):

    def test_muhurat_day_output_records_the_return_policy(self):
        rows = _nov_rows()
        d = M.compute_layer1("T", "2026-11-08", db=T.make_db(rows), primary_scope="ALL")["daily"]
        self.assertEqual(d["session_type"], "muhurat")
        self.assertEqual(d["return_reference_policy"], M.RETURN_REFERENCE_POLICY)

    def test_holiday_dated_bar_output_records_the_return_policy(self):
        days = T.trading_days("2026-06-01", 25)
        rows = T.flat_rows(days[:-1], price=100.0, vol=1000.0, dq=990.0)
        rows.append(T.bar("2026-09-24", 100.0, 100.0, 101.0, 99.0, 100.0, 1000.0, 990.0))   # listed holiday, with a bar
        d = M.compute_layer1("T", "2026-09-24", db=T.make_db(rows, holidays=["2026-09-24"]), primary_scope="ALL")["daily"]
        self.assertEqual(d["session_type"], "unresolved_special")
        self.assertIsNotNone(d["return_reference_policy"])


class OpensWithoutReference(unittest.TestCase):

    def _base(self, **over):
        d = dict(M.compute_layer1("T", "2026-11-09", db=T.make_db(_nov_rows()), primary_scope="ALL")["daily"])
        d.update({"volume_ratio_median_20": 3.0, "close_location_pct": 20.0, "broke_20_low": True,
                  "tests_of_20bar_low_10": 0})
        d.update(over)
        return d

    def test_missing_reference_does_not_open_a_candidate(self):
        d = self._base(close_to_close_pct=None, direction=None)     # what the engine emits with no reference
        self.assertFalse(S._opens(d))

    def test_invalid_reference_does_not_open_a_candidate(self):
        rows = _nov_rows(muhurat=True, muhurat_vol=0.0)            # Muhurat unclean: no reference
        d = dict(M.compute_layer1("T", "2026-11-09", db=T.make_db(rows), primary_scope="ALL")["daily"])
        d.update({"volume_ratio_median_20": 3.0, "close_location_pct": 20.0, "broke_20_low": True})
        self.assertIsNone(d["close_to_close_pct"])
        self.assertFalse(S._opens(d))


class IndexReturnAtSpecialBoundary(unittest.TestCase):

    def test_index_return_uses_the_muhurat_reference_not_the_normal_session(self):
        import sqlite3
        rows = _nov_rows()                                                   # stock: 6 Nov 100, Muhurat 104, 9 Nov 103
        db = T.make_db(rows)
        c = sqlite3.connect(db)
        c.execute("CREATE TABLE index_bars (name TEXT, date TEXT, close REAL, PRIMARY KEY (name, date))")
        idx = {"2026-11-02": 100.0, "2026-11-03": 100.0, "2026-11-04": 100.0, "2026-11-05": 100.0,
               "2026-11-06": 100.0, "2026-11-08": 102.0, "2026-11-09": 103.0}
        c.executemany("INSERT INTO index_bars VALUES (?,?,?)", [("NIFTY 50", d, v) for d, v in idx.items()])
        c.commit(); c.close()
        d = M.compute_layer1("T", "2026-11-09", db=db, primary_scope="ALL")["daily"]
        self.assertEqual(d["return_reference_session"], "2026-11-08")
        # against the Muhurat (102 to 103) the index moved +0.98%; against the normal session (100) it would be +3.0%
        self.assertAlmostEqual(d["index_c2c_pct"], (103.0 / 102.0 - 1) * 100, places=6)
        self.assertIsNone(d["beta_60"])                                      # too little history for a beta
        self.assertIsNone(d["excess_return_pct"])                            # no beta, no excess return


class OpenToCloseWithGap(unittest.TestCase):

    def test_open_to_close_differs_from_close_to_close_when_open_gaps(self):
        days = T.trading_days("2026-06-01", 25)
        rows = T.flat_rows(days[:-1], price=100.0, vol=1000.0, dq=990.0)
        rows.append(T.bar(days[-1], 100.0, 105.0, 106.0, 102.0, 103.0, 1000.0, 990.0))   # opens 105, closes 103
        d = M.compute_layer1("T", days[-1], db=T.make_db(rows), primary_scope="ALL")["daily"]
        self.assertAlmostEqual(d["close_to_close_pct"], 3.0, places=9)     # 103 vs previous close 100
        self.assertAlmostEqual(d["open_to_close_pct"], (103.0 / 105.0 - 1) * 100, places=9)   # -1.90
        self.assertNotAlmostEqual(d["open_to_close_pct"], d["close_to_close_pct"], places=3)
        self.assertEqual(d["direction"], "advanced")                        # the day is up; it fell from the open


if __name__ == "__main__":
    unittest.main()
