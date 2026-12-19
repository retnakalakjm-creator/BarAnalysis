"""Focused gate tests (A: session type, B: EQ primary scope, C: Delivery independent of OHLCV).
Each test checks the withholding REASON, not only the verdict."""
import math, os, sqlite3, unittest
import milestone1 as M
import metrics_v2 as E
import test_milestone1 as B

def put(db, sym, d, series="EQ", dstatus="ok", dq=500.0, dp=50.0, price=100.0, vol=1000.0):
    c = sqlite3.connect(db)
    c.execute("""INSERT INTO bars(symbol,date,prev_close,open,high,low,close,volume,deliv_qty,deliv_pct,
                 series,series_source,delivery_status,deliv_qty_token,deliv_pct_token)
                 VALUES (?,?,?,?,?,?,?,?,?,?,?,'source_file',?,'','')""",
              (sym, d, price, price, price + 1, price - 1, price, vol, dq, dp, series, dstatus))
    c.commit(); c.close()

def hol(db):
    return M._engine_holidays(db)

class A_SessionType(B.Base):
    def test_clean_but_non_normal_measured_session_is_withheld_with_reason(self):
        for d in ["2026-01-29", "2026-01-30"]:
            put(self.db, "ASX", d)
        put(self.db, "ASX", "2026-02-01")                       # Budget Sunday: clean but special
        self.assertEqual(E.load_bars("ASX", "2026-02-01", self.db, primary_scope="ALL").iloc[-1]["session_type"], "special")
        g = M.gate_daily(self.db, "ASX", "2026-02-01", window_sessions=2)
        self.assertFalse(g["price_volume"]["allowed"])
        self.assertTrue(any("not an ordinary session" in r for r in g["price_volume"]["reasons"]), g["price_volume"]["reasons"])

    def test_non_normal_stored_bar_in_span_is_visible_and_not_used(self):
        # 15 Jan 2026 is a holiday with a stored bar: visible as an observation, not part of the normal baseline
        for d in ["2026-01-12", "2026-01-13", "2026-01-14", "2026-01-16"]:
            put(self.db, "NNB", d)
        put(self.db, "NNB", "2026-01-15")
        self.assertNotEqual(E.load_bars("NNB", "2026-01-15", self.db, primary_scope="ALL").iloc[-1]["session_type"], "normal")
        g = M.gate_daily(self.db, "NNB", "2026-01-16", window_sessions=3)
        self.assertTrue(any(o.startswith("2026-01-15:") for o in g["observations"]), g["observations"])
        self.assertTrue(g["price_volume"]["allowed"], g["price_volume"]["reasons"])

    def test_non_normal_measured_bar_is_withheld_with_reason(self):
        # the same holiday bar as the MEASURED session is used, so the ordinary ratio is withheld
        for d in ["2026-01-12", "2026-01-13", "2026-01-14"]:
            put(self.db, "NNM", d)
        put(self.db, "NNM", "2026-01-15")
        g = M.gate_daily(self.db, "NNM", "2026-01-15", window_sessions=2)
        self.assertFalse(g["price_volume"]["allowed"])
        self.assertTrue(any("not an ordinary session" in r for r in g["price_volume"]["reasons"]), g["price_volume"]["reasons"])

class B_EQScope(B.Base):
    def test_all_be_window_is_withheld_on_eq_primary_scope(self):
        for d in ["2026-03-09", "2026-03-10", "2026-03-11"]:
            put(self.db, "BEW", d, series="BE", dstatus="placeholder", dq=None, dp=None)
        g = M.gate_daily(self.db, "BEW", "2026-03-11", window_sessions=2, require_series="EQ")
        self.assertFalse(g["price_volume"]["allowed"])
        self.assertTrue(any("requires series EQ" in r for r in g["price_volume"]["reasons"]), g["price_volume"]["reasons"])

    def test_same_series_research_override_is_allowed(self):
        # Explicit BE research override; default remains EQ.
        for d in ["2026-03-09", "2026-03-10", "2026-03-11"]:
            put(self.db, "BEW2", d, series="BE", dstatus="placeholder", dq=None, dp=None)
        self.assertFalse(M.gate_daily(self.db, "BEW2", "2026-03-11", window_sessions=2)["price_volume"]["allowed"])
        self.assertTrue(M.gate_daily(self.db, "BEW2", "2026-03-11", window_sessions=2, require_series="BE")["price_volume"]["allowed"])

class C_Delivery(B.Base):
    def test_placeholder_measured_delivery_withholds_delivery_only(self):
        for d in ["2026-03-09", "2026-03-10", "2026-03-11"]:
            put(self.db, "PLM", d, dstatus="ok")
        c = sqlite3.connect(self.db)
        c.execute("UPDATE bars SET delivery_status='placeholder', deliv_qty=NULL, deliv_pct=NULL WHERE symbol='PLM' AND date='2026-03-11'")
        c.commit(); c.close()
        g = M.gate_daily(self.db, "PLM", "2026-03-11", window_sessions=2)
        self.assertTrue(g["price_volume"]["allowed"], g["price_volume"]["reasons"])
        self.assertFalse(g["delivery"]["allowed"])
        self.assertTrue(any("not reported in source" in r for r in g["delivery"]["reasons"]), g["delivery"]["reasons"])

    def test_invalid_measured_delivery_withholds_delivery_only(self):
        for d in ["2026-03-09", "2026-03-10", "2026-03-11"]:
            put(self.db, "INV", d, dstatus="ok")
        c = sqlite3.connect(self.db)
        c.execute("UPDATE bars SET delivery_status='invalid:negative', deliv_qty=NULL, deliv_pct=NULL WHERE symbol='INV' AND date='2026-03-11'")
        c.commit(); c.close()
        g = M.gate_daily(self.db, "INV", "2026-03-11", window_sessions=2)
        self.assertTrue(g["price_volume"]["allowed"])
        self.assertTrue(any("invalid (invalid:negative)" in r for r in g["delivery"]["reasons"]), g["delivery"]["reasons"])

    def test_prior_session_under_quarantine_withholds_delivery_not_price(self):
        for d in ["2026-09-09", "2026-09-10", "2026-09-11", "2026-09-15"]:
            put(self.db, "QPR", d)                             # 11 Sep is quarantined by the migration seed
        g = M.gate_daily(self.db, "QPR", "2026-09-15", window_sessions=3)
        self.assertTrue(g["price_volume"]["allowed"], g["price_volume"]["reasons"])
        self.assertFalse(g["delivery"]["allowed"])
        self.assertIn("2026-09-11", g["delivery"]["integrity_sessions"])
        self.assertTrue(any("delivery integrity withheld" in r for r in g["delivery"]["reasons"]), g["delivery"]["reasons"])

    def _window20(self, measured):
        h = hol(self.db)
        return M._window_sessions(M._previous_session(measured, h), 20, h)

    def test_ordinary_coverage_sixteen_of_twenty_boundary(self):
        measured = "2026-03-02"
        window = self._window20(measured)
        for d in window + [measured]:
            put(self.db, "COV", d)
        c = sqlite3.connect(self.db)   # 5 ordinary placeholders in the baseline: 15 usable, below 16
        for d in window[:5]:
            c.execute("UPDATE bars SET delivery_status='placeholder', deliv_qty=NULL, deliv_pct=NULL WHERE symbol='COV' AND date=?", (d,))
        c.commit(); c.close()
        g = M.gate_daily(self.db, "COV", measured, window_sessions=20)
        self.assertEqual(g["delivery"]["usable"], 15)
        self.assertEqual(g["delivery"]["required_usable"], 16)
        self.assertTrue(any("delivery_baseline_insufficient: 15 usable of 16" in r for r in g["delivery"]["reasons"]))
        self.assertTrue(g["price_volume"]["allowed"])

    def test_ordinary_coverage_exactly_sixteen_is_sufficient(self):
        measured = "2026-03-02"
        window = self._window20(measured)
        for d in window + [measured]:
            put(self.db, "COV2", d)
        c = sqlite3.connect(self.db)   # 4 placeholders: 16 usable, meets the rule
        for d in window[:4]:
            c.execute("UPDATE bars SET delivery_status='placeholder', deliv_qty=NULL, deliv_pct=NULL WHERE symbol='COV2' AND date=?", (d,))
        c.commit(); c.close()
        g = M.gate_daily(self.db, "COV2", measured, window_sessions=20)
        self.assertEqual(g["delivery"]["usable"], 16)
        self.assertTrue(g["delivery"]["allowed"], g["delivery"]["reasons"])

if __name__ == "__main__":
    unittest.main()
