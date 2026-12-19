"""Tests for the three review issues: match-before-enrich (1), engine clean and calendar rules (2),
validated Delivery values (3)."""
import os, shutil, sqlite3, tempfile, unittest
import milestone1 as M
import test_milestone1 as B

class Issue1MatchBeforeEnrich(B.Base):
    def test_disagreeing_source_row_does_not_supply_series(self):
        c = sqlite3.connect(self.db)
        c.execute("INSERT INTO bars(symbol,date,prev_close,open,high,low,close,volume,deliv_qty,deliv_pct) "
                  "VALUES ('MMM','2026-08-03',100,100,101,99,100,1000,500,50)")
        c.commit(); c.close()
        f = B.write_src(os.path.join(self.tmp, "m.csv"), [B.src_row("MMM","BE","03-Aug-2026",105,vol=1000,dq="500",dp="50.00")])
        M.ingest_file(self.db, f, "run-m")
        self.assertIsNone(self.q("SELECT series FROM bars WHERE symbol='MMM'")[0][0])
        fields = {r[0] for r in self.q("SELECT field FROM conflicts WHERE symbol='MMM'")}
        self.assertIn("close", fields)
        log = self.q("SELECT old_value FROM enrichment_log WHERE symbol='MMM' AND field='*'")
        self.assertEqual(log[0][0], "withheld")

class Issue2EngineRules(B.Base):
    def test_engine_unclean_bar_in_window_withholds_ratio(self):
        c = sqlite3.connect(self.db)
        for d, hi, lo in [("2026-08-03",101,99),("2026-08-04",101,99),("2026-08-05",90,110)]:   # 5 Aug: high < low
            c.execute("INSERT INTO bars(symbol,date,prev_close,open,high,low,close,volume,deliv_qty,deliv_pct,series) "
                      "VALUES ('UNC',?,100,100,?,?,100,1000,500,50,'EQ')", (d, hi, lo))
        c.commit(); c.close()
        ok, reason = M.daily_ratio_allowed(self.db, "UNC", "2026-08-05", 3)
        self.assertFalse(ok)
        self.assertIn("clean", reason)

    def test_holiday_from_engine_table_is_not_a_missing_session(self):
        c = sqlite3.connect(self.db)
        c.execute("INSERT OR IGNORE INTO holidays(date) VALUES ('2026-01-15')")
        for d in ["2026-01-13","2026-01-14","2026-01-16"]:
            c.execute("INSERT INTO bars(symbol,date,prev_close,open,high,low,close,volume,deliv_qty,deliv_pct,series) "
                      "VALUES ('HOL',?,100,100,101,99,100,1000,500,50,'EQ')", (d,))
        c.commit(); c.close()
        # baseline for 16 Jan is the two normal sessions before it (14 and 13 Jan); 15 Jan is a holiday from the table
        ok, reason = M.daily_ratio_allowed(self.db, "HOL", "2026-01-16", 2)
        self.assertTrue(ok, reason)

    def test_special_session_counts_as_expected_in_transition_interval(self):
        # EQ on 30 Jan, BE on 2 Feb 2026; 1 Feb is the Budget special session with no stored bar
        for i, (d, s) in enumerate([("30-Jan-2026","EQ"),("02-Feb-2026","BE")]):
            M.ingest_file(self.db, B.write_src(os.path.join(self.tmp, f"sp{i}.csv"), [B.src_row("SPE",s,d,100)]), f"rsp{i}")
        t = M.derive_transitions(self.db, "SPE")
        self.assertEqual(t[0]["status"], "uncertain")
        self.assertEqual(t[0]["missing_sessions_between"], 1)

class Issue3DeliveryValidation(B.Base):
    def _one(self, sym, dq, dp, vol=1000, label="v"):
        M.ingest_file(self.db, B.write_src(os.path.join(self.tmp, f"{label}.csv"),
                      [B.src_row(sym,"EQ","03-Aug-2026",100,vol=vol,dq=dq,dp=dp)]), f"run-{label}")

    def test_invalid_classes_are_stored_missing_with_tokens_and_withheld(self):
        cases = {"NEG": ("-5", "50.00", 1000, "invalid:negative"),
                 "OVR": ("1200", "50.00", 1000, "invalid:exceeds_volume"),
                 "PCT": ("500", "150.00", 1000, "invalid:out_of_range"),
                 "NAN": ("nan", "50.00", 1000, "invalid:nonfinite"),
                 "ZVL": ("0", "0.00", 0, "invalid:no_usable_volume")}
        for sym, (dq, dp, vol, expect) in cases.items():
            self._one(sym, dq, dp, vol=vol, label=sym)
            row = self.q("SELECT deliv_qty, deliv_pct, delivery_status, deliv_qty_token, deliv_pct_token "
                         "FROM bars WHERE symbol=?", (sym,))[0]
            self.assertIsNone(row[0], sym); self.assertIsNone(row[1], sym)
            self.assertEqual(row[2], expect, sym)
            self.assertEqual((row[3], row[4]), (dq, dp), sym)
            val, reason = M.delivery_visible(self.db, sym, "2026-08-03")
            self.assertIsNone(val, sym)
            self.assertIn("invalid", reason, sym)

    def test_valid_pair_is_ok_and_shown(self):
        self._one("GOO", "500", "50.00", label="g")
        self.assertEqual(self.q("SELECT delivery_status FROM bars WHERE symbol='GOO'")[0][0], "ok")
        self.assertEqual(M.delivery_visible(self.db, "GOO", "2026-08-03")[0], 50.0)

if __name__ == "__main__":
    unittest.main()
