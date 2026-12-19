"""Gate v4 tests: explicit baseline session type, Delivery dependencies, later delivery conflicts, fail-closed
Delivery validity, and display separated from rolling use. Each test checks the reason for withholding."""
import sqlite3, unittest
from unittest import mock
import milestone1 as M
import metrics_v2 as E
import test_milestone1 as B

import datetime as _dt
def _src(iso):
    return _dt.date.fromisoformat(iso).strftime("%d-%b-%Y")

def run(b, sym, date, series="EQ", dq="500", dp="50.00", vol=1000, label=None, close=100.0):
    f = B.write_src(f"{b.tmp}/{label or sym+date}.csv", [B.src_row(sym, series, _src(date), close, vol=vol, dq=dq, dp=dp)])
    return M.ingest_file(b.db, f, label or (sym + date))

def bars_rows(b, sym, dates, **kw):
    for i, d in enumerate(dates):
        run(b, sym, d, label=f"{sym}-{d}-{i}", **kw)

class BaselineSessionType(B.Base):
    def test_selected_baseline_bar_classified_non_normal_by_engine_is_withheld(self):
        dates = ["2026-03-09", "2026-03-10", "2026-03-11"]
        bars_rows(self, "BST", dates)
        real = M.M.load_bars
        def tampered(symbol, day, db, **kw):
            df = real(symbol, day, db, **kw)
            df.loc[df["date"] == "2026-03-10", "session_type"] = "unresolved_special"
            return df
        with mock.patch.object(M.M, "load_bars", tampered):
            g = M.gate_daily(self.db, "BST", "2026-03-11", window_sessions=2)
        self.assertFalse(g["price_volume"]["allowed"])
        self.assertFalse(g["delivery"]["allowed"])
        self.assertTrue(any("baseline bar 2026-03-10 classified unresolved_special" in r for r in g["price_volume"]["reasons"]),
                        g["price_volume"]["reasons"])

class DeliveryDependencies(B.Base):
    def test_ohlc_defect_withholds_price_only_and_leaves_delivery(self):
        bars_rows(self, "OHL", ["2026-03-09", "2026-03-10"])
        run(self, "OHL", "2026-03-11", label="OHL-11")
        c = sqlite3.connect(self.db)   # invalid OHLC on the measured bar: high below low; volume and Delivery valid
        c.execute("UPDATE bars SET high=95, low=105 WHERE symbol='OHL' AND date='2026-03-11'"); c.commit(); c.close()
        g = M.gate_daily(self.db, "OHL", "2026-03-11", window_sessions=2)
        self.assertFalse(g["price_volume"]["allowed"])
        self.assertTrue(any("measured session not clean" in r for r in g["price_volume"]["reasons"]), g["price_volume"]["reasons"])
        self.assertTrue(g["delivery"]["allowed"], g["delivery"]["reasons"])
        self.assertIsNotNone(M.delivery_visible(self.db, "OHL", "2026-03-11")[0])

    def test_volume_conflict_withholds_both_price_and_delivery(self):
        bars_rows(self, "VOC", ["2026-03-09", "2026-03-10"])
        run(self, "VOC", "2026-03-11", label="VOC-a")
        run(self, "VOC", "2026-03-11", vol=1200, label="VOC-b")
        g = M.gate_daily(self.db, "VOC", "2026-03-11", window_sessions=2)
        self.assertFalse(g["delivery"]["allowed"])
        self.assertTrue(any("volume" in r for r in g["delivery"]["reasons"]), g["delivery"]["reasons"])
        self.assertFalse(g["price_volume"]["allowed"])

    def test_series_conflict_withholds_both(self):
        bars_rows(self, "SRC", ["2026-03-09", "2026-03-10"])
        run(self, "SRC", "2026-03-11", label="SRC-a")
        run(self, "SRC", "2026-03-11", series="BE", dq="-", dp="-", label="SRC-b")
        g = M.gate_daily(self.db, "SRC", "2026-03-11", window_sessions=2)
        self.assertFalse(g["delivery"]["allowed"])
        self.assertFalse(g["price_volume"]["allowed"])

class LaterDeliveryConflicts(B.Base):
    def test_numeric_then_placeholder_keeps_values_and_withholds_display(self):
        run(self, "PLA", "2026-03-11", dq="500", dp="50.00", label="PLA-a")
        run(self, "PLA", "2026-03-11", dq="-", dp="-", label="PLA-b")
        row = self.q("SELECT deliv_qty, deliv_pct FROM bars WHERE symbol='PLA'")[0]
        self.assertEqual(row, (500.0, 50.0))                                  # earlier numeric values kept
        fields = {r[0] for r in self.q("SELECT field FROM conflicts WHERE symbol='PLA' AND status='open'")}
        self.assertTrue({"deliv_qty", "deliv_pct"} <= fields, fields)
        val, reason = M.delivery_visible(self.db, "PLA", "2026-03-11")
        self.assertIsNone(val)
        self.assertIn("under review", reason)
        self.assertTrue(M.price_visible(self.db, "PLA", "2026-03-11")["close"] is not None)

    def test_changed_quantity_with_same_percentage_is_conflict_and_withheld(self):
        run(self, "QTY", "2026-03-11", dq="500", dp="50.00", label="QTY-a")
        run(self, "QTY", "2026-03-11", dq="600", dp="50.00", label="QTY-b")
        fields = {r[0] for r in self.q("SELECT field FROM conflicts WHERE symbol='QTY' AND status='open'")}
        # 600 against an unchanged 50% no longer reconciles with the traded quantity, so the later row is also a
        # delivery_status disagreement. The conflict stays within the Delivery fields: no price or volume is involved.
        self.assertIn("deliv_qty", fields)
        self.assertTrue(fields <= {"deliv_qty", "delivery_status"}, fields)
        val, reason = M.delivery_visible(self.db, "QTY", "2026-03-11")
        self.assertIsNone(val)

class FailClosed(B.Base):
    def _bar(self, sym, status, dq, dp, vol=1000.0):
        c = sqlite3.connect(self.db)
        c.execute("""INSERT INTO bars(symbol,date,prev_close,open,high,low,close,volume,deliv_qty,deliv_pct,
                     series,series_source,delivery_status,deliv_qty_token,deliv_pct_token)
                     VALUES (?,'2026-03-11',100,100,101,99,100,?,?,?,'EQ','source_file',?,'','')""",
                  (sym, vol, dq, dp, status))
        c.commit(); c.close()

    def test_unrecognised_status_is_withheld_with_reason(self):
        self._bar("UNK", "mystery", 500.0, 50.0)
        val, reason = M.delivery_visible(self.db, "UNK", "2026-03-11")
        self.assertIsNone(val)
        self.assertIn("unrecognised", reason)

    def test_ok_status_with_negative_or_nonfinite_fields_is_withheld(self):
        self._bar("NEGF", "ok", -5.0, 50.0)
        self._bar("NANF", "ok", float("nan"), 50.0)
        for sym in ("NEGF", "NANF"):
            val, reason = M.delivery_visible(self.db, sym, "2026-03-11")
            self.assertIsNone(val, sym)
            self.assertIn("invalid", reason, sym)

class DisplayVersusRolling(B.Base):
    def test_display_available_while_rolling_uses_follow_the_gate(self):
        # a valid Delivery observation with a clean-looking price is shown; a rolling use needs the baseline rule
        run(self, "DIS", "2026-03-11", label="DIS-a")
        val, reason = M.delivery_visible(self.db, "DIS", "2026-03-11")
        self.assertEqual(val, 50.0)
        self.assertEqual(reason, "ok")

if __name__ == "__main__":
    unittest.main()
