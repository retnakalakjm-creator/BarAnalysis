"""CALIBRATION_PROTOCOL v1: labels, horizon exclusion, candidate identity, fixed split,
rules-version isolation and the evidence threshold. Synthetic histories with hand-set outcomes."""
import unittest

import calibration as C
import state_engine as S
import test_metrics_v2 as T
import state_engine as _S_scope
_S_scope.DEFAULT_PRIMARY_SCOPE = "ALL"   # synthetic fixtures carry no series label; EQ-only replay is tested in test_eq_flow.py


def _db(days, extra):
    """Candidate at day 24 (level 90), the given extra bars, then a continued price chain to day 39
    so every horizon is observable. Each continuation bar opens at the previous close."""
    x = T.bar(days[24], 100.0, 100.0, 100.5, 90.0, 91.0, 3000.0, 990.0)
    rows = T.flat_rows(days[:24], price=100.0, vol=1000.0, dq=990.0) + [x] + list(extra)
    have = {r[1] for r in rows}
    last = max(rows, key=lambda r: r[1])
    prev = last[6]
    for d in days:
        if d > last[1] and d not in have:
            rows.append(T.bar(d, prev, prev, prev + 0.5, prev - 0.5, prev, 1000.0, 990.0))
            prev = prev
    return T.make_db(rows)


def _days():
    return T.trading_days("2026-06-01", 40)


class Labels(unittest.TestCase):

    def test_confirmed_candidate_is_labelled_confirmed(self):
        days = _days()
        y = T.bar(days[25], 91.0, 91.0, 98.0, 90.5, 97.0, 1000.0, 990.0)            # confirms
        rows, ex = C.candidate_rows(_db(days, [y]), "T", days[39])
        self.assertEqual([r["label"] for r in rows], ["CONFIRMED"])

    def test_failed_candidate_is_labelled_failed(self):
        days = _days()
        f = T.bar(days[25], 91.0, 91.0, 91.5, 84.0, 85.0, 1000.0, 990.0)            # deep, weak close
        rows, ex = C.candidate_rows(_db(days, [f]), "T", days[39])
        self.assertEqual([r["label"] for r in rows], ["FAILED"])

    def test_candidate_with_no_terminal_event_is_no_resolution(self):
        days = _days()
        flat = [T.bar(days[25 + k], 90.0, 90.0, 91.0, 89.5, 90.0, 1000.0, 990.0) for k in range(14)]
        rows, ex = C.candidate_rows(_db(days, flat), "T", days[39])
        self.assertEqual([r["label"] for r in rows], ["NO_RESOLUTION"])

    def test_label_precedence_is_the_first_terminal_event(self):
        self.assertEqual(C.label_for([{"status": S.CANDIDATE}, {"status": S.CONFIRMED}, {"status": S.FAILED}])[0],
                         "CONFIRMED")
        self.assertEqual(C.label_for([{"status": S.CANDIDATE}, {"status": S.FAILED}, {"status": S.CONFIRMED}])[0],
                         "FAILED")


class HorizonAndIdentity(unittest.TestCase):

    def test_horizon_not_observable_is_excluded_and_counted(self):
        days = _days()
        rows, ex = C.candidate_rows(_db(days, []), "T", days[26])
        self.assertEqual(rows, [])
        self.assertEqual([e["reason"] for e in ex], ["horizon not observable by dataset end"])

    def test_a_candidate_is_counted_once_even_if_its_symbol_is_listed_twice(self):
        days = _days()
        db = _db(days, [T.bar(days[25], 91.0, 91.0, 98.0, 90.5, 97.0, 1000.0, 990.0)])
        with self.assertRaises(AssertionError):
            C.build_dataset(db, ["T", "T"], days[39])

    def test_split_is_fixed_by_the_protocol_date(self):
        days = _days()
        rows, ex = C.candidate_rows(_db(days, [T.bar(days[25], 91.0, 91.0, 98.0, 90.5, 97.0, 1000.0, 990.0)]),
                                    "T", days[39])
        self.assertEqual(rows[0]["split"], "train")               # opened June 2026, before 31 August
        self.assertEqual(C.SPLIT_DATE, "2026-08-31")


class VersionsAndEvidence(unittest.TestCase):

    def test_rules_versions_are_reported_separately_never_pooled(self):
        base = {"symbol": "T", "candidate_id": "x", "split": "train", "label": "CONFIRMED",
                "fwd_close_pct": 1.0, "rules_version": "3f"}
        rows = [base, {**base, "candidate_id": "y", "rules_version": "3g"}]
        rep = C.summarise(rows, [])
        self.assertEqual(sorted(rep["versions"]), ["3f", "3g"])
        self.assertEqual(rep["versions"]["3f"]["evaluable"], 1)
        self.assertEqual(rep["versions"]["3g"]["evaluable"], 1)

    def test_small_validation_sample_stays_descriptive(self):
        rows = [{"symbol": "T", "split": "train", "label": "CONFIRMED", "fwd_close_pct": 5.0},
                {"symbol": "T", "split": "train", "label": "FAILED", "fwd_close_pct": -5.0},
                {"symbol": "T", "split": "validation", "label": "CONFIRMED", "fwd_close_pct": 5.0},
                {"symbol": "T", "split": "validation", "label": "FAILED", "fwd_close_pct": -5.0}]
        self.assertNotEqual(C.evidence_status(rows, "CONFIRMED"), "validated")

    def test_validated_requires_every_protocol_condition(self):
        rows = []
        for k in range(30):
            sym = ["A", "B", "C"][k % 3]
            rows.append({"symbol": sym, "split": "train", "label": "CONFIRMED", "fwd_close_pct": 3.0})
            rows.append({"symbol": sym, "split": "train", "label": "FAILED", "fwd_close_pct": -3.0})
            rows.append({"symbol": sym, "split": "validation", "label": "CONFIRMED", "fwd_close_pct": 3.0})
            rows.append({"symbol": sym, "split": "validation", "label": "FAILED", "fwd_close_pct": -3.0})
        self.assertEqual(C.evidence_status(rows, "CONFIRMED"), C.EVENT_CONDITIONED_VALIDATED)


if __name__ == "__main__":
    unittest.main()
