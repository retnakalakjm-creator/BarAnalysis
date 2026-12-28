"""Opt-in cache parity and invalidation tests using disposable synthetic data."""
from contextlib import closing
import hashlib
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import state_engine as S
import test_metrics_v2 as T
from verified_state_reuse import get_state


class VerifiedStateReuse(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "source.db"
        self.cache = Path(self.tmp.name) / "cache.db"
        self.days = T.trading_days("2026-06-01", 26)
        rows = T.flat_rows(self.days[:24], dq=990)
        rows += [T.bar(self.days[24],100,100,100.5,90,91,3000,990),
                 T.bar(self.days[25],91,91,98,90.5,97,1000,990)]
        source = T.make_db(rows)
        Path(source).replace(self.db)
        self.cutoff = self.days[-1]

    def get(self, cutoff=None):
        return get_state(self.db, self.cache, "T", cutoff or self.cutoff)

    def test_hit_matches_replay_and_does_not_write_source(self):
        before = hashlib.sha256(self.db.read_bytes()).hexdigest()
        state, events, hit, _ = self.get()
        self.assertFalse(hit)
        self.assertGreaterEqual(len(events), 2)
        with patch.object(S, "replay", side_effect=AssertionError("unexpected replay")):
            state2, events2, hit, _ = self.get()
        self.assertTrue(hit)
        self.assertEqual((state, events), (state2, events2))
        self.assertEqual(before, hashlib.sha256(self.db.read_bytes()).hexdigest())

    def test_correction_invalidates(self):
        self.get()
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("UPDATE bars SET close=96 WHERE symbol='T' AND date=?", (self.cutoff,))
        _, events, hit, _ = self.get()
        self.assertFalse(hit)
        self.assertEqual(events[-1]["payload"]["close"], 96)

    def test_cutoffs_are_separate(self):
        _, late, _, _ = self.get()
        _, early, hit, _ = self.get(self.days[-2])
        self.assertFalse(hit)
        self.assertTrue(all(e["event_date"] <= self.days[-2] for e in early))
        self.assertGreater(len(late), len(early))

    def test_corrupt_cache_recomputes(self):
        state, events, _, _ = self.get()
        with closing(sqlite3.connect(self.cache)) as c, c:
            c.execute("UPDATE verified_state_cache SET payload='broken'")
        s, e, hit, _ = self.get()
        self.assertFalse(hit)
        self.assertEqual((state, events), (s, e))

    def test_audit_check_runs_even_on_hit(self):
        self.get()
        with patch.object(S, "verify_active_replay", side_effect=RuntimeError("audit conflict")):
            with self.assertRaisesRegex(RuntimeError, "audit conflict"):
                self.get()

    def test_refuses_unrelated_database_as_cache(self):
        other = Path(self.tmp.name) / "other.db"
        with closing(sqlite3.connect(other)) as c, c:
            c.execute("CREATE TABLE unrelated (x INTEGER)")
        before = other.read_bytes()
        with self.assertRaisesRegex(ValueError, "dedicated"):
            get_state(self.db, other, "T", self.cutoff)
        self.assertEqual(before, other.read_bytes())

    def test_calendar_change_invalidates(self):
        self.get()
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("CREATE TABLE holidays (date TEXT PRIMARY KEY)")
            c.execute("INSERT INTO holidays VALUES ('2026-12-25')")
        self.assertFalse(self.get()[2])

    def test_source_cannot_be_cache(self):
        with self.assertRaisesRegex(ValueError, "different files"):
            get_state(self.db, self.db, "T", self.cutoff)


if __name__ == "__main__":
    unittest.main()
