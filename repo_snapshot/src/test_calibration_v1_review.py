"""Calibration review follow-ups: one usability rule for replay and harness (including an invalid-volume
session), refusal of historical rules versions in the store, duplicate exclusions, the broken and challenged
labels, and the estimand status of v1. Written before the changes."""
import sqlite3
import unittest

import calibration as C
import metrics_v2 as M
import state_engine as S
import test_metrics_v2 as T
from test_calibration import _db, _days
import state_engine as _S_scope
_S_scope.DEFAULT_PRIMARY_SCOPE = "ALL"   # synthetic fixtures carry no series label; EQ-only replay is tested in test_eq_flow.py


class OneUsabilityRule(unittest.TestCase):

    def test_invalid_volume_normal_session_is_unusable_in_replay_and_harness(self):
        days = T.trading_days("2026-06-01", 30)
        rows = T.flat_rows(days[:-1], price=100.0, vol=1000.0, dq=990.0)
        rows.append(T.bar(days[-1], 100.0, 100.0, 101.0, 99.0, 100.0, 0.0, 0.0))     # valid OHLC, zero volume
        db = T.make_db(rows)
        d = M.compute_layer1("T", days[-1], db=db)["daily"]
        df = M.load_bars("T", days[-1], db)
        harness_usable = bool(df.iloc[-1]["clean"]) and not bool(df.iloc[-1]["special"])
        self.assertEqual(S._usable(d), harness_usable)
        self.assertFalse(harness_usable)

    def test_the_two_definitions_agree_on_every_session_type_in_a_mixed_history(self):
        days = T.trading_days("2026-06-01", 30)
        rows = T.flat_rows(days, price=100.0, vol=1000.0, dq=990.0)
        for k, vol in [(5, 0.0), (9, -3.0), (14, float("nan"))]:
            r = rows[k]
            rows[k] = (r[0], r[1], r[2], r[3], r[4], r[5], r[6], vol, r[8], r[9])
        # a recognised special session (Muhurat), a holiday-dated stored bar, and a traded weekend bar
        rows.append(T.bar("2026-11-08", 100.0, 100.0, 101.0, 99.0, 100.0, 1000.0, 990.0))
        rows.append(T.bar("2026-09-24", 100.0, 100.0, 101.0, 99.0, 100.0, 1000.0, 990.0))
        rows.append(T.bar("2026-06-06", 100.0, 100.0, 101.0, 99.0, 100.0, 5000.0, 4950.0))
        db = T.make_db(rows, holidays=["2026-09-24"])
        df = M.load_bars("T", "2026-11-08", db)
        seen = set()
        for d in df["date"]:
            day = M.compute_layer1("T", d, db=db)["daily"]
            row = df[df["date"] == d].iloc[0]
            seen.add(row["session_type"])
            self.assertEqual(S._usable(day), bool(row["clean"] and not row["special"]), d)
        self.assertTrue({"muhurat", "unresolved_special", "unclassified_special", "normal"} <= seen, seen)


class RulesVersionProvenance(unittest.TestCase):

    def test_harness_refuses_a_store_holding_another_rules_version(self):
        db = _db(_days(), [T.bar(_days()[25], 91.0, 91.0, 98.0, 90.5, 97.0, 1000.0, 990.0)])
        c = sqlite3.connect(db)
        c.execute("CREATE TABLE state_event_log (symbol TEXT, candidate_id TEXT, event_date TEXT, status TEXT, "
                  "rules_version TEXT, values_hash TEXT, level REAL, evidence TEXT, payload TEXT)")
        c.execute("INSERT INTO state_event_log VALUES ('T','old','2026-06-07','CANDIDATE','3f','h',90.0,'e','{}')")
        c.commit(); c.close()
        with self.assertRaises(ValueError):
            C.build_dataset(db, ["T"], _days()[39])

    def test_harness_accepts_a_store_holding_only_the_current_version(self):
        db = _db(_days(), [T.bar(_days()[25], 91.0, 91.0, 98.0, 90.5, 97.0, 1000.0, 990.0)])
        c = sqlite3.connect(db)
        c.execute("CREATE TABLE state_event_log (symbol TEXT, candidate_id TEXT, event_date TEXT, status TEXT, "
                  "rules_version TEXT, values_hash TEXT, level REAL, evidence TEXT, payload TEXT)")
        c.execute("INSERT INTO state_event_log VALUES ('T','now','2026-06-07','CANDIDATE',?,'h',90.0,'e','{}')",
                  (S.RULES["version"],))
        c.commit(); c.close()
        rows, ex = C.build_dataset(db, ["T"], _days()[39])
        self.assertEqual(len(rows), 1)


class Estimand(unittest.TestCase):

    def test_v1_never_reports_a_predictive_validation_claim(self):
        rows = [{"symbol": s, "split": sp, "label": lab, "fwd_close_pct": v, "rules_version": S.RULES["version"]}
                for s in ["A", "B", "C"] for sp, lab, v in [("train", "CONFIRMED", 3.0), ("train", "FAILED", -3.0),
                                                           ("validation", "CONFIRMED", 3.0), ("validation", "FAILED", -3.0)]
                for _ in range(10)]
        rep = C.summarise(rows, [])
        self.assertFalse(rep["predictive_claims_supported"])
        self.assertEqual(rep["estimand"], C.ESTIMAND)
        for label, status in rep["versions"][S.RULES["version"]]["evidence"].items():
            self.assertNotEqual(status, "validated")                      # the unqualified label is never issued
            self.assertIn(status, {"descriptive", "in-sample signal", C.EVENT_CONDITIONED_VALIDATED})


class DuplicateExclusions(unittest.TestCase):

    def test_an_excluded_candidate_listed_twice_is_refused(self):
        days = _days()
        db = _db(days, [])                                  # candidate at 24, horizon unobservable at an earlier end
        with self.assertRaises(AssertionError):
            C.build_dataset(db, ["T", "T"], days[26])


class ChallengedAndBrokenLabels(unittest.TestCase):

    def test_challenged_without_a_terminal_event_is_challenged_unresolved(self):
        days = _days()
        extra = [T.bar(days[25], 91.0, 91.0, 91.5, 87.0, 88.0, 1000.0, 990.0)]     # deep, mid-range: challenged
        extra += [T.bar(days[26 + k], 88.0 if k == 0 else 90.0, 88.0 if k == 0 else 90.0,
                        90.5, 87.5 if k == 0 else 89.5, 90.0, 1000.0, 990.0) for k in range(13)]
        rows, ex = C.candidate_rows(_db(days, extra), "T", days[39])
        self.assertEqual([r["label"] for r in rows], ["CHALLENGED_UNRESOLVED"])

    def test_confirmed_then_broken_within_horizon_keeps_the_label_and_sets_the_flag(self):
        days = _days()
        extra = [T.bar(days[25], 91.0, 91.0, 98.0, 90.5, 97.0, 1000.0, 990.0),       # confirms
                 T.bar(days[26], 97.0, 97.0, 97.5, 84.0, 85.0, 1000.0, 990.0)]        # later deep close: broken
        rows, ex = C.candidate_rows(_db(days, extra), "T", days[39])
        self.assertEqual(rows[0]["label"], "CONFIRMED")
        self.assertTrue(rows[0]["broken_within_horizon"])


if __name__ == "__main__":
    unittest.main()
