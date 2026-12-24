"""Targeted tests for the review gaps (existing NULL-series rows, unknown-series intervals, window completeness,
conflict granularity, Delivery withholding, lifecycle overlap, raw tokens). Written before the fixes."""
import os, shutil, sqlite3, tempfile, unittest
import milestone1 as M
import test_milestone1 as B

class ExistingRowNullSeries(B.Base):
    def test_existing_null_series_row_filled_from_matching_source(self):
        c = sqlite3.connect(self.db)
        c.execute("INSERT INTO bars(symbol,date,prev_close,open,high,low,close,volume,deliv_qty,deliv_pct) "
                  "VALUES ('EEE','2026-08-03',100,100,101,99,100,1000,500,50)")
        c.commit(); c.close()
        f = B.write_src(os.path.join(self.tmp, "e.csv"), [B.src_row("EEE","EQ","03-Aug-2026",100,dq="500",dp="50.00")])
        M.ingest_file(self.db, f, "run-e", primary_scope="ALL")
        row = self.q("SELECT series, series_source FROM bars WHERE symbol='EEE'")[0]
        self.assertEqual(row, ("EQ", "source_file"))
        self.assertEqual(self.q("SELECT COUNT(*) FROM conflicts WHERE symbol='EEE'")[0][0], 0)

class UnknownSeriesInterval(B.Base):
    def test_unknown_series_bar_between_known_series_makes_transition_uncertain(self):
        M.ingest_file(self.db, B.write_src(os.path.join(self.tmp,"u1.csv"),[B.src_row("UUV","EQ","14-Aug-2026",100)]),"r1", primary_scope="ALL")
        c = sqlite3.connect(self.db)   # legacy-style row on 17 Aug, series unknown
        c.execute("INSERT INTO bars(symbol,date,prev_close,open,high,low,close,volume,deliv_qty,deliv_pct) "
                  "VALUES ('UUV','2026-08-17',100,100,101,99,100,1000,500,50)")
        c.commit(); c.close()
        M.ingest_file(self.db, B.write_src(os.path.join(self.tmp,"u2.csv"),[B.src_row("UUV","BE","18-Aug-2026",100)]),"r2", primary_scope="ALL")
        t = M.derive_transitions(self.db, "UUV")
        self.assertEqual(len(t), 1)
        self.assertEqual(t[0]["status"], "uncertain")
        self.assertIn("unknown", t[0]["basis"])

class MissingSessionInRatioWindow(B.Base):
    def test_absent_session_in_window_withholds_ratio(self):
        days = ["03-Aug-2026","04-Aug-2026","06-Aug-2026","07-Aug-2026"]  # 5 Aug absent
        for i, d in enumerate(days):
            M.ingest_file(self.db, B.write_src(os.path.join(self.tmp,f"w{i}.csv"),[B.src_row("WIN","EQ",d,100)]),f"rw{i}", primary_scope="ALL")
        ok, reason = M.daily_ratio_allowed(self.db, "WIN", "2026-08-07", window_sessions=4)
        self.assertFalse(ok)
        self.assertIn("missing", reason)

class ConflictGranularity(B.Base):
    def test_delivery_only_conflict_does_not_withhold_price_ratio(self):
        M.ingest_file(self.db, B.write_src(os.path.join(self.tmp,"prior.csv"),
                      [B.src_row("GGG","EQ","31-Jul-2026",100)]),"prior", primary_scope="ALL")
        for i,(dq,dp) in enumerate([("500","50.00"),("700","70.00")]):
            M.ingest_file(self.db, B.write_src(os.path.join(self.tmp,f"g{i}.csv"),[B.src_row("GGG","EQ","03-Aug-2026",100,dq=dq,dp=dp)]),f"rg{i}", primary_scope="ALL")
        self.assertTrue(M.daily_ratio_allowed(self.db, "GGG", "2026-08-03", 1, measure="price_volume")[0])
        self.assertFalse(M.daily_ratio_allowed(self.db, "GGG", "2026-08-03", 1, measure="delivery")[0])

class DeliveryDependentConflicts(B.Base):
    def test_volume_conflict_withholds_delivery_value(self):
        M.ingest_file(self.db, B.write_src(os.path.join(self.tmp,"v1.csv"),[B.src_row("VVA","EQ","03-Aug-2026",100,vol=1000,dq="500",dp="50.00")]),"rv1", primary_scope="ALL")
        M.ingest_file(self.db, B.write_src(os.path.join(self.tmp,"v2.csv"),[B.src_row("VVA","EQ","03-Aug-2026",100,vol=1200,dq="500",dp="50.00")]),"rv2", primary_scope="ALL")
        val, reason = M.delivery_visible(self.db, "VVA", "2026-08-03")
        self.assertIsNone(val)
    def test_series_conflict_withholds_delivery_value(self):
        M.ingest_file(self.db, B.write_src(os.path.join(self.tmp,"s1.csv"),[B.src_row("SSA","EQ","03-Aug-2026",100)]),"rs1", primary_scope="ALL")
        M.ingest_file(self.db, B.write_src(os.path.join(self.tmp,"s2.csv"),[B.src_row("SSA","BE","03-Aug-2026",100,dq="-",dp="-")]),"rs2", primary_scope="ALL")
        val, reason = M.delivery_visible(self.db, "SSA", "2026-08-03")
        self.assertIsNone(val)

class PartialDeliveryPair(B.Base):
    def test_one_placeholder_field_does_not_expose_the_other(self):
        M.ingest_file(self.db, B.write_src(os.path.join(self.tmp,"pp.csv"),[B.src_row("PPA","EQ","03-Aug-2026",100,dq="-",dp="50.00")]),"rpp", primary_scope="ALL")
        val, reason = M.delivery_visible(self.db, "PPA", "2026-08-03")
        self.assertIsNone(val)

class LifecycleOverlap(B.Base):
    def test_uncertain_interval_starting_in_horizon_interrupts_candidate(self):
        M.ingest_file(self.db, B.write_src(os.path.join(self.tmp,"lo1.csv"),[B.src_row("LOV","EQ","14-Aug-2026",100)]),"rlo1", primary_scope="ALL")
        M.ingest_file(self.db, B.write_src(os.path.join(self.tmp,"lo2.csv"),[B.src_row("LOV","BE","25-Aug-2026",100)]),"rlo2", primary_scope="ALL")
        st = M.candidate_outcome_status(self.db, "LOV", opened="2026-08-17", horizon_sessions=5)
        self.assertEqual(st["outcome"], "interrupted")

class RawTokens(B.Base):
    def test_placeholder_token_retained_in_bar(self):
        M.ingest_file(self.db, B.write_src(os.path.join(self.tmp,"tk.csv"),[B.src_row("TKN","BE","03-Aug-2026",100,dq="-",dp="-")]),"rtk", primary_scope="ALL")
        row = self.q("SELECT deliv_qty_token, deliv_pct_token FROM bars WHERE symbol='TKN'")[0]
        self.assertEqual(row, ("-", "-"))

if __name__ == "__main__":
    unittest.main()
