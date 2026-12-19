"""Output-consistency checks (Milestone 7 remainder). Each scenario is a real output path; each
invariant must hold on every output. These are the contract, not the calculations."""
import sqlite3
import unittest

import metrics_v2 as M
import test_metrics_v2 as T
from test_direction_reference import _nov_rows


def _scenarios():
    days = T.trading_days("2026-06-01", 25)
    flat = T.flat_rows(days, price=100.0, vol=1000.0, dq=990.0)
    yield "normal", T.make_db(flat), days[-1]
    yield "zero_volume_today", T.make_db(flat[:-1] + [T.bar(days[-1], 100.0, 100.0, 101.0, 99.0, 100.0, 0.0, 0.0)]), days[-1]
    yield "muhurat_day", T.make_db(_nov_rows()), "2026-11-08"
    yield "after_muhurat", T.make_db(_nov_rows()), "2026-11-09"
    yield "holiday_dated_bar", T.make_db(flat[:-1] + [T.bar("2026-09-24", 100.0, 100.0, 101.0, 99.0, 100.0, 1000.0, 990.0)],
                                         holidays=["2026-09-24"]), "2026-09-24"
    yield "missing_prior_reference", T.make_db(flat[:-2] + [flat[-1]]), days[-1]
    # a corporate-action break inside the baseline window
    ca = list(flat)
    r = ca[10]
    ca[10] = (r[0], r[1], r[2] / 2, r[3], r[4], r[5], r[6], r[7], r[8], r[9])
    yield "corporate_action_in_window", T.make_db(ca), days[-1]
    # sufficient valid index history: the index return, beta and excess return are all produced
    import test_index_followups as F
    db, idx_days, _ = F._alternating_db()
    yield "index_beta_history", F._index_db_from(db, F._alternating_db()[2]), idx_days[-1]


class OutputContract(unittest.TestCase):

    def test_declared_keys_are_present_on_every_path(self):
        for name, db, day in _scenarios():
            d = M.compute_layer1("T", day, db=db, primary_scope="ALL")["daily"]
            missing = [k for k in M.DAILY_KEYS if k not in d]
            self.assertEqual(missing, [], name)

    def test_return_fields_come_together(self):
        for name, db, day in _scenarios():
            d = M.compute_layer1("T", day, db=db, primary_scope="ALL")["daily"]
            if d["direction"] is not None:
                self.assertIsNotNone(d["close_to_close_pct"], name)
                self.assertIsNotNone(d["return_reference_close"], name)
                self.assertIsNotNone(d["return_reference_session"], name)
            if d["close_to_close_pct"] is not None:
                self.assertIsNotNone(d["return_reference_session"], name)

    def test_direction_agrees_with_the_sign_of_close_to_close(self):
        for name, db, day in _scenarios():
            d = M.compute_layer1("T", day, db=db, primary_scope="ALL")["daily"]
            if d["direction"] is None:
                continue
            c = d["close_to_close_pct"]
            expected = "advanced" if c > 0 else "declined" if c < 0 else "unchanged"
            self.assertEqual(d["direction"], expected, name)

    def test_clean_implies_valid_ohlc_and_valid_volume(self):
        for name, db, day in _scenarios():
            d = M.compute_layer1("T", day, db=db, primary_scope="ALL")["daily"]
            if d["quarantined"] is False and d["session_type"] == "normal":
                self.assertTrue(d["ohlc_valid"], name)
                self.assertTrue(d["volume_valid"], name)

    def test_policy_is_recorded_whenever_the_calendar_is_covered(self):
        for name, db, day in _scenarios():
            d = M.compute_layer1("T", day, db=db, primary_scope="ALL")["daily"]
            self.assertEqual(d["return_reference_policy"], M.RETURN_REFERENCE_POLICY, name)

    def test_excess_return_needs_both_a_return_and_a_beta(self):
        for name, db, day in _scenarios():
            d = M.compute_layer1("T", day, db=db, primary_scope="ALL")["daily"]
            if d["excess_return_pct"] is not None:
                self.assertIsNotNone(d["close_to_close_pct"], name)
                self.assertIsNotNone(d["beta_60"], name)

    def test_index_return_needs_its_reference_session(self):
        for name, db, day in _scenarios():
            d = M.compute_layer1("T", day, db=db, primary_scope="ALL")["daily"]
            if d["index_c2c_pct"] is not None:
                self.assertIsNotNone(d["index_reference_session"], name)


if __name__ == "__main__":
    unittest.main()
