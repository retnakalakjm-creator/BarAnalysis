"""G2.7 adapter regression; no story parity or lifecycle-rule changes."""
import ast
import hashlib
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import pandas as pd
import metrics as legacy
import metrics_v2 as M
import weekly_metrics_update as obsolete_patch

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "DIACABS_EQ_Pilot_20261203/diacabs_eq_pilot.sqlite"

class LegacyForwarder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = shutil.copy2(SOURCE, Path(tmp.name) / "working.sqlite")
        digest = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
        self.addCleanup(lambda: self.assertEqual(hashlib.sha256(SOURCE.read_bytes()).hexdigest(), digest))

    def test_direct_eq_delegation(self):
        payload = {"daily": {"spread_ratio": None}, "weekly": {"week_status": "incomplete_data"}}
        with patch.object(M, "compute_equity", return_value=payload) as call:
            self.assertIs(legacy.compute_layer1("X", "2026-12-03", self.db), payload)
            call.assert_called_once_with("X", "2026-12-03", db=self.db)
            self.assertIs(legacy.daily_metrics("X", "2026-12-03", self.db), payload["daily"])
            self.assertIs(legacy.weekly_metrics("X", "2026-12-03", self.db), payload["weekly"])
            self.assertEqual(call.call_count, 3)
        with patch.object(M, "load_bars", return_value=object()) as call:
            self.assertIs(legacy.load_bars("X", "2026-12-03", self.db), call.return_value)
            call.assert_called_once_with("X", "2026-12-03", self.db, primary_scope="EQ")

    def test_real_boundaries_and_legacy_structure(self):
        for day in ("2026-11-08", "2026-11-09", "2026-11-16", "2026-12-02", "2026-12-03"):
            with self.subTest(day=day):
                f = legacy.compute_layer1("DIACABS", day, self.db)
                self.assertEqual(f, M.compute_equity("DIACABS", day, self.db))
                self.assertEqual(legacy.daily_metrics("DIACABS", day, self.db), f["daily"])
                self.assertEqual(legacy.weekly_metrics("DIACABS", day, self.db), f["weekly"])
        d = legacy.daily_metrics("DIACABS", "2026-11-16", self.db)
        self.assertEqual(d["baseline_sessions_used"], 8)
        self.assertIsNone(d["volume_ratio"])
        self.assertAlmostEqual(d["dly_pct"], 58.82838996806458)
        d = legacy.daily_metrics("DIACABS", "2026-12-02", self.db)
        self.assertEqual(d["baseline_sessions_used"], 19)
        for k in ("spread_ratio","volume_ratio","dly_qty_ratio","dly_pct_zscore",
                  "rolling_20_high","rolling_20_low","broke_20_high","closed_below_20_low"):
            self.assertIsNone(d[k], k)
        d = legacy.daily_metrics("DIACABS", "2026-12-03", self.db)
        self.assertEqual(d["baseline_sessions_used"],20)
        self.assertAlmostEqual(d["spread_ratio"],0.7609013754755635)
        self.assertAlmostEqual(d["volume_ratio"],0.8489062101977684)
        self.assertAlmostEqual(d["dly_qty_ratio"],0.8950384536758207)

    def test_muhurat_return_anchor_and_week_status(self):
        d = legacy.daily_metrics("DIACABS", "2026-11-08", self.db)
        self.assertTrue(d["special_session"])
        self.assertIsNone(d["close_to_close_pct"])
        self.assertIsNone(d["close_location_pct"])
        self.assertIsNone(d["volume_ratio"])
        w = legacy.weekly_metrics("DIACABS","2026-11-08",self.db)
        self.assertEqual(w["week_status"],"incomplete_data")
        self.assertIsNone(w["week_high"])
        d = legacy.daily_metrics("DIACABS", "2026-11-09", self.db)
        self.assertEqual(d["return_reference_session"],"2026-11-08")
        self.assertEqual(d["return_reference_close"],371.35)
        self.assertAlmostEqual(d["close_to_close_pct"],0.08078632018310342)
        self.assertAlmostEqual(d["gap_pct"],1.7099771105426056)
        w = legacy.weekly_metrics("DIACABS","2026-12-03",self.db)
        self.assertEqual(w["prior_weeks_used"],3)
        self.assertIsNone(w["week_close"])
        self.assertEqual(w["wtd_close"],364)

    def test_delivery_mismatch_and_non_eq_cannot_enter(self):
        before = legacy.compute_layer1("DIACABS","2026-12-03",self.db)
        with sqlite3.connect(self.db) as c:
            c.execute("INSERT INTO bars(symbol,date,prev_close,open,high,low,close,volume,deliv_qty,deliv_pct,series,delivery_status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                      ("DIACABS","2026-10-01",100,100,102,99,101,1000,500,50,"BE","ok"))
        self.assertEqual(legacy.compute_layer1("DIACABS","2026-12-03",self.db),before)
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE bars SET deliv_pct=80 WHERE symbol='DIACABS' AND date='2026-12-03'")
        d = legacy.daily_metrics("DIACABS","2026-12-03",self.db)
        self.assertIsNone(d["dly_pct"])
        self.assertIsNone(d["dly_qty_ratio"])
        self.assertIsNone(d["dly_pct_zscore"])
        self.assertEqual(d["volume_ratio"],before["daily"]["volume_ratio"])

    def test_complete_and_wtd_controls_and_delivery_coverage(self):
        days = [d.strftime("%Y-%m-%d") for d in pd.date_range("2026-06-01","2026-12-04")
                if ((d.weekday() < 5 and d.strftime("%Y-%m-%d") not in M.HOLIDAYS_ALL)
                    or d.strftime("%Y-%m-%d") in M.SPECIAL_SESSIONS)]
        with sqlite3.connect(self.db) as c:
            c.executemany("INSERT INTO bars(symbol,date,prev_close,open,high,low,close,volume,deliv_qty,deliv_pct,series,delivery_status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                          [("CTRL",d,100,100,105,95,100,1000,500,50,"EQ","ok") for d in days])
        w = legacy.weekly_metrics("CTRL","2026-12-04",self.db)
        self.assertEqual(w["week_status"],"complete")
        self.assertEqual(w["week_volume_ratio"],1.0)
        self.assertEqual(w["week_range_ratio"],1.0)
        self.assertIsNone(w["week_dly_qty_ratio"])  # 11 Sep quarantine in the baseline
        w = legacy.weekly_metrics("CTRL","2026-12-03",self.db)
        self.assertIsNone(w["week_volume_ratio"])
        self.assertEqual(w["wtd_volume_ratio"],1.0)  # raw deterministic WTD observation
        self.assertFalse(M.story_layer1(self.db,"CTRL","2026-12-03")["availability"]["weekly_comparison_reliable"])
        with sqlite3.connect(self.db) as c:
            for date in [d for d in days if d < "2026-12-03" and d not in M.SPECIAL_SESSIONS][-20:-15]:
                c.execute("UPDATE bars SET deliv_qty=NULL,deliv_pct=NULL,delivery_status='placeholder' WHERE symbol='CTRL' AND date=?",(date,))
        d = legacy.daily_metrics("CTRL","2026-12-03",self.db)
        self.assertEqual(d["baseline_delivery_sessions_used"],15)
        self.assertIsNone(d["dly_qty_ratio"])
        self.assertIsNone(d["dly_pct_median_20"])
        self.assertEqual(d["volume_ratio"],1.0)

    def test_no_legacy_calculations_or_unverified_frame(self):
        for name in ("_none","_ratio","_direction","_week_start"):
            self.assertIs(getattr(legacy,name),getattr(M,name))
        for filename in ("metrics.py","weekly_metrics_update.py"):
            tree = ast.parse((ROOT / filename).read_text())
            self.assertFalse(any(isinstance(n,(ast.BinOp,ast.For,ast.While,ast.IfExp,ast.ListComp,ast.DictComp))
                                 for n in ast.walk(tree)), filename)
        self.assertIs(obsolete_patch.weekly_metrics,legacy.weekly_metrics)
        self.assertIs(obsolete_patch.compute_layer1,legacy.compute_layer1)
        for fn in (legacy.daily_metrics,legacy.weekly_metrics):
            with self.assertRaises(TypeError):
                fn(pd.DataFrame())
        with self.assertRaises(NotImplementedError):
            legacy._prior_normal(None,0)
        with self.assertRaises(NotImplementedError):
            legacy.compare_with_app("DIACABS","2026-12-03")
        with sqlite3.connect(self.db) as c:
            c.execute("DROP TABLE series_interruptions")
        with self.assertRaisesRegex(RuntimeError,"interruption"):
            legacy.compute_layer1("DIACABS","2026-12-03",self.db)

if __name__ == "__main__":
    unittest.main()
