"""Milestone 5 (R6): historical event corrections stay auditable. Written before the fix.

Each run records the set of events it asserts valid. Earlier versions are never deleted. A
superseded or retracted event is excluded from the valid views and recorded as a revision.
"""
import sqlite3
import unittest

import state_engine as S
import test_metrics_v2 as T
from test_milestone_4 import _with_candidate


def _days():
    return T.trading_days("2026-06-01", 40)


def _rows(days, opener_low=90.0, opener_volume=3000.0):
    x = T.bar(days[24], 100.0, 100.0, 100.5, opener_low, 91.0, opener_volume, 990.0)
    return T.make_db(T.flat_rows(days[:24], price=100.0, vol=1000.0, dq=990.0) + [x])


class CorrectedEventVersions(unittest.TestCase):

    def test_corrected_level_supersedes_the_earlier_event_and_keeps_both(self):
        days = _days()
        db = _rows(days, opener_low=90.0)
        S.run(db, "T", days[24])
        c = sqlite3.connect(db)
        c.execute("UPDATE bars SET low = 88.0 WHERE symbol='T' AND date=?", (days[24],))
        c.commit(); c.close()
        S.run(db, "T", days[24])
        c = sqlite3.connect(db)
        valid = c.execute("SELECT level FROM state_events_valid WHERE status=?", (S.CANDIDATE,)).fetchall()
        self.assertEqual(valid, [(88.0,)])
        kept = c.execute("SELECT level FROM state_event_log WHERE status=? ORDER BY level", (S.CANDIDATE,)).fetchall()
        self.assertEqual(kept, [(88.0,), (90.0,)])          # the earlier version is kept
        rev = c.execute("SELECT action FROM state_event_revisions WHERE status=?", (S.CANDIDATE,)).fetchall()
        self.assertIn(("superseded",), rev)


class RetractedEvents(unittest.TestCase):

    def test_event_absent_from_a_corrected_replay_is_retracted_not_deleted(self):
        days = _days()
        db = _rows(days)
        S.run(db, "T", days[24])
        c = sqlite3.connect(db)
        c.execute("UPDATE bars SET volume = 1000.0 WHERE symbol='T' AND date=?", (days[24],))   # no longer a heavy session
        c.commit(); c.close()
        S.run(db, "T", days[24])
        c = sqlite3.connect(db)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM state_events_valid WHERE status=?", (S.CANDIDATE,)).fetchone()[0], 0)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM state_event_log WHERE status=?", (S.CANDIDATE,)).fetchone()[0], 1)
        rev = c.execute("SELECT action FROM state_event_revisions WHERE status=?", (S.CANDIDATE,)).fetchall()
        self.assertIn(("retracted",), rev)

    def test_ledger_rows_for_a_retracted_event_are_not_valid(self):
        days = _days()
        db = _rows(days)
        c = sqlite3.connect(db)                       # forward sessions, so horizons can be observed
        fwd = T.flat_rows(days[25:35], price=100.0, vol=1000.0, dq=990.0)
        c.executemany("INSERT INTO bars (symbol,date,prev_close,open,high,low,close,volume,deliv_qty,deliv_pct) VALUES (?,?,?,?,?,?,?,?,?,?)", fwd)
        c.commit()
        S.run(db, "T", days[34])
        before = c.execute("SELECT COUNT(*) FROM outcome_ledger_valid").fetchone()[0]
        self.assertGreater(before, 0)
        c.execute("UPDATE bars SET volume = 1000.0 WHERE symbol='T' AND date=?", (days[24],))
        c.commit(); c.close()
        S.run(db, "T", days[34])
        c = sqlite3.connect(db)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM outcome_ledger_valid").fetchone()[0], 0)
        self.assertGreater(c.execute("SELECT COUNT(*) FROM outcome_ledger_current").fetchone()[0], 0)


class RerunsAndAudit(unittest.TestCase):

    def test_unchanged_rerun_creates_no_run_and_no_revisions(self):
        days = _days()
        db = _rows(days)
        first = S.run(db, "T", days[24])
        second = S.run(db, "T", days[24])
        self.assertEqual(second["event_run"], "unchanged")
        c = sqlite3.connect(db)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM state_event_revisions").fetchone()[0], 0)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM state_event_runs").fetchone()[0], 1)

    def test_no_event_row_is_ever_deleted(self):
        days = _days()
        db = _rows(days)
        S.run(db, "T", days[24])
        n1 = sqlite3.connect(db).execute("SELECT COUNT(*) FROM state_event_log").fetchone()[0]
        c = sqlite3.connect(db)
        c.execute("UPDATE bars SET volume = 1000.0 WHERE symbol='T' AND date=?", (days[24],))
        c.commit(); c.close()
        S.run(db, "T", days[24])
        n2 = sqlite3.connect(db).execute("SELECT COUNT(*) FROM state_event_log").fetchone()[0]
        self.assertGreaterEqual(n2, n1)


if __name__ == "__main__":
    unittest.main()
