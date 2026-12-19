"""Direct canonical-engine G2.2 regression tests (synthetic unless explicitly noted)."""
import sqlite3
import unittest
import os
import metrics_v2 as M
import test_metrics_v2 as T

class DeliveryIntegrity(unittest.TestCase):
    def fixture(self, n=125):
        days = T.trading_days("2026-01-05", n)
        # Include exchange special sessions that belong to the calendar span.
        days += [d for d in M.SPECIAL_SESSIONS if days[0] <= d <= days[-1] and d not in days]
        days.sort()
        # Vary valid deliveries to exercise z-score and percentile.
        rows = [T.bar(d, 100, 100, 102, 98, 100, 1000, 400 + (i % 20)*10)
                for i,d in enumerate(days)]
        db = T.make_db(rows)
        self.addCleanup(os.unlink, db)
        with sqlite3.connect(db) as c:
            c.execute("ALTER TABLE bars ADD COLUMN series TEXT DEFAULT 'EQ'")
            c.execute("ALTER TABLE bars ADD COLUMN delivery_status TEXT DEFAULT 'ok'")
        return db, days

    def read(self, db, date):
        return M.compute_layer1("T", date, db=db, primary_scope="EQ")

    def change(self, db, date, sql="deliv_pct=80"):
        with sqlite3.connect(db) as c:
            c.execute("UPDATE bars SET "+sql+" WHERE date=?", (date,))

    def price_unchanged(self, before, after):
        for section, keys in [("daily", ("spread_ratio","volume_ratio","close_location_pct","gap_pct","close_to_close_pct","volume_pct_rank_250")),("weekly",("week_volume_ratio","week_range_ratio","week_status","week_sessions","prior_weeks_used","week_result_pct"))]:
            for k in keys:
                self.assertEqual(before[section][k], after[section][k], k)

    def assert_delivery_withheld(self, d):
        for k in ("dly_qty_ratio","dly_pct_median_20","dly_pct_zscore","delivery_pct_rank_250"):
            self.assertIsNone(d[k], k)

    def test_valid_short_history(self):
        db, days = self.fixture(9)
        d=self.read(db, days[-1])["daily"]
        self.assertIsNotNone(d["dly_pct"])
        self.assertIsNone(d["dly_qty_ratio"])

    def test_measured_mismatch_and_audit(self):
        db,days = self.fixture()
        before=self.read(db,days[-1])
        implied=before["daily"]["dly_pct"]
        self.change(db,days[-1])
        after=self.read(db,days[-1]); d=after["daily"]
        self.assertTrue(d["delivery_pct_mismatch"])
        self.assertIsNone(d["dly_pct"])
        self.assertIsNone(d["delivery_pct_file"])
        self.assertFalse(d["delivery_complete"])
        self.assert_delivery_withheld(d)
        self.assertEqual(d["delivery_audit"]["source_pct"],80)
        self.assertAlmostEqual(d["delivery_audit"]["recomputed_pct"],implied)
        self.price_unchanged(before,after)

    def test_prior_mismatch_preserves_measured_observation(self):
        db,days=self.fixture()
        before=self.read(db,days[-1])
        self.change(db,days[-4])
        after=self.read(db,days[-1]); d=after["daily"]
        self.assertEqual(d["dly_pct"],before["daily"]["dly_pct"])
        self.assert_delivery_withheld(d)
        self.assertIn(days[-4],d["delivery_baseline_integrity_sessions"])
        self.price_unchanged(before,after)

    def test_ordinary_16_and_15_coverage(self):
        db,days=self.fixture()
        prior=[d for d in days[:-1] if d not in M.SPECIAL_SESSIONS][-20:]
        for d in prior[:4]: self.change(db,d,"deliv_qty=NULL,deliv_pct=NULL")
        self.assertIsNotNone(self.read(db,days[-1])["daily"]["dly_qty_ratio"])
        self.change(db,prior[4],"deliv_qty=NULL,deliv_pct=NULL")
        self.assertIsNone(self.read(db,days[-1])["daily"]["dly_qty_ratio"])

    def test_exact_tolerance_and_beyond(self):
        db,days=self.fixture()
        expected=self.read(db,days[-1])["daily"]["dly_pct"]
        self.change(db,days[-1],f"deliv_pct={expected+0.05}")
        self.assertFalse(self.read(db,days[-1])["daily"]["delivery_pct_mismatch"])
        self.change(db,days[-1],f"deliv_pct={expected+0.0501}")
        self.assertTrue(self.read(db,days[-1])["daily"]["delivery_pct_mismatch"])
        self.assertIsNone(self.read(db,days[-1])["daily"]["dly_pct"])

    def test_bad_pair(self):
        for sql in ("deliv_pct=NULL","deliv_pct=101","deliv_qty=-1","deliv_qty=1001","deliv_pct=-1"):
            with self.subTest(sql=sql):
                db,days=self.fixture()
                self.change(db,days[-1],sql)
                d=self.read(db,days[-1])["daily"]
                self.assertIsNone(d["dly_pct"])
                self.assert_delivery_withheld(d)

    def test_weekly_prior_mismatch_measured_total_retained(self):
        db,days=self.fixture()
        cutoff=next(d for d in reversed(days) if M.pd.Timestamp(d).weekday()==4)
        before=self.read(db,cutoff)
        w=before["weekly"]
        self.assertEqual(w["week_status"],"complete")
        self.assertEqual(w["prior_weeks_used"],20)
        self.assertIsNotNone(w["week_dly_qty_ratio"])
        self.change(db,days[days.index(cutoff)-12])
        after=self.read(db,cutoff); w=after["weekly"]
        self.assertEqual(w["week_dly_pct"],before["weekly"]["week_dly_pct"])
        self.assertIsNone(w["week_dly_qty_ratio"])
        self.assertIsNone(w["week_dly_pct_median_20"])
        self.price_unchanged(before,after)

    def test_weekly_measured_mismatch_no_partial_aggregate(self):
        db,days=self.fixture()
        cutoff=next(d for d in reversed(days) if M.pd.Timestamp(d).weekday()==4)
        before=self.read(db,cutoff)
        self.change(db,days[days.index(cutoff)-1])
        after=self.read(db,cutoff); w=after["weekly"]
        self.assertIsNone(w["week_dly_pct"])
        self.assertIsNone(w["week_dly_qty_ratio"])
        self.assertIsNone(w["week_dly_pct_median_20"])
        self.assertTrue(w["delivery_audit"])
        self.price_unchanged(before,after)

    def test_quarantine_and_open_delivery_conflict(self):
        db,days=self.fixture()
        with sqlite3.connect(db) as c:
            c.execute("CREATE TABLE quarantine(trade_date TEXT,field_group TEXT,status TEXT)")
            c.execute("INSERT INTO quarantine VALUES (?,'delivery','active')",(days[-3],))
            c.execute("CREATE TABLE conflicts(symbol TEXT,date TEXT,field TEXT,status TEXT)")
            c.execute("INSERT INTO conflicts VALUES ('T',?,'deliv_pct','open')",(days[-1],))
        d=self.read(db,days[-1])["daily"]
        self.assertIsNone(d["dly_pct"])
        self.assert_delivery_withheld(d)
        self.assertIn(days[-3],d["delivery_baseline_integrity_sessions"])
        self.assertIsNotNone(d["volume_ratio"])

    def test_actual_pilot_delivery_and_synthetic_correction(self):
        from pathlib import Path
        import hashlib, shutil, tempfile
        src = Path(__file__).resolve().parent / "DIACABS_EQ_Pilot_20261203/diacabs_eq_pilot.sqlite"
        if not src.exists():
            self.skipTest("retained DIACABS pilot is not in this checkout")
        digest = hashlib.sha256(src.read_bytes()).hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "copy.sqlite")
            shutil.copy2(src, db)
            def read(day):
                return M.compute_layer1("DIACABS", day, db=db, primary_scope="EQ")
            short = read("2026-11-16")["daily"]
            self.assertEqual(short["baseline_sessions_used"],8)
            self.assertAlmostEqual(short["dly_pct"],58.828389968,places=6)
            self.assertIsNone(short["dly_qty_ratio"])
            before = read("2026-12-03")
            self.assertAlmostEqual(before["daily"]["dly_pct"],56.723430786,places=6)
            self.assertIsNotNone(before["daily"]["dly_qty_ratio"])
            self.change(db,"2026-12-03")
            after = read("2026-12-03")
            self.assert_delivery_withheld(after["daily"])
            self.assertIsNone(after["daily"]["dly_pct"])
            self.price_unchanged(before,after)
        self.assertEqual(hashlib.sha256(src.read_bytes()).hexdigest(),digest)

    def test_eq_lifecycle_control_keeps_candidate_and_confirmation(self):
        import state_engine as S
        days = T.trading_days("2026-06-01",26)
        rows = T.flat_rows(days[:24],dq=500)
        rows += [T.bar(days[24],100,100,100.5,90,91,3000,990),
                 T.bar(days[25],91,91,98,90.5,97,1000,500)]
        db = T.make_db(rows)
        self.addCleanup(os.unlink,db)
        with sqlite3.connect(db) as c:
            c.execute("ALTER TABLE bars ADD COLUMN series TEXT DEFAULT 'EQ'")
            c.execute("ALTER TABLE bars ADD COLUMN delivery_status TEXT DEFAULT 'ok'")
        _, before = S.replay(db,"T",days[-1],primary_scope="EQ")
        self.assertEqual([e["status"] for e in before],[S.CANDIDATE,S.CONFIRMED])
        self.change(db,days[24])
        _, after = S.replay(db,"T",days[-1],primary_scope="EQ")
        self.assertEqual([e["status"] for e in after],[S.CANDIDATE,S.CONFIRMED])
        self.assertEqual([(e["event_date"],e["status"]) for e in before],[(e["event_date"],e["status"]) for e in after])

    def test_older_mismatch_removes_delivery_materiality_not_daily_ratio(self):
        db,days=self.fixture()
        # Today's valid delivery is extreme relative to the history.
        self.change(db,days[-1],"deliv_qty=900,deliv_pct=90")
        before=self.read(db,days[-1])["daily"]
        self.assertIn("delivery_extreme",before["materiality_triggers"])
        self.change(db,days[-40])
        after=self.read(db,days[-1])["daily"]
        self.assertIsNone(after["delivery_pct_rank_250"])
        self.assertNotIn("delivery_extreme",after["materiality_triggers"])
        self.assertIn(days[-40],after["delivery_250_integrity_sessions"])
        self.assertEqual(before["dly_qty_ratio"],after["dly_qty_ratio"])
        self.assertEqual(before["volume_ratio"],after["volume_ratio"])
