"""The 1 February 2026 Budget session is a circular-sourced special session (NSE/CMTR/72349).
Focused regression: its reference, and the provisional flag under both sources. Also: an
inferred source makes the same reading provisional."""
import unittest
from unittest import mock

import metrics_v2 as M
import test_metrics_v2 as T


def _budget_rows():
    days = T.trading_days("2026-01-26", 8)
    rows = T.flat_rows([d for d in days if d < "2026-01-30"], price=100.0, vol=1000.0, dq=990.0)
    rows.append(T.bar("2026-01-30", 100.0, 100.0, 101.0, 99.0, 100.0, 1000.0, 990.0))
    rows.append(T.bar("2026-02-01", 100.0, 100.0, 101.0, 99.0, 100.0, 12000000.0, 11000000.0))
    rows.append(T.bar("2026-02-02", 100.0, 100.0, 101.0, 99.0, 100.5, 1000.0, 990.0))
    return rows


class BudgetSessionReference(unittest.TestCase):

    def test_reading_after_the_budget_uses_1_feb_and_is_not_provisional(self):
        self.assertEqual(M.SPECIAL_SESSION_SOURCES["2026-02-01"], "circular_ref")
        r = M.compute_layer1("T", "2026-02-02", db=T.make_db(_budget_rows()), primary_scope="ALL")["daily"]
        self.assertEqual(r["return_reference_session"], "2026-02-01")
        self.assertFalse(r["reference_provisional"])

    def test_the_same_reading_is_provisional_when_the_source_is_inferred(self):
        sources = dict(M.SPECIAL_SESSION_SOURCES, **{"2026-02-01": "inferred_from_volume"})
        with mock.patch.object(M, "SPECIAL_SESSION_SOURCES", sources):
            r = M.compute_layer1("T", "2026-02-02", db=T.make_db(_budget_rows()), primary_scope="ALL")["daily"]
        self.assertEqual(r["return_reference_session"], "2026-02-01")
        self.assertTrue(r["reference_provisional"])


if __name__ == "__main__":
    unittest.main()
