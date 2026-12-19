"""Lifecycle gate connected to replay: series boundaries are processed before the usability test.
Uses the engine's own candidate fixture (test_milestone_4._with_candidate)."""
import sqlite3, unittest
import state_engine as S
import milestone1 as M
import test_calibration as C
from test_milestone_4 import _with_candidate
import state_engine as _S_scope
_S_scope.DEFAULT_PRIMARY_SCOPE = "ALL"   # synthetic fixtures carry no series label; EQ-only replay is tested in test_eq_flow.py

def _boundary(db, symbol, lo, hi, status="exact"):
    M.migrate_schema(db)
    c = sqlite3.connect(db)
    c.execute("INSERT INTO series_transitions(symbol, from_series, to_series, last_old_session, first_new_session, "
              "missing_sessions_between, unknown_sessions_between, status, basis, identity_basis) "
              "VALUES (?,?,?,?,?,0,0,?,'test','symbol_only')", (symbol, "EQ", "BE", lo, hi, status))
    c.commit(); c.close()

class LifecycleAcrossBoundary(unittest.TestCase):
    def test_open_candidate_is_closed_by_boundary_with_no_outcome(self):
        days = C._days()
        db = C._db(days, [])                     # candidate opened at days[24]; the fixture confirms it on days[25]
        _boundary(db, "T", lo=days[24], hi=days[26])   # boundary starts on the opening session: closure at days[25]
        state, events = S.replay(db, "T", days[39])
        statuses = [e["status"] for e in events]
        self.assertIn(S.SERIES_TRANSITION, statuses)
        self.assertNotIn(S.CONFIRMED, statuses)
        self.assertNotIn(S.FAILED, statuses)

    def test_boundary_on_unusable_bar_still_closes_candidate(self):
        days = C._days()
        bad = C.T.bar(days[25], 100.0, 100.0, 90.0, 110.0, 100.0, 1000.0, 990.0)   # high < low: not usable
        db = C._db(days, [bad])
        _boundary(db, "T", lo=days[24], hi=days[25])   # the boundary day itself is the unusable bar
        state, events = S.replay(db, "T", days[39])
        statuses = [e["status"] for e in events]
        self.assertIn(S.SERIES_TRANSITION, statuses)
        self.assertNotIn(S.CONFIRMED, statuses)

    def test_no_boundary_leaves_replay_unchanged(self):
        days = C._days()
        db = C._db(days, [])
        state, events = S.replay(db, "T", days[39])        # no series_transitions table at all
        self.assertNotIn(S.SERIES_TRANSITION, [e["status"] for e in events])

if __name__ == "__main__":
    unittest.main()


class AsOfReplay(unittest.TestCase):
    def test_boundary_revealed_after_as_of_does_not_change_earlier_replay(self):
        days = C._days()
        db_none = C._db(days, [])
        db_later = C._db(days, [])
        _boundary(db_later, "T", lo=days[24], hi=days[26])     # revealed only on days[26]
        s0, e0 = S.replay(db_none, "T", days[25])
        s1, e1 = S.replay(db_later, "T", days[25])              # as of days[25]: boundary not yet revealed
        self.assertEqual([(e["status"], e["event_date"]) for e in e0], [(e["status"], e["event_date"]) for e in e1])
        self.assertNotIn(S.SERIES_TRANSITION, [e["status"] for e in e1])

    def test_boundary_revealed_before_as_of_applies(self):
        days = C._days()
        db = C._db(days, [])
        _boundary(db, "T", lo=days[24], hi=days[26])
        s, e = S.replay(db, "T", days[39])
        self.assertIn(S.SERIES_TRANSITION, [x["status"] for x in e])
