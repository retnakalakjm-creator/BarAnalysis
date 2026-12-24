"""G2.6 isolated helper acceptance; no real reports, provider calls or DB writes."""
from contextlib import closing
import ast
import hashlib
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import pandas as pd
import app
from g3_test_provider import reply
import metrics_v2 as M

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "DIACABS_EQ_Pilot_20261203/diacabs_eq_pilot.sqlite"
FIELDS = """recent_high_date recent_low_date prev_session_low effort_result previous_sessions
wk_title wk_asof wk_open wk_gap_pct wk_open_to_close_pct wk_recent_high_20w wk_recent_low_20w
wk_effort_result wk_previous_weeks wk_daily_summary""".split()

class Helpers(unittest.TestCase):
    def setUp(self):
        env=patch.dict('os.environ',{'GROQ_API_KEY':'mock-only'});env.start();self.addCleanup(env.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.digest = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
        self.db = str(Path(self.tmp.name) / "working.sqlite")
        shutil.copy2(SOURCE,self.db)
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, date TEXT, created TEXT, text TEXT)")
        app.migrate_report_schema(self.db)
        self.addCleanup(lambda: self.assertEqual(hashlib.sha256(SOURCE.read_bytes()).hexdigest(), self.digest))
        patcher = patch.object(app,"DB",self.db)
        patcher.start()
        self.addCleanup(patcher.stop)

    def synthetic(self):
        days = [d.strftime("%Y-%m-%d") for d in pd.date_range("2026-06-01","2026-12-04")
                if ((d.weekday()<5 and d.strftime("%Y-%m-%d") not in M.HOLIDAYS_ALL)
                    or d.strftime("%Y-%m-%d") in M.SPECIAL_SESSIONS)]
        with closing(sqlite3.connect(self.db)) as c, c:
            for day in days:
                c.execute("INSERT INTO bars(symbol,date,prev_close,open,high,low,close,volume,deliv_qty,deliv_pct,series,delivery_status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                          ("TRACE_SYNTH",day,100,100,105,95,100,1000,500,50,"EQ","ok"))
        return days

    def test_all_15_fields_restore_when_evidence_permits(self):
        self.synthetic()
        f=app.compute("TRACE_SYNTH","2026-12-04")
        self.assertEqual(len(f),54)
        for k in FIELDS:
            self.assertNotIn(f[k],(None,"Unavailable"),k)
        self.assertEqual(f["prev_session_low"],95)
        self.assertEqual(f["recent_high_date"],"2026-11-04")
        self.assertEqual(f["recent_low_date"],"2026-11-04")
        self.assertEqual(f["effort_result"],"normal effort, little result")
        self.assertEqual(f["wk_title"],"Weekly conclusion — 30 Nov to 4 Dec 2026 (5 sessions)")
        self.assertEqual(f["wk_asof"],"4 Dec")
        self.assertEqual(f["wk_open"],100)
        self.assertEqual(f["wk_gap_pct"],0)
        self.assertEqual(f["wk_open_to_close_pct"],0)
        self.assertEqual(f["wk_recent_high_20w"],105)
        self.assertEqual(f["wk_recent_low_20w"],95)
        self.assertEqual(f["wk_effort_result"],"normal effort, little result")
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("UPDATE bars SET open=101 WHERE symbol='TRACE_SYNTH' AND date='2026-11-30'")
            c.execute("UPDATE bars SET close=102 WHERE symbol='TRACE_SYNTH' AND date='2026-12-04'")
        changed=app.compute("TRACE_SYNTH","2026-12-04")
        self.assertEqual(changed["wk_open"],101)
        self.assertEqual(changed["wk_gap_pct"],1.0)
        self.assertAlmostEqual(changed["wk_open_to_close_pct"],100/101)
        self.assertEqual(changed["wk_effort_result"],"normal effort, decisive result")

    def test_weekly_facts_and_table_share_canonical_week(self):
        self.synthetic()
        for symbol, day in (("DIACABS","2026-11-08"),("DIACABS","2026-11-27"),
                            ("DIACABS","2026-12-03"),("TRACE_SYNTH","2026-12-04")):
            f=app.compute(symbol,day)
            self.assertEqual(app.weekly_facts(symbol,day),{k:v for k,v in f.items() if k.startswith("wk_")})
            table=app.week_table(symbol,day)
            current=table.loc[table["week"]==f["wk_start"]].iloc[0]
            self.assertEqual(current["n"], f["wk_sessions"])
            self.assertEqual(current["week_status"], f["wk_status"])
            if f["wk_high"] is not None:
                self.assertEqual(current["high"],f["wk_high"])
                self.assertEqual(current["open"],f["wk_open"])
            if day=="2026-11-08":
                self.assertFalse(current["eligible"])
                self.assertIn("2026-11-02",current["missing_full"])
                self.assertIsNone(f["wk_open"])
            elif day=="2026-11-27":
                self.assertTrue(current["eligible"])
                self.assertEqual(f["wk_status"],"complete")
                self.assertEqual(f["wk_sessions"],4)
                self.assertIsNone(f["wk_volume_ratio"])
            elif day=="2026-12-03":
                self.assertFalse(current["eligible"])
                self.assertIsNone(f["wk_range_ratio"])
                self.assertIsNone(f["wk_volume_ratio"])
                self.assertIsNone(f["wk_gap_pct"])
            else:
                self.assertTrue(current["eligible"])
                self.assertEqual(f["wk_volume_ratio"],1.0)

    def test_historical_summaries_use_own_cutoffs_and_never_future_bar(self):
        before=app.compute("DIACABS","2026-12-03")
        p=app.previous_sessions_text("DIACABS","2026-12-03")
        daily=app.daily_summary_text("DIACABS","2026-12-03")
        self.assertEqual(p,before["previous_sessions"])
        self.assertEqual(daily,before["wk_daily_summary"])
        self.assertIn("2026-12-02: result +0.46%, close within range 43.92%, volume vs prior 20 Unavailable",p)
        self.assertNotIn("2026-12-03",p)
        self.assertIn("2026-12-03: result +4.99%, spread 0.76x, volume 0.85x",daily)
        self.assertIn("2026-12-02: result +0.46%, spread Unavailable, volume Unavailable",daily)
        self.assertNotIn("week of 2026-11-02",before["wk_previous_weeks"])
        self.assertIn("week of 2026-11-09",before["wk_previous_weeks"])
        direct=M.canonical_weekly_facts(self.db,"DIACABS","2026-12-03")
        self.assertEqual(direct["daily_summary"],daily)
        self.assertEqual(direct["previous_weeks"],before["wk_previous_weeks"])
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("INSERT INTO bars(symbol,date,prev_close,open,high,low,close,volume,deliv_qty,deliv_pct,series,delivery_status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                      ("DIACABS","2026-12-04",364,364,999,1,500,99999999,100,0.0001,"EQ","ok"))
        self.assertEqual(app.compute("DIACABS","2026-12-03"),before)

    def test_15_of_20_delivery_and_muhurat_still_withheld(self):
        days=self.synthetic()
        with closing(sqlite3.connect(self.db)) as c, c:
            for date in [d for d in days if d<"2026-12-03" and d not in M.SPECIAL_SESSIONS][-20:-15]:
                c.execute("UPDATE bars SET deliv_qty=NULL,deliv_pct=NULL,delivery_status='placeholder' WHERE symbol='TRACE_SYNTH' AND date=?",(date,))
        f=app.compute("TRACE_SYNTH","2026-12-03")
        self.assertIsNone(f["delivery_qty_ratio"])
        self.assertEqual(f["delivery_pct"],50)
        self.assertIsNone(f["wk_volume_ratio"])
        self.assertIsNotNone(f["volume_ratio"])
        f=app.compute("TRACE_SYNTH","2026-11-08")
        self.assertTrue(f["special_session"])
        self.assertEqual(f["effort_result"],"Unavailable")
        self.assertIsNone(f["recent_high_date"])
        self.assertNotIn("2026-11-08",f["wk_daily_summary"])

    def test_helpers_do_not_calculate_metrics(self):
        tree=ast.parse((ROOT/"app.py").read_text())
        for node in tree.body:
            if isinstance(node,ast.FunctionDef) and node.name in {"weekly_facts","week_table","daily_summary_text","previous_sessions_text","compute","week_status","previous_weeks_text","effort_label","result_label"}:
                self.assertFalse(any(isinstance(x,(ast.BinOp,ast.If,ast.For,ast.While))
                                     for x in ast.walk(node)),node.name)
                branches=[ast.unparse(x) for x in ast.walk(node) if isinstance(x,ast.IfExp)]
                self.assertEqual(branches,["DB if db is None else db"] if node.name == "compute" else [])

    def test_flask_routed_story_smoke_without_provider(self):
        # Environment readiness, not Gate 2.8 evidence parity.
        client=app.app.test_client()
        with patch.object(app,"call_groq",return_value=reply("MOCK REPORT — NO LIVE API")), patch.object(app,"write_narrative",wraps=app.write_narrative) as mocked:
            r=client.get("/?symbol=DIACABS&date=2026-12-03&regen=1")
            self.assertEqual(r.status_code,200)
            self.assertIn(b"MOCK REPORT",r.data)
            self.assertIn(b"0.76",r.data)
            facts=mocked.call_args.args[1]
            evidence = facts["story_evidence"]
            self.assertEqual({k:v for k,v in facts.items() if k != "story_evidence"}, app.compute("DIACABS","2026-12-03"))
            self.assertEqual(evidence["metrics"]["close"], facts["close"])
            r=client.get("/weekly?symbol=DIACABS&week=2026-11-30")
            self.assertEqual(r.status_code,200)
            self.assertIn(b"Week to date",r.data)
            r=client.post("/weekly/generate",data={"symbol":"DIACABS","week":"2026-11-23","mode":"regenerate"},follow_redirects=True)
            self.assertEqual(r.status_code,200)
            self.assertIn(b"MOCK REPORT",r.data)
            self.assertEqual(mocked.call_args.args[1]["wk_status"],"complete")
            self.assertNotEqual(mocked.call_args.args[1]["wk_daily_summary"],"Unavailable")

if __name__=="__main__":
    unittest.main()
