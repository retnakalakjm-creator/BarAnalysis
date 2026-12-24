"""Milestone 5 follow-ups: latest ledger version only; backdated runs do not displace the active
snapshot. Written before the fix."""
import sqlite3
import unittest

import state_engine as S
import test_metrics_v2 as T
from test_milestone_4 import _with_candidate


def _forward_db(days):
    x_rows = T.flat_rows(days[:24], price=100.0, vol=1000.0, dq=990.0)
    x_rows.append(T.bar(days[24], 100.0, 100.0, 100.5, 90.0, 91.0, 3000.0, 990.0))
    # day 25 follows the candidate close (91) and confirms the level; days 26 onward are flat at 100
    fwd = [T.bar(days[25], 91.0, 91.0, 101.0, 90.5, 100.0, 1000.0, 990.0)]   # valid OHLC; close location 90%
    fwd += T.flat_rows(days[26:35], price=100.0, vol=1000.0, dq=990.0)
    return T.make_db(x_rows + fwd)


class LatestLedgerVersion(unittest.TestCase):

    def test_corrected_forward_bar_leaves_one_valid_outcome_per_horizon(self):
        days = T.trading_days("2026-06-01", 40)
        db = _forward_db(days)
        S.run(db, "T", days[34])
        c = sqlite3.connect(db)
        # a forward correction on day 26: its close and the event are unchanged; horizons 2 onward see it
        c.execute("UPDATE bars SET high = 105.0 WHERE symbol='T' AND date=?", (days[26],))
        c.commit(); c.close()
        S.run(db, "T", days[34])
        c = sqlite3.connect(db)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM state_event_revisions").fetchone()[0], 0)   # event unchanged
        versions = c.execute("SELECT COUNT(*) FROM outcome_ledger_current WHERE event_status=? AND horizon=3",
                             (S.CANDIDATE,)).fetchone()[0]
        self.assertEqual(versions, 2)                                  # both outcome versions are kept
        valid = c.execute("SELECT max_favourable_pct FROM outcome_ledger_valid WHERE event_status=? AND horizon=3",
                          (S.CANDIDATE,)).fetchall()
        self.assertEqual(len(valid), 1)                                # only the latest version is valid
        self.assertAlmostEqual(valid[0][0], (105.0 / 90.0 - 1) * 100, places=6)


class BackdatedRuns(unittest.TestCase):

    def test_older_as_of_run_after_a_newer_one_does_not_displace_the_active_snapshot(self):
        days = T.trading_days("2026-06-01", 40)
        db = _forward_db(days)
        S.run(db, "T", days[34])                                       # newer snapshot first
        c = sqlite3.connect(db)
        before = c.execute("SELECT COUNT(*) FROM state_events_valid").fetchone()[0]
        c.close()
        result = S.run(db, "T", days[24])                              # older replay afterwards
        c = sqlite3.connect(db)
        self.assertEqual(result["event_run"], "historical")
        self.assertEqual(c.execute("SELECT COUNT(*) FROM state_events_valid").fetchone()[0], before)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM state_event_revisions").fetchone()[0], 0)
        roles = [r[0] for r in c.execute("SELECT role FROM state_event_runs ORDER BY run_seq")]
        self.assertEqual(roles, ["active", "historical"])


if __name__ == "__main__":
    unittest.main()
