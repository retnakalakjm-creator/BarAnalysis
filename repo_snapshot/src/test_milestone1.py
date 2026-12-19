"""First-milestone acceptance tests (OPERATIONAL_DESIGN_REV3_9 rev 3.10, section 7). Written before implementation."""
import csv, os, shutil, sqlite3, tempfile, unittest
import milestone1 as M

HDR = ["SYMBOL","SERIES","DATE1","PREV_CLOSE","OPEN_PRICE","HIGH_PRICE","LOW_PRICE","LAST_PRICE",
       "CLOSE_PRICE","AVG_PRICE","TTL_TRD_QNTY","TURNOVER_LACS","NO_OF_TRADES","DELIV_QTY","DELIV_PER"]

def src_row(sym, ser, date, close, vol=1000, dq="500", dp="50.00", prev=None, o=None, h=None, l=None):
    prev = prev if prev is not None else close
    o = o if o is not None else close
    h = h if h is not None else close + 1
    l = l if l is not None else close - 1
    return [sym, ser, date, f"{prev:.2f}", f"{o:.2f}", f"{h:.2f}", f"{l:.2f}", f"{close:.2f}",
            f"{close:.2f}", f"{close:.2f}", str(vol), "1.0", "10", dq, dp]

def write_src(path, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f); w.writerow(HDR); w.writerows(rows)
    return path

def legacy_db(path):
    """A version-1 database as the current app creates it: ten-column bars, no series."""
    c = sqlite3.connect(path)
    c.executescript("""
        CREATE TABLE bars (symbol TEXT, date TEXT, prev_close REAL, open REAL, high REAL,
            low REAL, close REAL, volume REAL, deliv_qty REAL, deliv_pct REAL,
            PRIMARY KEY (symbol, date));
        CREATE TABLE holidays (date TEXT PRIMARY KEY);""")
    c.commit(); c.close()

class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = os.path.join(self.tmp, "working.db")
        legacy_db(self.db)
        M.migrate_schema(self.db)
        # these tests exercise the superseded all-series behaviour explicitly; EQ-only is tested in test_eq_flow.py
        self._scope = M.DEFAULT_PRIMARY_SCOPE
        M.DEFAULT_PRIMARY_SCOPE = "ALL"
    def tearDown(self):
        M.DEFAULT_PRIMARY_SCOPE = self._scope
        shutil.rmtree(self.tmp, ignore_errors=True)
    def q(self, sql, args=()):
        c = sqlite3.connect(self.db); r = c.execute(sql, args).fetchall(); c.close(); return r

class Test01SeriesPreserved(Base):
    def test_eq_be_iv_stored_with_own_series(self):
        f = write_src(os.path.join(self.tmp, "d1.csv"), [
            src_row("AAA","EQ","03-Aug-2026",100), src_row("BBB","BE","03-Aug-2026",50),
            src_row("PGINVIT","IV","03-Aug-2026",90)])
        M.ingest_file(self.db, f, "run-d1")
        got = dict(self.q("SELECT symbol, series FROM bars WHERE date='2026-08-03'"))
        self.assertEqual(got, {"AAA":"EQ","BBB":"BE","PGINVIT":"IV"})

class Test02NoEqOnlyFilter(Base):
    def test_be_session_is_stored_not_discarded(self):
        f = write_src(os.path.join(self.tmp, "d4.csv"), [src_row("DIACABS","BE","04-Aug-2026",200)])
        M.ingest_file(self.db, f, "run-d4")
        self.assertEqual(len(self.q("SELECT * FROM bars WHERE symbol='DIACABS' AND date='2026-08-04'")), 1)

class Test03UncertainTransition(Base):
    def test_gap_between_observations_is_uncertain_not_exact(self):
        # EQ on 14 Aug, no stored bar on 17 Aug (expected session), BE on 18 Aug
        f1 = write_src(os.path.join(self.tmp, "a.csv"), [src_row("ZZZ","EQ","14-Aug-2026",100)])
        f2 = write_src(os.path.join(self.tmp, "b.csv"), [src_row("ZZZ","BE","18-Aug-2026",100)])
        M.ingest_file(self.db, f1, "run-a"); M.ingest_file(self.db, f2, "run-b")
        t = M.derive_transitions(self.db, "ZZZ")
        self.assertEqual(len(t), 1)
        self.assertEqual(t[0]["status"], "uncertain")
        self.assertEqual(t[0]["last_old_session"], "2026-08-14")
        self.assertEqual(t[0]["first_new_session"], "2026-08-18")
        self.assertGreater(t[0]["missing_sessions_between"], 0)

class Test04ExactTransition(Base):
    def test_consecutive_expected_sessions_are_exact(self):
        f1 = write_src(os.path.join(self.tmp, "a.csv"), [src_row("YYY","EQ","03-Aug-2026",100)])
        f2 = write_src(os.path.join(self.tmp, "b.csv"), [src_row("YYY","BE","04-Aug-2026",100)])
        M.ingest_file(self.db, f1, "run-a"); M.ingest_file(self.db, f2, "run-b")
        t = M.derive_transitions(self.db, "YYY")
        self.assertEqual(t[0]["status"], "exact")
        self.assertEqual(t[0]["missing_sessions_between"], 0)

class Test05NoCrossTransitionRatio(Base):
    def test_daily_ratio_withheld_when_window_spans_transition(self):
        rows_eq = [src_row("XXX","EQ",d,100) for d in ["03-Aug-2026","04-Aug-2026","05-Aug-2026"]]
        rows_be = [src_row("XXX","BE",d,100) for d in ["06-Aug-2026","07-Aug-2026"]]
        for i, r in enumerate(rows_eq + rows_be):
            M.ingest_file(self.db, write_src(os.path.join(self.tmp, f"x{i}.csv"), [r]), f"run-x{i}")
        ok, reason = M.daily_ratio_allowed(self.db, "XXX", "2026-08-07", window_sessions=4)
        self.assertFalse(ok)
        self.assertIn("transition", reason)

class Test06TransitionWeek(Base):
    def test_week_labels_by_composition_and_excluded(self):
        # Mixed week: EQ Mon-Tue, BE Wed-Fri (week of 3 Aug 2026)
        days = [("03-Aug-2026","EQ"),("04-Aug-2026","EQ"),("05-Aug-2026","BE"),("06-Aug-2026","BE")]
        for i,(d,s) in enumerate(days):
            M.ingest_file(self.db, write_src(os.path.join(self.tmp, f"m{i}.csv"), [src_row("WWW",s,d,100)]), f"run-m{i}")
        comp, excluded = M.weekly_composition(self.db, "WWW", "2026-08-03")
        self.assertEqual(comp, "mixed_series_week")
        self.assertTrue(excluded)

    def test_transition_on_first_session_is_new_series_only(self):
        # Week of 10 Aug 2026: BE from Monday 10 Aug, EQ before (Friday 7 Aug)
        days = [("07-Aug-2026","EQ"),("10-Aug-2026","BE"),("11-Aug-2026","BE")]
        for i,(d,s) in enumerate(days):
            M.ingest_file(self.db, write_src(os.path.join(self.tmp, f"n{i}.csv"), [src_row("VVV",s,d,100)]), f"run-n{i}")
        comp, excluded = M.weekly_composition(self.db, "VVV", "2026-08-10")
        self.assertEqual(comp, "new_series_only_transition_week")
        self.assertTrue(excluded)

class Test07SeriesConflict(Base):
    def test_conflict_recorded_stored_kept_dependents_withheld_unaffected_available(self):
        M.ingest_file(self.db, write_src(os.path.join(self.tmp, "c1.csv"), [src_row("CCC","EQ","03-Aug-2026",100)]), "run-c1")
        # second source says BE for the same session: series conflict
        M.ingest_file(self.db, write_src(os.path.join(self.tmp, "c2.csv"), [src_row("CCC","BE","03-Aug-2026",100)]), "run-c2")
        conf = M.conflicts_for(self.db, "CCC", "2026-08-03")
        self.assertEqual(len(conf), 1)
        self.assertEqual(conf[0]["field"], "series")
        self.assertEqual(self.q("SELECT series FROM bars WHERE symbol='CCC' AND date='2026-08-03'")[0][0], "EQ")
        # dependent output withheld
        # the baseline is the session before the measured one, so measure 4 Aug against the 3 Aug conflict
        M.ingest_file(self.db, write_src(os.path.join(self.tmp, "c3.csv"), [src_row("CCC","EQ","04-Aug-2026",100)]), "run-c3")
        ok, reason = M.daily_ratio_allowed(self.db, "CCC", "2026-08-04", window_sessions=1)
        self.assertFalse(ok)
        self.assertIn("conflict", reason)
        # unaffected price output available
        p = M.price_visible(self.db, "CCC", "2026-08-03")
        self.assertIsNotNone(p)
        self.assertTrue(p["under_review"])

class Test08DeliveryOnlyConflict(Base):
    def test_delivery_conflict_withholds_delivery_only(self):
        M.ingest_file(self.db, write_src(os.path.join(self.tmp, "e1.csv"), [src_row("DDD","EQ","03-Aug-2026",100,dq="500",dp="50.00")]), "run-e1")
        M.ingest_file(self.db, write_src(os.path.join(self.tmp, "e2.csv"), [src_row("DDD","EQ","03-Aug-2026",100,dq="700",dp="70.00")]), "run-e2")
        conf = M.conflicts_for(self.db, "DDD", "2026-08-03")
        self.assertTrue(any(c["field"] in ("deliv_qty","deliv_pct") for c in conf))
        val, reason = M.delivery_visible(self.db, "DDD", "2026-08-03")
        self.assertIsNone(val)
        p = M.price_visible(self.db, "DDD", "2026-08-03")
        self.assertIsNotNone(p)
        self.assertEqual(p["close"], 100.0)

class Test09PlaceholderIsMissing(Base):
    def test_dash_stored_as_null_with_token_kept(self):
        M.ingest_file(self.db, write_src(os.path.join(self.tmp, "p.csv"), [src_row("PPP","BE","03-Aug-2026",100,dq="-",dp="-")]), "run-p")
        row = self.q("SELECT deliv_qty, deliv_pct, delivery_status FROM bars WHERE symbol='PPP'")[0]
        self.assertIsNone(row[0]); self.assertIsNone(row[1])
        self.assertEqual(row[2], "placeholder")
        val, reason = M.delivery_visible(self.db, "PPP", "2026-08-03")
        self.assertIsNone(val)
        self.assertIn("not reported", reason)

class Test10Quarantine(Base):
    def test_quarantine_survives_reimport_and_other_runs(self):
        # Rows carry a trade date; the rule is keyed by date, so a second file for the same date is also withheld.
        # The 11 September 2026 quarantine is seeded by migrate_schema (first entry of the quarantine table).
        M.ingest_file(self.db, write_src(os.path.join(self.tmp, "q1.csv"), [src_row("QQQ","EQ","11-Sep-2026",100,dq="500",dp="50.00")]), "run-q1")
        # re-import of the same content, and a different file for the same date with the same values (no conflict)
        M.ingest_file(self.db, write_src(os.path.join(self.tmp, "q1b.csv"), [src_row("QQQ","EQ","11-Sep-2026",100,dq="500",dp="50.00")]), "run-q1-reimport")
        M.ingest_file(self.db, write_src(os.path.join(self.tmp, "q2.csv"), [src_row("QQQ","EQ","11-Sep-2026",100,dq="500",dp="50.00")]), "run-q2-different-file")
        val, reason = M.delivery_visible(self.db, "QQQ", "2026-09-11")
        self.assertIsNone(val)
        self.assertIn("pending reconciliation", reason)
        p = M.price_visible(self.db, "QQQ", "2026-09-11")
        self.assertEqual(p["close"], 100.0)
        # only a recorded reviewer release clears it
        M.release_quarantine(self.db, "2026-09-11", "reviewer-1", "NSE original reconciled")
        val2, _ = M.delivery_visible(self.db, "QQQ", "2026-09-11")
        self.assertIsNotNone(val2)

class Test11LifecycleAcrossTransition(Base):
    def test_candidate_crossing_unresolved_transition_has_no_outcome(self):
        f1 = write_src(os.path.join(self.tmp, "l1.csv"), [src_row("LLL","EQ","03-Aug-2026",100)])
        f2 = write_src(os.path.join(self.tmp, "l2.csv"), [src_row("LLL","BE","05-Aug-2026",100)])
        M.ingest_file(self.db, f1, "run-l1"); M.ingest_file(self.db, f2, "run-l2")
        status = M.candidate_outcome_status(self.db, "LLL", opened="2026-08-03", horizon_sessions=5)
        self.assertEqual(status["outcome"], "interrupted")
        self.assertIsNone(status["confirmed_or_failed"])

class Test12FailedMigrationOnCopy(Base):
    def test_failed_copy_discarded_backup_untouched_fresh_copy_restores(self):
        backup = os.path.join(self.tmp, "backup.db")
        shutil.copy(self.db, backup)
        before = open(backup, "rb").read()
        work = os.path.join(self.tmp, "work2.db"); shutil.copy(backup, work)
        # simulate a failure: corrupt the working copy, then discard it
        open(work, "wb").write(b"not a database")
        os.remove(work)
        self.assertEqual(open(backup, "rb").read(), before)
        fresh = os.path.join(self.tmp, "fresh.db"); shutil.copy(backup, fresh)
        M.migrate_schema(fresh)
        c = sqlite3.connect(fresh); self.assertEqual(c.execute("PRAGMA integrity_check").fetchone()[0], "ok"); c.close()

class Test14UnknownSeries(Base):
    def test_null_series_bar_descriptive_only(self):
        c = sqlite3.connect(self.db)
        c.execute("INSERT INTO bars(symbol,date,prev_close,open,high,low,close,volume,deliv_qty,deliv_pct,series,isin,series_source) VALUES ('UUU','2026-08-03',100,100,101,99,100,1000,500,50,NULL,NULL,'unknown')")
        c.commit(); c.close()
        p = M.price_visible(self.db, "UUU", "2026-08-03")
        self.assertEqual(p["close"], 100.0)
        self.assertEqual(p["descriptive_only"], True)
        self.assertEqual(M.derive_transitions(self.db, "UUU"), [])
        ok, reason = M.daily_ratio_allowed(self.db, "UUU", "2026-08-03", window_sessions=1)
        self.assertFalse(ok)

if __name__ == "__main__":
    unittest.main()
