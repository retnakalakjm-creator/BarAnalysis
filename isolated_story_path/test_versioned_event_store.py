"""Legacy and new event snapshots coexist in an isolated experimental store."""
import os
import sqlite3
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'repo_snapshot', 'src'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_migration as legacy_fixture
import test_calibration as C
import test_eq_enforcement as E
import state_engine as S
import versioned_event_store as V


class VersionsTest(unittest.TestCase):
    def test_legacy_history_and_new_events_coexist_until_explicit_activation(self):
        legacy, _ = legacy_fixture._legacy_db()
        days = C._days()
        source = E.build(days, [days[25]])
        E.add_interruption(source, days[25], days[24], days[26])
        _, events = S.replay(source, 'T', days[26], primary_scope='EQ')
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, 'versions.db')
            V.initialize(db)
            old = V.import_legacy_run(db, legacy, 1, 'legacy-fixture')
            self.assertEqual(old, V.import_legacy_run(db, legacy, 1, 'legacy-fixture'))
            old_events = V.events_for_run(db, old)
            self.assertEqual(old_events[0]['candidate_id'], 'c1')
            self.assertTrue(V.activate(db, 'T', old, 'use legacy result'))
            new = V.record(db, 'T', S.RULES['version'], days[26], events, 'new-fixture')
            self.assertEqual(new, V.record(db, 'T', S.RULES['version'], days[26], events, 'new-fixture'))
            with sqlite3.connect(db) as c:
                self.assertEqual(c.execute('SELECT run_id FROM version_active WHERE symbol=\'T\'').fetchone()[0], old)
            self.assertTrue(V.activate(db, 'T', new, 'reviewed new event rules'))
            self.assertFalse(V.activate(db, 'T', new, 'repeat'))
            self.assertEqual(V.events_for_run(db, old), old_events)
            self.assertEqual(V.events_for_run(db, new), events)
            with self.assertRaises(ValueError):
                V.activate(db, 'OTHER', new, 'wrong symbol')
            with self.assertRaises(ValueError):
                V.record(db, 'T', S.RULES['version'], days[26], [], 'new-fixture')
            with sqlite3.connect(db) as c:
                self.assertEqual(c.execute('SELECT count(*) FROM version_activations').fetchone()[0], 2)
                self.assertEqual(c.execute('SELECT count(DISTINCT rules_version) FROM version_runs').fetchone()[0], 2)
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute('DELETE FROM version_runs')
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute("INSERT INTO version_members VALUES (?,999,'{}')", (old,))
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute('DELETE FROM version_activations')
            with sqlite3.connect(legacy) as c:
                self.assertEqual(c.execute('SELECT count(*) FROM state_event_runs').fetchone()[0], 2)


if __name__ == '__main__':
    unittest.main()
