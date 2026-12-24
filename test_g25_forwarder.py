"""G2.5: actual app function body, canonical publication, and EQ schema prerequisite.

Extract app functions with AST as the diagnostic does, since Flask/HTTP are
optional in this test environment. No imitation of the compute implementation.
"""
from contextlib import closing
import ast
import hashlib
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import metrics_v2 as M
import milestone1 as G
import state_engine as S
import test_metrics_v2 as T

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "DIACABS_EQ_Pilot_20261203/diacabs_eq_pilot.sqlite"
TREE = ast.parse((ROOT / "app.py").read_text())
FUNCTIONS = {n.name: n for n in TREE.body if isinstance(n, ast.FunctionDef)}
APP = { }
needed = ["compute", "daily_table", "money", "ratio_txt", "unavail", "fmt", "narrative_input", "build_prompt"]
import pandas as pd
APP["pd"] = pd
exec(compile(ast.Module(body=[FUNCTIONS[n] for n in needed], type_ignores=[]), "app.py", "exec"), APP)

LEGACY_FIELDS = set("""date special_session prev_close open high low close result_pct gap_pct close_loc_pct
spread_ratio volume_ratio delivery_qty_ratio delivery_pct delivery_pct_median_20 sessions_in_baseline
recent_high recent_high_date recent_low recent_low_date prev_session_low effort_result previous_sessions
wk_start wk_status wk_title wk_asof wk_sessions wk_open wk_high wk_low wk_close wk_prev_close
wk_result_pct wk_gap_pct wk_open_to_close_pct wk_close_loc_pct wk_range_ratio wk_volume_ratio
wk_delivery_qty_ratio wk_delivery_pct wk_delivery_pct_median_20 wk_baseline_weeks_used wk_prior_week_start
wk_prior_high wk_prior_low wk_prior_close wk_high_vs_prior_week wk_low_vs_prior_week wk_recent_high_20w
wk_recent_low_20w wk_effort_result wk_previous_weeks wk_daily_summary""".split())

class InterruptionMetadata(unittest.TestCase):
    def setUp(self):
        self.days = T.trading_days("2026-06-01", 25)
        self.db = T.make_db(T.flat_rows(self.days, dq=500))
        self.addCleanup(Path(self.db).unlink)
        self.day = self.days[-1]

    def test_missing_and_incompatible_metadata_fail_closed_in_equity_and_replay(self):
        self.assertEqual(M.compute_equity("T", self.day, self.db)["daily"]["baseline_sessions_used"], 20)
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("DROP TABLE series_interruptions")
        for incompatible in (False, True):
            if incompatible:
                # The original segment query would succeed on this truncated schema.
                with closing(sqlite3.connect(self.db)) as c, c:
                    c.execute("CREATE TABLE series_interruptions(symbol TEXT, first_eq_after TEXT, status TEXT)")
            for fn in (M.compute_equity, lambda sym, day, db: M.compute_layer1(sym, day, db, "EQ"),
                       lambda sym, day, db: S.replay(db, sym, day, primary_scope="EQ")):
                with self.subTest(incompatible=incompatible, fn=fn):
                    with self.assertRaisesRegex(RuntimeError, "series_interruptions"):
                        fn("T", self.day, self.db)
            self.assertEqual(M.compute_layer1("T", self.day, self.db, "ALL")["daily"]["baseline_sessions_used"], 20)

    def test_valid_empty_metadata_and_known_resumption_are_distinct(self):
        self.assertEqual(M.compute_equity("T", self.day, self.db)["daily"]["baseline_sessions_used"], 20)
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("INSERT INTO series_interruptions(symbol,observed_series,first_non_eq_session,first_eq_after,status,cause) VALUES (?,?,?,?,?,?)",
                      ("T", "BE", self.days[10], self.days[20], "closed", "observed_non_eq_series:BE"))
        d = M.compute_equity("T", self.day, self.db)["daily"]
        self.assertEqual(d["baseline_sessions_used"], 4)
        self.assertIsNone(d["spread_ratio"])

class Forwarder(unittest.TestCase):
    def setUp(self):
        if not SOURCE.exists():
            self.fail("retained DIACABS source-reconciled pilot is required for G2.5")
        self.hash = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = str(Path(self.tmp.name) / "work.sqlite")
        shutil.copy2(SOURCE, self.db)
        APP["DB"] = self.db

    def tearDown(self):
        self.assertEqual(hashlib.sha256(SOURCE.read_bytes()).hexdigest(), self.hash)

    def read(self, date, symbol="DIACABS"):
        f = APP["compute"](symbol, date)
        self.assertEqual(set(f), LEGACY_FIELDS)
        self.assertEqual(len(APP["daily_table"](f)), 11)
        # Real prompt consumer: all legacy facts format without failure.
        self.assertIn("Facts", APP["build_prompt"](symbol, f, [], list(f)))
        return f

    def test_forwarder_is_arithmetic_and_branch_free(self):
        tree = FUNCTIONS["compute"]
        self.assertFalse(any(isinstance(n, (ast.BinOp, ast.BoolOp, ast.If,
                                           ast.For, ast.While, ast.Try, ast.comprehension))
                             for n in ast.walk(tree)))
        branches = [n for n in ast.walk(tree) if isinstance(n, ast.IfExp)]
        comparisons = [n for n in ast.walk(tree) if isinstance(n, ast.Compare)]
        self.assertEqual([ast.unparse(n) for n in branches], ["DB if db is None else db"])
        self.assertEqual([ast.unparse(n) for n in comparisons], ["db is None"])
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
        self.assertEqual(len(calls), 1)
        self.assertEqual(ast.unparse(calls[0].func), "M.application_publication_facts")
        with patch.object(M, "application_publication_facts", wraps=M.application_publication_facts) as spy:
            self.read("2026-12-03")
            spy.assert_called_once_with(self.db, "DIACABS", "2026-12-03")

    def test_five_real_cases_and_canonical_value_mapping(self):
        for day, n, valid in (("2026-11-16",8,False),("2026-12-02",19,False),
                              ("2026-12-03",20,True),("2026-11-08",None,False)):
            with self.subTest(day=day):
                f = self.read(day)
                layer = M.story_layer1(self.db, "DIACABS", day)
                d = layer["metrics"]["daily"]
                self.assertEqual(f["sessions_in_baseline"],n)
                for name, key in (("spread_ratio","spread_ratio"), ("volume_ratio","volume_ratio"), ("delivery_qty_ratio","dly_qty_ratio")):
                    self.assertEqual(f[name], d[key] if valid else None)
                self.assertEqual(f["delivery_pct"], layer["delivery_observation_pct"])
                for name in ("wk_range_ratio","wk_volume_ratio","wk_delivery_qty_ratio","wk_result_pct","wk_prior_low"):
                    self.assertIsNone(f[name])
                self.assertEqual(f["wk_status"], layer["availability"]["week_status"])
                if day == "2026-11-08":
                    self.assertTrue(f["special_session"])
                    self.assertEqual(f["wk_status"],"incomplete_data")
                    self.assertIsNone(f["wk_high"])
                    self.assertEqual(f["wk_baseline_weeks_used"],0)
                if day == "2026-11-16":
                    self.assertAlmostEqual(f["delivery_pct"],58.83,places=2)
        self.assertAlmostEqual(self.read("2026-12-03")["spread_ratio"],0.7609013754755635)
        # 3 Dec has only four calendar weeks since return, and the partial
        # resumption week has not entered the eligible Weekly baseline.
        self.assertEqual(self.read("2026-12-03")["wk_baseline_weeks_used"],3)

    def test_gate_denial_not_replaced_by_raw_metric(self):
        # Raw positive ratios are present; override gate ONLY, so test would
        # detect publishing raw metrics instead of Layer 1's eligibility.
        real = M.story_layer1(self.db, "DIACABS", "2026-12-03")
        self.assertIsNotNone(real["metrics"]["daily"]["spread_ratio"])
        denied = dict(real["daily_gate"])
        denied["price_volume"] = {"allowed":False, "reasons":["synthetic denial"]}
        with patch.object(G, "gate_story_daily", return_value=denied):
            f = self.read("2026-12-03")
        self.assertIsNone(f["spread_ratio"])
        self.assertIsNone(f["volume_ratio"])
        self.assertIsNotNone(f["delivery_pct"])

    def test_synthetic_full_baselines_muhurat_wtd_and_complete_week(self):
        days = [d.strftime("%Y-%m-%d") for d in pd.date_range("2026-06-01","2026-12-04")
                if ((d.weekday()<5 and d.strftime("%Y-%m-%d") not in M.HOLIDAYS_ALL)
                    or d.strftime("%Y-%m-%d") in M.SPECIAL_SESSIONS)]
        with closing(sqlite3.connect(self.db)) as c, c:
            for day in days:
                c.execute("INSERT INTO bars(symbol,date,prev_close,open,high,low,close,volume,deliv_qty,deliv_pct,series,delivery_status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                          ("TRACE_SYNTH",day,100,100,105,95,100,1000,500,50,"EQ","ok"))
        f = self.read("2026-11-08","TRACE_SYNTH")
        self.assertTrue(f["special_session"])
        self.assertIsNone(f["spread_ratio"])
        self.assertIsNone(f["volume_ratio"])
        self.assertIsNone(f["delivery_qty_ratio"])
        self.assertEqual(f["delivery_pct"],50)
        wtd = self.read("2026-12-03","TRACE_SYNTH")
        self.assertEqual(wtd["wk_status"],"week to date")
        self.assertIsNone(wtd["wk_range_ratio"])
        self.assertIsNone(wtd["wk_volume_ratio"])
        self.assertEqual(wtd["wk_baseline_weeks_used"],20)
        complete = self.read("2026-12-04","TRACE_SYNTH")
        self.assertEqual(complete["wk_status"], "complete")
        self.assertEqual(complete["wk_volume_ratio"],1.0)
        # The same canonical calculation can withhold range due to comparator
        # eligibility even when the Weekly gate is otherwise satisfied.
        self.assertEqual(complete["wk_range_ratio"], M.story_layer1(self.db,"TRACE_SYNTH","2026-12-04")["metrics"]["weekly"]["week_range_ratio"])
        with closing(sqlite3.connect(self.db)) as c, c:
            for date in [d for d in days if d < "2026-12-03" and d not in M.SPECIAL_SESSIONS][-20:-15]:
                c.execute("UPDATE bars SET deliv_qty=NULL,deliv_pct=NULL,delivery_status='placeholder' WHERE symbol='TRACE_SYNTH' AND date=?",(date,))
        f=self.read("2026-12-03","TRACE_SYNTH")
        self.assertIsNone(f["delivery_qty_ratio"])
        self.assertIsNotNone(f["volume_ratio"])
        self.assertEqual(f["delivery_pct"],50)

    def test_deferred_legacy_fields_are_explicitly_unavailable(self):
        f = self.read("2026-12-03")
        # G2.6 supersedes the temporary G2.5 placeholders: supported
        # facts must return, and denied Weekly comparisons must stay absent.
        for k in ("recent_high_date","recent_low_date","prev_session_low","wk_title","wk_asof",
                  "wk_open","wk_open_to_close_pct","effort_result","previous_sessions",
                  "wk_previous_weeks","wk_daily_summary"):
            self.assertNotIn(f[k], (None, "Unavailable"), k)
        for k in ("wk_gap_pct","wk_recent_high_20w","wk_recent_low_20w"):
            self.assertIsNone(f[k], k)
        self.assertEqual(f["wk_effort_result"], "Unavailable")

    def test_missing_or_paused_session_cannot_publish_old_facts(self):
        for day in ("2026-08-04","2026-12-04"):
            with self.assertRaises(ValueError):
                APP["compute"]("DIACABS",day)


class CredentialConfiguration(unittest.TestCase):
    """Only fake credentials and a mocked transport; never call either service."""
    def setUp(self):
        import os
        from unittest.mock import Mock
        self.transport = Mock()
        self.namespace = {"os": os, "requests": self.transport}
        exec(compile(ast.Module(body=[FUNCTIONS[n] for n in ("parse_provider_body", "call_gemini", "call_groq")],
                                type_ignores=[]), "app.py", "exec"), self.namespace)

    def test_missing_or_blank_credentials_do_not_call_network(self):
        import os
        for provider, variable in (("call_gemini", "GEMINI_API_KEY"), ("call_groq", "GROQ_API_KEY")):
            for env in ({}, {variable: "  "}):
                with self.subTest(provider=provider, configured=bool(env)):
                    with patch.dict(os.environ, env, clear=True):
                        with self.assertRaisesRegex(RuntimeError, "no key set"):
                            self.namespace[provider]("system", "prompt")
        self.transport.post.assert_not_called()

    def test_credentials_read_at_call_time_from_environment(self):
        import os
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-only-gemini"}, clear=True):
            self.transport.post.return_value.json.return_value = {
                "candidates": [{"content": {"parts": [{"text": "mock result"}]}}]}
            self.assertEqual(self.namespace["call_gemini"]("system", "prompt")[1]["candidates"][0]["content"]["parts"][0]["text"], "mock result")
            self.assertTrue(self.transport.post.call_args.args[0].endswith("?key=test-only-gemini"))
        with patch.dict(os.environ, {"GROQ_API_KEY": "test-only-groq"}, clear=True):
            self.transport.post.return_value.json.return_value = {
                "choices": [{"message": {"content": "mock result"}}]}
            self.assertEqual(self.namespace["call_groq"]("system", "prompt")[1]["choices"][0]["message"]["content"], "mock result")
            self.assertEqual(self.transport.post.call_args.kwargs["headers"]["Authorization"],
                             "Bearer test-only-groq")
        self.assertEqual(self.transport.post.call_count, 2)

if __name__ == "__main__":
    unittest.main()
