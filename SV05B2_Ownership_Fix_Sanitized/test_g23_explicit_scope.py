"""G2.3: scope authority at the engine, not at a presentation wrapper."""
from contextlib import closing
import hashlib
import inspect
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest import mock

import metrics_v2 as M
import state_engine as S
import milestone1 as G
import test_metrics_v2 as T
import test_eq_enforcement as X
import test_calibration as C

RATIOS = ("spread_ratio", "volume_ratio", "dly_qty_ratio")
WEEK_RATIOS = ("week_range_ratio", "week_volume_ratio", "week_dly_qty_ratio",
               "wtd_range_ratio", "wtd_volume_ratio", "wtd_dly_qty_ratio")


class ExplicitScope(unittest.TestCase):
    def setUp(self):
        self.days = T.trading_days("2026-06-01", 25)
        self.db = T.make_db(T.flat_rows(self.days, dq=500))
        self.addCleanup(Path(self.db).unlink)
        self.day = self.days[-1]

    def test_general_engine_and_loader_reject_omitted_none_and_invalid_scope(self):
        for fn in (M.compute_layer1, M.load_bars):
            with self.subTest(fn=fn.__name__, scope="omitted"):
                with self.assertRaisesRegex(ValueError, "primary_scope"):
                    fn("T", self.day, db=self.db)
            for scope in (None, "", "BE", "eq", False):
                with self.subTest(fn=fn.__name__, scope=scope):
                    with self.assertRaisesRegex(ValueError, "primary_scope"):
                        fn("T", self.day, db=self.db, primary_scope=scope)

    def test_canonical_equity_entry_matches_explicit_eq_and_refuses_overrides(self):
        expected = M.compute_layer1("T", self.day, db=self.db, primary_scope="EQ")
        with mock.patch.object(M, "load_bars", wraps=M.load_bars) as spy:
            self.assertEqual(M.compute_equity("T", self.day, self.db), expected)
            spy.assert_called_once_with("T", self.day, self.db, "EQ")
        for scope in ("ALL", None, "EQ"):
            with self.subTest(scope=scope), self.assertRaises(TypeError):
                M.compute_equity("T", self.day, self.db, primary_scope=scope)

    def test_all_research_is_explicit_logged_and_cannot_reenter_equity(self):
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("update bars set series='BE' where date=?", (self.days[-2],))
            c.execute("update bars set series=NULL where date=?", (self.days[-3],))
        with self.assertLogs(M.__name__, level="INFO") as logs:
            all_rows = M.load_bars("T", self.day, self.db, primary_scope="ALL")
        self.assertTrue(any("ALL research" in line for line in logs.output))
        eq_rows = M.load_bars("T", self.day, self.db, primary_scope="EQ")
        self.assertIn(self.days[-2], set(all_rows.date))
        self.assertIn(self.days[-3], set(all_rows.date))
        self.assertNotIn(self.days[-2], set(eq_rows.date))
        self.assertNotIn(self.days[-3], set(eq_rows.date))
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("update bars set series='BE' where date=?", (self.day,))
        with self.assertRaisesRegex(ValueError, "no stored session"):
            M.compute_equity("T", self.day, self.db)
        self.assertIsNotNone(M.compute_layer1("T", self.day, self.db, primary_scope="ALL"))

    def test_quality_gate_does_not_call_general_all_research_loader(self):
        G.migrate_schema(self.db)
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("update bars set series='BE' where date=?", (self.days[-2],))
        with mock.patch.object(M, "load_bars", side_effect=AssertionError("research loader called")):
            gate = G.gate_daily(self.db, "T", self.day)
        self.assertFalse(gate["price_volume"]["allowed"])
        self.assertTrue(any("series" in r for r in gate["price_volume"]["reasons"]))


class DirectDiacabs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = Path(__file__).resolve().parent / "DIACABS_EQ_Pilot_20261203/diacabs_eq_pilot.sqlite"
        if not cls.source.exists():
            raise unittest.SkipTest("retained source-reconciled DIACABS pilot unavailable")
        cls.digest = hashlib.sha256(cls.source.read_bytes()).hexdigest()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.db = str(Path(cls.tmp.name) / "pilot.sqlite")
        shutil.copy2(cls.source, cls.db)

    @classmethod
    def tearDownClass(cls):
        assert hashlib.sha256(cls.source.read_bytes()).hexdigest() == cls.digest

    def test_exact_three_daily_boundaries_in_general_engine(self):
        for day, n in (("2026-11-16", 8), ("2026-12-02", 19), ("2026-12-03", 20)):
            with self.subTest(day=day):
                m = M.compute_layer1("DIACABS", day, db=self.db, primary_scope="EQ")
                self.assertEqual(m, M.compute_equity("DIACABS", day, self.db))
                d, w = m["daily"], m["weekly"]
                self.assertEqual(d["baseline_sessions_used"], n)
                self.assertEqual(d["baseline_start"], "2026-11-03")
                self.assertIsNotNone(d["dly_pct"])
                for k in RATIOS:
                    if n < 20:
                        self.assertIsNone(d[k], k)
                    else:
                        self.assertIsNotNone(d[k], k)
                self.assertTrue(all(w[k] is None for k in WEEK_RATIOS))
        after = M.compute_equity("DIACABS", "2026-12-03", self.db)["daily"]
        for k, v in zip(RATIOS, (0.7609013754755635, 0.8489062101977684, 0.8950384536758207)):
            self.assertAlmostEqual(after[k], v, places=12)
        al = M.compute_layer1("DIACABS", "2026-12-02", self.db, primary_scope="ALL")["daily"]
        self.assertEqual(al["baseline_start"], "2026-08-03")
        self.assertEqual(al["baseline_sessions_used"], 20)
        self.assertTrue(all(al[k] is not None for k in RATIOS))

    def test_real_special_session_and_incomplete_resumption_week(self):
        m = M.compute_layer1("DIACABS", "2026-11-08", self.db, primary_scope="EQ")
        self.assertEqual(m["daily"]["session_type"], "muhurat")
        self.assertTrue(all(m["daily"][k] is None for k in RATIOS))
        self.assertEqual(m["weekly"]["week_status"], "incomplete_data")
        self.assertIn("2026-11-02", m["weekly"]["week_missing_sessions"])
        self.assertTrue(all(m["weekly"][k] is None for k in WEEK_RATIOS))
        later = M.compute_equity("DIACABS", "2026-11-16", self.db)["weekly"]
        self.assertEqual(later["prior_weeks_used"], 1)  # week beginning 9 Nov only

    def test_synthetic_full_baseline_muhurat_still_withheld(self):
        days = T.trading_days("2026-09-01", 50)
        days = sorted([d for d in days if d < "2026-11-08"] + ["2026-11-08"])
        db = T.make_db(T.flat_rows(days, dq=500))
        self.addCleanup(Path(db).unlink)
        self.assertGreaterEqual(len(days) - 1, 20)
        d = M.compute_layer1("T", "2026-11-08", db, primary_scope="EQ")["daily"]
        self.assertEqual(d["session_type"], "muhurat")
        self.assertTrue(all(d[k] is None for k in RATIOS))


class ReplayScope(unittest.TestCase):
    def test_default_state_run_passes_eq_for_every_daily_weekly_and_forward_load(self):
        days = C._days()
        db = X.build(days, [days[25]])
        self.addCleanup(Path(db).unlink)
        X.add_interruption(db, days[25], days[24], days[26])
        signature_compute = inspect.signature(M.compute_layer1)
        signature_load = inspect.signature(M.load_bars)
        with mock.patch.object(M, "compute_layer1", wraps=M.compute_layer1) as compute, \
             mock.patch.object(M, "load_bars", wraps=M.load_bars) as load:
            result = S.run(db, "T", days[-1])
        self.assertGreater(compute.call_count, 2)
        self.assertGreater(load.call_count, compute.call_count)  # includes forward loader
        for spy, signature in ((compute, signature_compute), (load, signature_load)):
            for invocation in spy.call_args_list:
                self.assertEqual(signature.bind(*invocation.args, **invocation.kwargs)
                                 .arguments.get("primary_scope"), "EQ")
        self.assertTrue(result["candidates"])
        _, events = S.replay(db, "T", days[-1])
        self.assertIn(S.INTERRUPTED, [e["status"] for e in events])


if __name__ == "__main__":
    unittest.main()
