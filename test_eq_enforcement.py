"""EQ-only enforcement and as-of interruption regression tests.
Fixtures carry series labels (EQ or BE), and interruption bars are genuinely absent, so no EQ bar exists between
the interruption start and its resumption. Each test checks outcomes, not only that a call returns."""
import os, shutil, sqlite3, tempfile, unittest
import milestone1 as M
import state_engine as S
import test_calibration as C
import test_milestone1 as B

def build(days, interrupt_days, series_for_interrupt="BE", labelled=True):
    """Candidate opened at days[24] (level 90). Sessions in interrupt_days are absent (EQ) or BE-labelled rows."""
    import milestone1 as MM
    rows = C.T.flat_rows(days[:24], price=100.0, vol=1000.0, dq=990.0)
    rows.append(C.T.bar(days[24], 100.0, 100.0, 100.5, 90.0, 91.0, 3000.0, 990.0))
    prev = 91.0
    for d in days[25:]:
        if d in interrupt_days:
            if series_for_interrupt is not None:
                rows.append(C.T.bar(d, prev, prev, prev + 0.5, prev - 0.5, prev, 1000.0, 990.0))
            continue
        rows.append(C.T.bar(d, prev, prev, prev + 0.5, prev - 0.5, prev, 1000.0, 990.0))
    db = C.T.make_db(rows)
    MM.migrate_schema(db)
    c = sqlite3.connect(db)
    if labelled:
        c.execute("UPDATE bars SET series='EQ' WHERE date NOT IN (%s)" % ",".join("?" * len(interrupt_days)), interrupt_days)
    if series_for_interrupt and interrupt_days:
        c.execute("UPDATE bars SET series=? WHERE date IN (%s)" % ",".join("?" * len(interrupt_days)),
                  (series_for_interrupt, *interrupt_days))
    c.commit(); c.close()
    return db

def add_interruption(db, start, last_eq, first_eq, status="closed", symbol="T", series="BE"):
    c = sqlite3.connect(db)
    c.execute("""INSERT INTO series_interruptions(symbol, observed_series, first_non_eq_session, last_eq_before,
                 first_eq_after, status, cause, source_run_id) VALUES (?,?,?,?,?,?,?,'t')""",
              (symbol, series, start, last_eq, first_eq, status, f"observed_non_eq_series:{series}"))
    c.commit(); c.close()

class AsOfInterruption(unittest.TestCase):
    def setUp(self):
        self.days = C._days()
        self._s = S.DEFAULT_PRIMARY_SCOPE
        S.DEFAULT_PRIMARY_SCOPE = "EQ"
        self.tmp = tempfile.mkdtemp()
    def tearDown(self):
        S.DEFAULT_PRIMARY_SCOPE = self._s
        shutil.rmtree(self.tmp, ignore_errors=True)
    def statuses(self, events):
        return [e["status"] for e in events]

    def test_as_of_before_interruption_has_no_effect(self):
        d = self.days
        # the BE session is d[25]; the resumption is d[26]. Replay as of d[24] knows nothing of it.
        full = build(d, [d[25]])
        add_interruption(full, d[25], d[24], d[26])
        base = build(d, [d[25]])                      # same bars, no interruption recorded
        _, e_full = S.replay(full, "T", d[24])
        _, e_base = S.replay(base, "T", d[24])
        self.assertEqual([(e["status"], e["event_date"]) for e in e_full],
                         [(e["status"], e["event_date"]) for e in e_base])
        self.assertNotIn(S.INTERRUPTED, self.statuses(e_full))

    def test_as_of_during_interruption_closed_in_full_database_is_interrupted(self):
        d = self.days
        db = build(d, [d[25]])
        add_interruption(db, d[25], d[24], d[26], status="closed")   # full database knows the resumption
        _, ev = S.replay(db, "T", d[25])                             # replay as of a date INSIDE the interruption
        self.assertIn(S.INTERRUPTED, self.statuses(ev))
        self.assertNotIn(S.CONFIRMED, self.statuses(ev))
        self.assertNotIn(S.FAILED, self.statuses(ev))
        self.assertEqual(ev[-1]["event_date"], d[25])                # recorded at the as-of date (no primary bar)

    def test_as_of_after_resumption_remains_interrupted_with_no_outcome(self):
        d = self.days
        db = build(d, [d[25]])
        add_interruption(db, d[25], d[24], d[26], status="closed")
        _, ev = S.replay(db, "T", d[39])
        st = self.statuses(ev)
        self.assertIn(S.INTERRUPTED, st)
        self.assertNotIn(S.CONFIRMED, st)
        self.assertNotIn(S.FAILED, st)
        self.assertEqual([e["event_date"] for e in ev if e["status"] == S.INTERRUPTED], [d[26]])

    def test_database_without_the_resumption_gives_the_same_result_as_of_inside_the_interruption(self):
        d = self.days
        db_full = build(d, [d[25]])
        add_interruption(db_full, d[25], d[24], d[26], status="closed")
        db_partial = build(d[:25] + [], [d[25]])     # only bars through d[24]: resumption not loaded
        # rebuild partial as open interruption with no later bars
        add_interruption(db_partial, d[25], d[24], None, status="open")
        _, e_full = S.replay(db_full, "T", d[25])
        _, e_partial = S.replay(db_partial, "T", d[25])
        self.assertEqual([(e["status"], e["event_date"]) for e in e_full],
                         [(e["status"], e["event_date"]) for e in e_partial])

class OutOfScopeAndNonEqRows(unittest.TestCase):
    def setUp(self):
        self.days = C._days()
        self._s = S.DEFAULT_PRIMARY_SCOPE; self._m = M.DEFAULT_PRIMARY_SCOPE
        S.DEFAULT_PRIMARY_SCOPE = "EQ"; M.DEFAULT_PRIMARY_SCOPE = "EQ"
    def tearDown(self):
        S.DEFAULT_PRIMARY_SCOPE = self._s; M.DEFAULT_PRIMARY_SCOPE = self._m

    def test_out_of_scope_record_is_not_an_interruption_in_replay(self):
        d = self.days
        db = build(d, [d[25]])
        add_interruption(db, d[25], None, None, status="out_of_scope")
        _, ev = S.replay(db, "T", d[39])
        self.assertNotIn(S.INTERRUPTED, [e["status"] for e in ev])

    def test_known_non_eq_bars_in_a_database_are_not_replayed_or_used_by_the_gate(self):
        d = self.days
        # a database that ALREADY holds BE bars from an earlier import (migration does not reclassify rows)
        db = build(d, [d[25], d[26], d[27]], series_for_interrupt="BE")
        days_eq = S._replay_days(db, "T", d[39], "EQ")
        days_all = S._replay_days(db, "T", d[39], "ALL")
        self.assertNotIn(d[25], days_eq)
        self.assertIn(d[25], days_all)
        g = M.gate_daily(db, "T", d[27], window_sessions=2)          # measured session is BE
        self.assertFalse(g["price_volume"]["allowed"])
        self.assertTrue(any("requires series EQ" in r for r in g["price_volume"]["reasons"]), g["price_volume"]["reasons"])

    def test_explicit_all_series_override_is_visible(self):
        d = self.days
        db = build(d, [d[25], d[26], d[27]], series_for_interrupt="BE")
        M.DEFAULT_PRIMARY_SCOPE = "ALL"
        g = M.gate_daily(db, "T", d[27], window_sessions=2)
        self.assertFalse(any("requires series EQ" in r for r in g["price_volume"]["reasons"]), g["price_volume"]["reasons"])

if __name__ == "__main__":
    unittest.main()
