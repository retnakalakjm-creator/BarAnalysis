"""State-output contract across run types: a new run, an unchanged rerun, and a historical replay.
Each run's declared status and the active snapshot's membership are checked."""
import sqlite3
import unittest

import state_engine as S
import test_metrics_v2 as T
from test_milestone_5b import _forward_db


class RunTypesContract(unittest.TestCase):

    def setUp(self):
        self.days = T.trading_days("2026-06-01", 40)
        self.db = _forward_db(self.days)

    def _active_versions(self):
        c = sqlite3.connect(self.db)
        return {r[0] for r in c.execute(
            "SELECT DISTINCT m.rules_version FROM state_event_membership m "
            "JOIN state_event_runs r ON r.run_seq = m.run_seq WHERE r.role = 'active' AND r.symbol='T'")}

    def _active_run(self):
        c = sqlite3.connect(self.db)
        return c.execute("SELECT run_seq, as_of FROM state_event_runs WHERE role='active' AND symbol='T' "
                         "ORDER BY as_of DESC, run_seq DESC LIMIT 1").fetchone()

    def test_new_unchanged_and_historical_runs_have_the_declared_status(self):
        new = S.run(self.db, "T", self.days[34])
        self.assertEqual(new["event_run"], "active")
        active_before = self._active_run()
        same = S.run(self.db, "T", self.days[34])
        self.assertEqual(same["event_run"], "unchanged")
        self.assertEqual(self._active_run(), active_before)
        hist = S.run(self.db, "T", self.days[24])
        self.assertEqual(hist["event_run"], "historical")
        self.assertEqual(self._active_run(), active_before)            # a historical run never displaces the active one

    def test_active_membership_carries_the_current_rules_version_after_every_run_type(self):
        S.run(self.db, "T", self.days[34])
        S.run(self.db, "T", self.days[34])
        S.run(self.db, "T", self.days[24])
        self.assertEqual(self._active_versions(), {S.RULES["version"]})

    def test_historical_run_membership_is_recorded_but_not_active(self):
        S.run(self.db, "T", self.days[34])
        S.run(self.db, "T", self.days[24])
        c = sqlite3.connect(self.db)
        roles = dict(c.execute("SELECT as_of, role FROM state_event_runs WHERE symbol='T'").fetchall())
        self.assertEqual(roles[self.days[34]], "active")
        self.assertEqual(roles[self.days[24]], "historical")


if __name__ == "__main__":
    unittest.main()
