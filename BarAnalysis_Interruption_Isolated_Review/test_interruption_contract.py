"""Regression tests for the isolated interruption-date pilot."""
import copy
import datetime as dt
import sqlite3
import unittest

import milestone1 as M
import state_engine as S
import test_calibration as C
import test_eq_enforcement as E


class InterruptionContract(unittest.TestCase):
    def fixture(self):
        d = C._days()
        db = E.build(d, [d[25]])
        E.add_interruption(db, d[25], d[24], d[26])
        return db, d

    def test_weekly_result_does_not_expose_future_effective_date(self):
        dates = ["2026-03-02", "2026-03-03"]
        db = C.T.make_db(C.T.flat_rows(dates, price=100.0, vol=1000.0, dq=500.0))
        M.migrate_schema(db)
        with sqlite3.connect(db) as c:
            c.execute("UPDATE bars SET series='EQ'")
        asof = "2026-03-03"
        before = M.gate_weekly(db, "T", asof)
        E.add_interruption(db, "2026-03-05", asof, None, status="open")
        after = M.gate_weekly(db, "T", asof)
        self.assertEqual(before, after)
        self.assertNotIn("2026-03-05", str(after))

    def test_date_and_payload_are_stable_during_pause_and_after_resumption(self):
        db, d = self.fixture()
        _, paused = S.replay(db, "T", d[25], primary_scope="EQ")
        _, resumed = S.replay(db, "T", d[26], primary_scope="EQ")
        def interrupted(events):
            return [e for e in events if e["status"] == S.INTERRUPTED]
        self.assertEqual(len(interrupted(paused)), 1)
        self.assertEqual(interrupted(paused), interrupted(resumed))
        event = interrupted(paused)[0]
        self.assertEqual(event["event_date"], d[25])
        self.assertTrue(all(v is None for v in event["payload"].values()))
        with sqlite3.connect(db) as c:
            row = c.execute("SELECT first_non_eq_session,first_eq_after FROM series_interruptions").fetchone()
        self.assertEqual(row, (d[25], d[26]))

    def test_diacabs_dates_remain_distinct_in_synthetic_replay(self):
        prior = []
        day = dt.date(2026, 8, 2)
        while len(prior) < 24:
            if day.weekday() < 5 and day.isoformat() not in M.M.HOLIDAYS_ALL and day.isoformat() not in M.M.SPECIAL_SESSIONS:
                prior.append(day.isoformat())
            day -= dt.timedelta(days=1)
        rows = C.T.flat_rows(sorted(prior), price=100.0, vol=1000.0, dq=500.0)
        rows.append(C.T.bar("2026-08-03", 100, 100, 100.5, 90, 91, 3000, 500))
        rows.append(C.T.bar("2026-11-03", 91, 91, 92, 90, 91, 1000, 500))
        db = C.T.make_db(rows)
        M.migrate_schema(db)
        with sqlite3.connect(db) as c:
            c.execute("UPDATE bars SET series='EQ'")
        E.add_interruption(db, "2026-08-04", "2026-08-03", "2026-11-03")
        for asof in ("2026-09-01", "2026-11-03"):
            _, events = S.replay(db, "T", asof, primary_scope="EQ")
            self.assertEqual([e["event_date"] for e in events if e["status"] == S.INTERRUPTED], ["2026-08-04"])
        with sqlite3.connect(db) as c:
            self.assertEqual(c.execute("SELECT first_eq_after FROM series_interruptions").fetchone()[0], "2026-11-03")

    def test_replay_persistence_is_idempotent_and_reuses_event(self):
        db, d = self.fixture()
        _, a = S.replay(db, "T", d[25], primary_scope="EQ")
        _, b = S.replay(db, "T", d[26], primary_scope="EQ")
        first = S.persist_event_run(db, "T", d[25], a)
        repeat = S.persist_event_run(db, "T", d[25], a)
        later = S.persist_event_run(db, "T", d[26], b)
        self.assertEqual(repeat["event_run"], "unchanged")
        self.assertEqual(first["run_seq"], repeat["run_seq"])
        self.assertEqual(later["retracted"], 0)
        with sqlite3.connect(db) as c:
            count = c.execute("SELECT COUNT(*) FROM state_event_log WHERE status=?", (S.INTERRUPTED,)).fetchone()[0]
        self.assertEqual(count, 1)

    def test_correction_and_retraction_preserve_event_history(self):
        db, d = self.fixture()
        _, events = S.replay(db, "T", d[26], primary_scope="EQ")
        S.persist_event_run(db, "T", d[26], events)
        corrected = copy.deepcopy(events)
        for event in corrected:
            if event["status"] == S.INTERRUPTED:
                event["evidence"] += "; corrected evidence"
        result = S.persist_event_run(db, "T", d[26], corrected)
        self.assertEqual(result["superseded"], 1)
        result = S.persist_event_run(db, "T", d[26], [e for e in corrected if e["status"] != S.INTERRUPTED])
        self.assertEqual(result["retracted"], 1)
        with sqlite3.connect(db) as c:
            actions = {r[0] for r in c.execute("SELECT action FROM state_event_revisions")}
            count = c.execute("SELECT COUNT(*) FROM state_event_log WHERE status=?", (S.INTERRUPTED,)).fetchone()[0]
        self.assertEqual(actions, {"superseded", "retracted"})
        self.assertEqual(count, 2)

    def test_rules_version_mismatch_refuses_to_replace_active_history(self):
        db, d = self.fixture()
        _, events = S.replay(db, "T", d[26], primary_scope="EQ")
        S.persist_event_run(db, "T", d[26], events)
        with sqlite3.connect(db) as c:
            c.execute("UPDATE state_event_runs SET rules_version='3g' WHERE role='active'")
        with self.assertRaisesRegex(RuntimeError, "rules version differs"):
            S.persist_event_run(db, "T", d[27], events)


if __name__ == "__main__":
    unittest.main()
