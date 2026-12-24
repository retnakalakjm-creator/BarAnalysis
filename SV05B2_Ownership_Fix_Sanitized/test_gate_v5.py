"""Gate v5: early-return reasons, Delivery percentage consistency (tolerance policy), and display versus rolling use.
Each test checks the verdict AND its reason."""
import sqlite3, unittest
import milestone1 as M
import test_milestone1 as B

def run(b, sym, date, dq="500", dp="50.00", vol=1000, label=None, series="EQ"):
    import datetime as dt
    src = dt.date.fromisoformat(date).strftime("%d-%b-%Y")
    f = B.write_src(f"{b.tmp}/{label or sym+date}.csv", [B.src_row(sym, series, src, 100, vol=vol, dq=dq, dp=dp)])
    return M.ingest_file(b.db, f, label or (sym + date))

class EarlyReturn(B.Base):
    def test_missing_measured_bar_withholds_both_verdicts_with_reasons(self):
        g = M.gate_daily(self.db, "NOPE", "2026-03-11", window_sessions=2)
        self.assertFalse(g["price_volume"]["allowed"])
        self.assertFalse(g["delivery"]["allowed"])
        self.assertTrue(any("no stored bar" in r for r in g["price_volume"]["reasons"]), g["price_volume"]["reasons"])
        self.assertTrue(any("no stored bar" in r for r in g["delivery"]["reasons"]), g["delivery"]["reasons"])

class PercentageConsistency(B.Base):
    def test_difference_within_tolerance_is_accepted(self):
        run(self, "TOL", "2026-03-11", dq="500", dp="50.04")
        val, reason = M.delivery_visible(self.db, "TOL", "2026-03-11")
        self.assertEqual(val, 50.04)
        self.assertEqual(reason, "ok")

    def test_difference_at_exact_boundary_is_accepted(self):
        run(self, "EDG", "2026-03-11", dq="500", dp="50.05")          # difference is exactly 0.05 pp
        val, reason = M.delivery_visible(self.db, "EDG", "2026-03-11")
        self.assertEqual(val, 50.05, reason)

    def test_difference_above_tolerance_is_withheld_and_both_values_kept(self):
        run(self, "OVR", "2026-03-11", dq="500", dp="50.06")          # difference 0.06 pp: above tolerance
        val, reason = M.delivery_visible(self.db, "OVR", "2026-03-11")
        self.assertIsNone(val)
        self.assertIn("does not match", reason)
        row = self.q("SELECT deliv_qty, deliv_pct, delivery_status FROM bars WHERE symbol='OVR'")[0]
        self.assertEqual((row[0], row[1]), (500.0, 50.06))            # both source values preserved for review
        self.assertEqual(row[2], "pct_mismatch")

    def test_mismatched_baseline_row_is_integrity_withheld_and_price_stays(self):
        prior = ["2026-03-09", "2026-03-10"]
        for i, d in enumerate(prior):
            run(self, "BLM", d, dq="500", dp="50.00", label=f"BLM-{i}")
        run(self, "BLM", "2026-03-11", dq="500", dp="50.00", label="BLM-m")
        run(self, "BLM", "2026-03-10", dq="500", dp="50.20", label="BLM-bad")   # a later source disagrees on 10 Mar
        c = sqlite3.connect(self.db)
        c.execute("UPDATE bars SET delivery_status='pct_mismatch' WHERE symbol='BLM' AND date='2026-03-10'")
        c.commit(); c.close()
        g = M.gate_daily(self.db, "BLM", "2026-03-11", window_sessions=2)
        self.assertFalse(g["delivery"]["allowed"])
        self.assertTrue(any("delivery integrity withheld" in r for r in g["delivery"]["reasons"]), g["delivery"]["reasons"])
        self.assertTrue(g["price_volume"]["allowed"], g["price_volume"]["reasons"])

class DisplayVersusRollingInsufficient(B.Base):
    def test_valid_observation_displays_but_insufficient_history_withholds_rolling(self):
        import metrics_v2 as E
        hol = M._engine_holidays(self.db)
        measured = "2026-03-02"
        window = M._window_sessions(M._previous_session(measured, hol), 20, hol)
        for i, d in enumerate(window + [measured]):
            run(self, "ROL", d, label=f"ROL-{i}")
        c = sqlite3.connect(self.db)              # only 10 of 20 baseline sessions carry usable Delivery
        for d in window[:10]:
            c.execute("UPDATE bars SET delivery_status='placeholder', deliv_qty=NULL, deliv_pct=NULL WHERE symbol='ROL' AND date=?", (d,))
        c.commit(); c.close()
        val, reason = M.delivery_visible(self.db, "ROL", measured)
        self.assertEqual(val, 50.0)                # the individual observation displays
        g = M.gate_daily(self.db, "ROL", measured, window_sessions=20)
        self.assertFalse(g["delivery"]["allowed"])  # the rolling verdict is withheld independently
        self.assertTrue(any("delivery_baseline_insufficient: 10 usable of 16 required" in r
                            for r in g["delivery"]["reasons"]), g["delivery"]["reasons"])
        self.assertTrue(g["price_volume"]["allowed"], g["price_volume"]["reasons"])

if __name__ == "__main__":
    unittest.main()
