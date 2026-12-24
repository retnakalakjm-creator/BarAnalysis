"""G2.7 compatibility-adapter regressions using synthetic EQ fixtures only."""
from contextlib import closing
import ast
import os
import sqlite3
import unittest
from unittest.mock import patch

import pandas as pd
import metrics as legacy
import metrics_v2 as M
import test_metrics_v2 as T
import weekly_metrics_update as obsolete_patch

ROOT = os.path.dirname(__file__)


class LegacyForwarder(unittest.TestCase):
    def setUp(self):
        self.days = T.trading_days("2025-01-06", 32)
        rows = [T.bar(day, 100 + i, 100 + i, 103 + i, 98 + i,
                      101 + i, 1000 + 10 * i, 500 + 5 * i, sym="SYN")
                for i, day in enumerate(self.days)]
        self.db = T.make_db(rows)
        self.addCleanup(lambda: os.path.exists(self.db) and os.unlink(self.db))
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("ALTER TABLE bars ADD COLUMN delivery_status TEXT DEFAULT 'ok'")

    def test_direct_eq_delegation(self):
        payload = {"daily": {"spread_ratio": None},
                   "weekly": {"week_status": "incomplete_data"}}
        with patch.object(M, "compute_equity", return_value=payload) as call:
            self.assertIs(legacy.compute_layer1("SYN", self.days[-1], self.db), payload)
            call.assert_called_once_with("SYN", self.days[-1], db=self.db)
            self.assertIs(legacy.daily_metrics("SYN", self.days[-1], self.db), payload["daily"])
            self.assertIs(legacy.weekly_metrics("SYN", self.days[-1], self.db), payload["weekly"])
            self.assertEqual(call.call_count, 3)
        sentinel = object()
        with patch.object(M, "load_bars", return_value=sentinel) as call:
            self.assertIs(legacy.load_bars("SYN", self.days[-1], self.db), sentinel)
            call.assert_called_once_with("SYN", self.days[-1], self.db, primary_scope="EQ")

    def test_forwarders_match_canonical_on_synthetic_history(self):
        for day in self.days[20:]:
            with self.subTest(day=day):
                expected = M.compute_equity("SYN", day, self.db)
                self.assertEqual(legacy.compute_layer1("SYN", day, self.db), expected)
                self.assertEqual(legacy.daily_metrics("SYN", day, self.db), expected["daily"])
                self.assertEqual(legacy.weekly_metrics("SYN", day, self.db), expected["weekly"])

    def test_non_eq_rows_do_not_change_eq_forwarder_result(self):
        day = self.days[-1]
        before = legacy.compute_layer1("SYN", day, self.db)
        with closing(sqlite3.connect(self.db)) as c, c:
            # Insert a BE-only historical session; the EQ primary path must ignore it.
            c.execute("INSERT INTO bars(symbol,date,prev_close,open,high,low,close,volume,"
                      "deliv_qty,deliv_pct,series,delivery_status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                      ("SYN", "2025-02-28", 90, 90, 92, 88, 91, 900, 450, 50, "BE", "ok"))
        self.assertEqual(legacy.compute_layer1("SYN", day, self.db), before)

    def test_adapter_has_no_calculation_or_dataframe_fallback(self):
        for name in ("_none", "_ratio", "_direction", "_week_start"):
            self.assertIs(getattr(legacy, name), getattr(M, name))
        for filename in ("metrics.py", "weekly_metrics_update.py"):
            with open(os.path.join(ROOT, filename), encoding="utf-8") as source:
                tree = ast.parse(source.read())
            self.assertFalse(any(isinstance(n, (ast.BinOp, ast.For, ast.While, ast.IfExp,
                                                ast.ListComp, ast.DictComp))
                                 for n in ast.walk(tree)), filename)
        self.assertIs(obsolete_patch.weekly_metrics, legacy.weekly_metrics)
        self.assertIs(obsolete_patch.compute_layer1, legacy.compute_layer1)
        for fn in (legacy.daily_metrics, legacy.weekly_metrics):
            with self.assertRaises(TypeError):
                fn(pd.DataFrame())
        with self.assertRaises(NotImplementedError):
            legacy._prior_normal(None, 0)
        with self.assertRaises(NotImplementedError):
            legacy.compare_with_app("SYN", self.days[-1])

    def test_missing_interruption_metadata_fails_closed(self):
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("DROP TABLE series_interruptions")
        with self.assertRaisesRegex(RuntimeError, "interruption"):
            legacy.compute_layer1("SYN", self.days[-1], self.db)


if __name__ == "__main__":
    unittest.main()
