"""Return reference = immediately previous trading session (Muhurat included). No fallback to an
older normal session. Also: 250-session delivery coverage reported whatever today's validity.
Written before the fix."""
import unittest

import metrics_v2 as M
import state_engine as S
import test_metrics_v2 as T


def _nov_rows(muhurat=True, muhurat_close=104.0, muhurat_vol=1000.0, today_prev=None):
    days = ["2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05", "2026-11-06"]
    rows = T.flat_rows(days, price=100.0, vol=1000.0, dq=990.0)
    if muhurat:
        rows.append(T.bar("2026-11-08", 100.0, 100.0, 105.0, 99.0, muhurat_close, muhurat_vol, 990.0))
    prev = today_prev if today_prev is not None else (muhurat_close if muhurat else 100.0)
    rows.append(T.bar("2026-11-09", prev, prev, prev + 0.5, prev - 2.0, 103.0, 1000.0, 990.0))
    return rows


class NineNovemberReference(unittest.TestCase):

    def test_direction_uses_the_muhurat_close(self):
        d = M.compute_layer1("T", "2026-11-09", db=T.make_db(_nov_rows()), primary_scope="ALL")["daily"]
        self.assertEqual(d["return_reference_session"], "2026-11-08")
        self.assertEqual(d["return_reference_close"], 104.0)
        self.assertEqual(d["direction"], "declined")                 # 103 is below the Muhurat close of 104
        self.assertAlmostEqual(d["close_to_close_pct"], (103.0 / 104.0 - 1) * 100, places=9)

    def test_normal_session_is_kept_as_context_only(self):
        d = M.compute_layer1("T", "2026-11-09", db=T.make_db(_nov_rows()), primary_scope="ALL")["daily"]
        self.assertEqual(d["previous_normal_session"], "2026-11-06")
        self.assertEqual(d["previous_normal_close"], 100.0)

    def test_open_to_close_is_separate(self):
        d = M.compute_layer1("T", "2026-11-09", db=T.make_db(_nov_rows()), primary_scope="ALL")["daily"]
        self.assertAlmostEqual(d["open_to_close_pct"], (103.0 / 104.0 - 1) * 100, places=9)


class NoFallback(unittest.TestCase):

    def test_missing_muhurat_withholds_direction_and_return(self):
        rows = _nov_rows(muhurat=False, today_prev=100.0)
        d = M.compute_layer1("T", "2026-11-09", db=T.make_db(rows), primary_scope="ALL")["daily"]
        self.assertIsNone(d["direction"])
        self.assertIsNone(d["close_to_close_pct"])
        self.assertIsNone(d["return_reference_close"])
        self.assertIn("return_reference_missing", d["notes"])
        self.assertEqual(d["previous_normal_session"], "2026-11-06")   # context survives

    def test_invalid_muhurat_withholds_direction_and_return(self):
        rows = _nov_rows(muhurat=True, muhurat_vol=0.0)                  # Muhurat is unclean (zero volume)
        d = M.compute_layer1("T", "2026-11-09", db=T.make_db(rows), primary_scope="ALL")["daily"]
        self.assertIsNone(d["direction"])
        self.assertIsNone(d["close_to_close_pct"])
        self.assertIn("return_reference_invalid", d["notes"])


class StateEngineConsumesTheSameReference(unittest.TestCase):

    def test_candidate_opening_reads_the_same_close_to_close_field(self):
        d = dict(M.compute_layer1("T", "2026-11-09", db=T.make_db(_nov_rows()), primary_scope="ALL")["daily"])
        d.update({"volume_ratio_median_20": 3.0, "close_location_pct": 20.0,
                  "broke_20_low": True, "tests_of_20bar_low_10": 0})
        self.assertEqual(S._opens(d), d["close_to_close_pct"] < 0)
        self.assertTrue(S._opens(d))                                    # declined against the Muhurat close

    def test_policy_is_recorded_in_the_output_and_the_state_rules(self):
        d = M.compute_layer1("T", "2026-11-09", db=T.make_db(_nov_rows()), primary_scope="ALL")["daily"]
        self.assertEqual(d["return_reference_policy"], M.RETURN_REFERENCE_POLICY)
        self.assertEqual(S.RULES["return_reference_policy"], M.RETURN_REFERENCE_POLICY)


class TwoHundredFiftyCoverageIndependentOfToday(unittest.TestCase):

    def test_coverage_is_reported_when_today_is_invalid(self):
        days = T.trading_days("2026-01-05", 120)
        rows = [T.bar(d, 100.0, 100.0, 101.0, 99.0, 100.0, 1000.0, 990.0) for d in days[:-1]]
        rows.append(T.bar(days[-1], 100.0, 100.0, 101.0, 99.0, 100.0, 0.0, 0.0))   # today: zero volume
        d = M.compute_layer1("T", days[-1], db=T.make_db(rows), primary_scope="ALL")["daily"]
        self.assertFalse(d["volume_valid"])
        self.assertEqual(d["delivery_coverage_250"], 119)


if __name__ == "__main__":
    unittest.main()
