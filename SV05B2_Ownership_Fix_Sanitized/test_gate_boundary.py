"""Gate boundary tests: the measured session's series and transitions that begin ON the measured session."""
import os, shutil, sqlite3, tempfile, unittest
import milestone1 as M
import test_milestone1 as B

def clean_run(b, days, series, prefix):
    for i, d in enumerate(days):
        M.ingest_file(b.db, B.write_src(os.path.join(b.tmp, f"{prefix}{i}.csv"),
                      [B.src_row("NEW", series, d, 100)]), f"{prefix}{i}", primary_scope="ALL")

class FirstNewSeriesSession(B.Base):
    def test_old_series_baseline_withheld_on_first_new_series_session(self):
        # 3 to 6 Aug EQ (clean), 7 Aug BE is the first new-series session (measured day)
        clean_run(self, ["03-Aug-2026","04-Aug-2026","05-Aug-2026","06-Aug-2026"], "EQ", "e")
        M.ingest_file(self.db, B.write_src(os.path.join(self.tmp,"be7.csv"),[B.src_row("NEW","BE","07-Aug-2026",100)]),"be7", primary_scope="ALL")
        ok, reason = M.daily_ratio_allowed(self.db, "NEW", "2026-08-07", 4)
        self.assertFalse(ok)
        self.assertIn("transition", reason)

    def test_resumption_session_withheld_when_baseline_is_other_series(self):
        # 3 to 6 Aug BE (baseline, unknown to EQ), 7 Aug EQ is the resumption session (measured day)
        clean_run(self, ["03-Aug-2026","04-Aug-2026","05-Aug-2026","06-Aug-2026"], "BE", "b")
        M.ingest_file(self.db, B.write_src(os.path.join(self.tmp,"eq7.csv"),[B.src_row("NEW","EQ","07-Aug-2026",100)]),"eq7", primary_scope="ALL")
        ok, reason = M.daily_ratio_allowed(self.db, "NEW", "2026-08-07", 4)
        self.assertFalse(ok)
        self.assertIn("transition", reason)

    def test_same_series_throughout_is_allowed(self):
        clean_run(self, ["03-Aug-2026","04-Aug-2026","05-Aug-2026","06-Aug-2026","07-Aug-2026"], "EQ", "s")
        ok, reason = M.daily_ratio_allowed(self.db, "NEW", "2026-08-07", 4)
        self.assertTrue(ok, reason)

    def test_measured_session_with_unknown_series_withheld(self):
        clean_run(self, ["03-Aug-2026","04-Aug-2026","05-Aug-2026","06-Aug-2026"], "EQ", "u")
        c = sqlite3.connect(self.db)
        c.execute("INSERT INTO bars(symbol,date,prev_close,open,high,low,close,volume,deliv_qty,deliv_pct) "
                  "VALUES ('NEW','2026-08-07',100,100,101,99,100,1000,500,50)")
        c.commit(); c.close()
        ok, reason = M.daily_ratio_allowed(self.db, "NEW", "2026-08-07", 4)
        self.assertFalse(ok)

if __name__ == "__main__":
    unittest.main()
