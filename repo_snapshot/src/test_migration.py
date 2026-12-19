"""Schema migration: a database created with the previous milestone's state_event_runs table
(no role column) must be upgraded in place. Written before the fix."""
import sqlite3
import unittest

import state_engine as S
import test_metrics_v2 as T
from test_milestone_4 import _with_candidate

LEGACY_DDL = [
    """CREATE TABLE state_event_log (
           symbol TEXT, candidate_id TEXT, event_date TEXT, status TEXT, rules_version TEXT,
           values_hash TEXT, level REAL, evidence TEXT, payload TEXT,
           PRIMARY KEY (symbol, candidate_id, event_date, status, rules_version, values_hash))""",
    # the previous milestone's runs table: no role column
    """CREATE TABLE state_event_runs (
           run_seq INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, as_of TEXT,
           rules_version TEXT, snapshot_hash TEXT, n_events INTEGER)""",
    """CREATE TABLE state_event_membership (
           run_seq INTEGER, symbol TEXT, candidate_id TEXT, event_date TEXT, status TEXT,
           rules_version TEXT, values_hash TEXT,
           PRIMARY KEY (run_seq, symbol, candidate_id, event_date, status, rules_version, values_hash))""",
    """CREATE TABLE state_event_revisions (
           run_seq INTEGER, symbol TEXT, candidate_id TEXT, event_date TEXT, status TEXT,
           rules_version TEXT, values_hash TEXT, action TEXT,
           PRIMARY KEY (run_seq, symbol, candidate_id, event_date, status, rules_version, values_hash, action))""",
]


def _legacy_db():
    days = T.trading_days("2026-06-01", 40)
    db = _with_candidate(days, [])
    c = sqlite3.connect(db)
    for ddl in LEGACY_DDL:
        c.execute(ddl)
    # two legacy runs. Run 1 has the later as_of; run 2 was executed later but replayed an earlier date.
    c.execute("INSERT INTO state_event_runs (symbol, as_of, rules_version, snapshot_hash, n_events) VALUES ('T','2026-12-08','3f','h1',1)")
    c.execute("INSERT INTO state_event_runs (symbol, as_of, rules_version, snapshot_hash, n_events) VALUES ('T','2026-11-09','3f','h2',1)")
    c.execute("INSERT INTO state_event_log VALUES ('T','c1','2026-06-30','CANDIDATE','3f','v1',90.0,'e1','{}')")
    c.execute("INSERT INTO state_event_log VALUES ('T','c2','2026-06-29','CANDIDATE','3f','v2',88.0,'e2','{}')")
    c.execute("INSERT INTO state_event_membership VALUES (1,'T','c1','2026-06-30','CANDIDATE','3f','v1')")
    c.execute("INSERT INTO state_event_membership VALUES (2,'T','c2','2026-06-29','CANDIDATE','3f','v2')")
    c.commit(); c.close()
    return db, days


class LegacySchemaMigration(unittest.TestCase):

    def test_a_run_on_a_legacy_database_does_not_fail(self):
        db, days = _legacy_db()
        S.run(db, "T", days[24])                    # previously: sqlite3.OperationalError: no such column: role

    def test_role_column_is_added(self):
        db, days = _legacy_db()
        c = sqlite3.connect(db)
        S._migrate_runs_schema(c)
        cols = {r[1] for r in c.execute("PRAGMA table_info(state_event_runs)")}
        self.assertIn("role", cols)

    def test_latest_as_of_becomes_active_and_the_rest_historical(self):
        db, days = _legacy_db()
        c = sqlite3.connect(db)
        S._migrate_runs_schema(c)
        roles = dict(c.execute("SELECT as_of, role FROM state_event_runs").fetchall())
        self.assertEqual(roles, {"2026-12-08": "active", "2026-11-09": "historical"})

    def test_valid_events_after_migration_are_the_active_runs_events(self):
        # Directly: migrate, create the views, and query them. No new run is created.
        db, days = _legacy_db()
        c = sqlite3.connect(db)
        S._migrate_runs_schema(c)
        S._create_event_views(c)
        c.commit()
        valid = {r[0] for r in c.execute("SELECT values_hash FROM state_events_valid")}
        self.assertIn("v1", valid)                  # the 8 December run's event is exposed
        self.assertNotIn("v2", valid)               # the 9 November run's event is not
        self.assertEqual(c.execute("SELECT COUNT(*) FROM state_event_runs").fetchone()[0], 2)

    def test_migration_is_idempotent(self):
        db, days = _legacy_db()
        c = sqlite3.connect(db)
        S._migrate_runs_schema(c)
        first = c.execute("SELECT as_of, role FROM state_event_runs ORDER BY run_seq").fetchall()
        S._migrate_runs_schema(c)
        second = c.execute("SELECT as_of, role FROM state_event_runs ORDER BY run_seq").fetchall()
        self.assertEqual(first, second)


class ViewsAfterUnchangedRun(unittest.TestCase):

    def test_an_unchanged_run_still_creates_the_event_views(self):
        db, days = _legacy_db()
        S.run(db, "T", days[24])                    # first write: creates the runs and views
        c = sqlite3.connect(db)
        c.execute("DROP VIEW IF EXISTS state_events_valid")
        c.commit(); c.close()
        result = S.run(db, "T", days[24])           # same snapshot: unchanged
        self.assertEqual(result["event_run"], "unchanged")
        c = sqlite3.connect(db)
        self.assertTrue(_has_view(c))


def _has_view(c):
    return c.execute("SELECT 1 FROM sqlite_master WHERE type='view' AND name='state_events_valid'").fetchone() is not None


if __name__ == "__main__":
    unittest.main()
