"""Gate v6: an independently ingested mismatched baseline row (no separate conflict), tolerance precision, and a later
source disagreeing with a previously valid stored observation. Each test checks the verdict and its reason."""
import sqlite3, unittest
import milestone1 as M
import test_milestone1 as B
import datetime as dt

def run(b, sym, date, dq="500", dp="50.00", vol=1000, label=None, series="EQ"):
    src = dt.date.fromisoformat(date).strftime("%d-%b-%Y")
    f = B.write_src(f"{b.tmp}/{label or sym+date}.csv", [B.src_row(sym, series, src, 100, vol=vol, dq=dq, dp=dp)])
    return M.ingest_file(b.db, f, label or (sym + date))

class IndependentMismatchedBaseline(B.Base):
    def test_mismatch_alone_withholds_rolling_delivery_and_keeps_price(self):
        # 9 and 11 Mar ingested cleanly; 10 Mar is ingested ONCE with a mismatched percentage and no earlier row,
        # so no conflict is created. Only the mismatch can withhold the rolling Delivery verdict.
        run(self, "IMB", "2026-03-09", label="imb-9")
        run(self, "IMB", "2026-03-10", dq="600", dp="50.00", label="imb-10")   # 600/1000 = 60% vs 50% reported
        run(self, "IMB", "2026-03-11", label="imb-11")
        self.assertEqual(self.q("SELECT COUNT(*) FROM conflicts WHERE symbol='IMB'")[0][0], 0)
        self.assertEqual(self.q("SELECT delivery_status FROM bars WHERE symbol='IMB' AND date='2026-03-10'")[0][0],
                         "pct_mismatch")
        g = M.gate_daily(self.db, "IMB", "2026-03-11", window_sessions=2)
        self.assertFalse(g["delivery"]["allowed"])
        self.assertTrue(any("delivery integrity withheld" in r for r in g["delivery"]["reasons"]), g["delivery"]["reasons"])
        self.assertTrue(g["price_volume"]["allowed"], g["price_volume"]["reasons"])

class ToleranceRounding(B.Base):
    def test_difference_just_above_tolerance_with_extra_decimals_is_mismatch(self):
        run(self, "PRC", "2026-03-11", dq="500", dp="50.0601", label="prc-a")   # difference 0.0601 pp > 0.05
        self.assertEqual(self.q("SELECT delivery_status FROM bars WHERE symbol='PRC'")[0][0], "pct_mismatch")
        self.assertIsNone(M.delivery_visible(self.db, "PRC", "2026-03-11")[0])

    def test_difference_just_below_tolerance_with_extra_decimals_is_accepted(self):
        run(self, "PRB", "2026-03-11", dq="500", dp="50.0499", label="prb-a")  # difference 0.0499 pp
        self.assertEqual(M.delivery_visible(self.db, "PRB", "2026-03-11")[0], 50.0499)

    def test_rounding_to_six_places_defines_the_boundary(self):
        # 50.050000001 differs from 50.00 by 0.050000001; rounding to 6 dp gives exactly 0.05, which is accepted.
        run(self, "RND", "2026-03-11", dq="500", dp="50.050000001", label="rnd-a")
        self.assertEqual(self.q("SELECT delivery_status FROM bars WHERE symbol='RND'")[0][0], "ok")

class LaterSourceDisagrees(B.Base):
    def test_valid_stored_observation_then_later_mismatched_source(self):
        run(self, "LAT", "2026-03-11", dq="500", dp="50.00", label="lat-run-1")
        run(self, "LAT", "2026-03-11", dq="500", dp="60.00", label="lat-run-2")   # later source: 60% vs 500/1000=50%
        # stored values are kept; the disagreement is recorded, not written over
        self.assertEqual(self.q("SELECT deliv_qty, deliv_pct, delivery_status FROM bars WHERE symbol='LAT'")[0],
                         (500.0, 50.0, "ok"))
        conf = self.q("SELECT field, stored_value, new_value, stored_run_id, new_run_id FROM conflicts "
                      "WHERE symbol='LAT' AND status='open'")
        fields = {r[0] for r in conf}
        self.assertIn("deliv_pct", fields)
        pct = [r for r in conf if r[0] == "deliv_pct"][0]
        self.assertEqual((pct[3], pct[4]), ("lat-run-1", "lat-run-2"))       # both sources traceable
        runs = {r[0] for r in self.q("SELECT run_id FROM ingest_runs")}
        self.assertTrue({"lat-run-1", "lat-run-2"} <= runs)
        # Delivery display withheld while the discrepancy is open; price and volume remain
        val, reason = M.delivery_visible(self.db, "LAT", "2026-03-11")
        self.assertIsNone(val)
        self.assertIn("under review", reason)
        p = M.price_visible(self.db, "LAT", "2026-03-11")
        self.assertIsNotNone(p["close"])
        self.assertIsNotNone(p["volume"])

if __name__ == "__main__":
    unittest.main()
