"""Legacy and new event snapshots coexist in an isolated experimental store."""
import os
import hashlib
import json
import sqlite3
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'repo_snapshot', 'src'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_migration as legacy_fixture
import test_calibration as C
import test_eq_enforcement as E
import state_engine as S
import versioned_event_store as V


def valid_legacy_fixture():
    db, days = legacy_fixture._legacy_db()
    with sqlite3.connect(db) as c:
        c.row_factory = sqlite3.Row
        for seq in (1, 2):
            row = dict(c.execute("SELECT l.* FROM state_event_log l JOIN state_event_membership m "
                                 "ON l.values_hash=m.values_hash WHERE m.run_seq=?", (seq,)).fetchone())
            old_hash = row['values_hash']
            row['payload'] = json.loads(row['payload'])
            new_hash = S._event_hash(row)
            c.execute('UPDATE state_event_log SET values_hash=? WHERE values_hash=?', (new_hash,old_hash))
            c.execute('UPDATE state_event_membership SET values_hash=? WHERE values_hash=?', (new_hash,old_hash))
            run = c.execute('SELECT symbol,as_of FROM state_event_runs WHERE run_seq=?', (seq,)).fetchone()
            snapshot = hashlib.sha256((run['symbol'] + run['as_of'] + '|' + new_hash).encode()).hexdigest()
            c.execute('UPDATE state_event_runs SET snapshot_hash=? WHERE run_seq=?', (snapshot,seq))
    return db, days


class VersionsTest(unittest.TestCase):
    def test_direct_activation_requires_reason_and_exact_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp,'versions.db')
            V.initialize(db)
            first = V.record(db,'T','v1','2026-08-03',[], 'first')
            other = V.record(db,'T','v2','2026-08-04',[], 'second')
            wrong_symbol = V.record(db,'OTHER','v1','2026-08-03',[], 'other')
            with sqlite3.connect(db) as c:
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute("INSERT INTO version_activations(symbol,new_run,reason) VALUES ('T',?,'   ')",(first,))
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute("INSERT INTO version_activations(symbol,new_run,reason) VALUES ('T',?,?)",(first,'\t\n\u00a0'))
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute("INSERT INTO version_activations(symbol,new_run,reason) VALUES ('T',?,'reason')",(wrong_symbol,))
                c.execute("INSERT INTO version_activations(symbol,new_run,reason) VALUES ('T',?,'reason')",(first,))
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute("INSERT INTO version_active VALUES ('T',?)",(other,))
                c.execute("INSERT INTO version_active VALUES ('T',?)",(first,))
                self.assertEqual(c.execute("SELECT run_id FROM version_active WHERE symbol='T'").fetchone()[0],first)

    def test_incomplete_or_wrong_legacy_snapshot_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp,'versions.db')
            V.initialize(target)
            legacy, _ = valid_legacy_fixture()
            with sqlite3.connect(legacy) as c:
                c.execute("DELETE FROM state_event_log WHERE candidate_id='c1'")
            with self.assertRaisesRegex(ValueError, 'count mismatch'):
                V.import_legacy_run(target,legacy,1,'missing',hash_format='sha256-json-v1')
            legacy, _ = valid_legacy_fixture()
            with sqlite3.connect(legacy) as c:
                c.execute("UPDATE state_event_runs SET snapshot_hash='bad' WHERE run_seq=1")
            with self.assertRaisesRegex(ValueError, 'snapshot hash mismatch'):
                V.import_legacy_run(target,legacy,1,'bad-snapshot',hash_format='sha256-json-v1')
            legacy, _ = valid_legacy_fixture()
            with sqlite3.connect(legacy) as c:
                c.execute("UPDATE state_event_log SET level=123 WHERE candidate_id='c1'")
            with self.assertRaisesRegex(ValueError, 'content hash mismatch'):
                V.import_legacy_run(target,legacy,1,'bad-event',hash_format='sha256-json-v1')
            with self.assertRaisesRegex(ValueError, 'unknown legacy hash format'):
                V.import_legacy_run(target,legacy,1,'unknown',hash_format='future-v2')
            with sqlite3.connect(target) as c:
                self.assertEqual(c.execute('SELECT count(*) FROM version_runs').fetchone()[0], 0)

    def test_activation_failure_rolls_back_audit_and_pointer(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp,'versions.db')
            V.initialize(db)
            run = V.record(db,'T','test','2026-08-03',[], 'test')
            with sqlite3.connect(db) as c:
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute("INSERT INTO version_active VALUES ('T',?)", (run,))
                c.execute("CREATE TRIGGER fail_active BEFORE INSERT ON version_active BEGIN SELECT RAISE(ABORT,'injected'); END")
            with self.assertRaises(sqlite3.IntegrityError):
                V.activate(db,'T',run,'test failure')
            with sqlite3.connect(db) as c:
                self.assertEqual(c.execute('SELECT count(*) FROM version_active').fetchone()[0],0)
                self.assertEqual(c.execute('SELECT count(*) FROM version_activations').fetchone()[0],0)

    def test_simultaneous_activations_are_serialized(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp,'versions.db')
            V.initialize(db)
            first = V.record(db,'T','old','2026-08-03',[], 'first')
            second = V.record(db,'T','new','2026-08-04',[], 'second')
            barrier = threading.Barrier(2)
            def worker(run):
                barrier.wait()
                return V.activate(db,'T',run,'concurrent test')
            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertEqual(list(pool.map(worker,[first,second])),[True,True])
            with sqlite3.connect(db) as c:
                rows = c.execute('SELECT previous_run,new_run FROM version_activations ORDER BY activation_id').fetchall()
                active = c.execute("SELECT run_id FROM version_active WHERE symbol='T'").fetchone()[0]
            self.assertEqual(len(rows),2)
            self.assertIsNone(rows[0][0])
            self.assertEqual(rows[1][0],rows[0][1])
            self.assertEqual(active,rows[1][1])

    def test_legacy_history_and_new_events_coexist_until_explicit_activation(self):
        legacy, _ = valid_legacy_fixture()
        days = C._days()
        source = E.build(days, [days[25]])
        E.add_interruption(source, days[25], days[24], days[26])
        _, events = S.replay(source, 'T', days[26], primary_scope='EQ')
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, 'versions.db')
            V.initialize(db)
            old = V.import_legacy_run(db, legacy, 1, 'legacy-fixture', hash_format='sha256-json-v1')
            self.assertEqual(old, V.import_legacy_run(db, legacy, 1, 'legacy-fixture', hash_format='sha256-json-v1'))
            old_events = V.events_for_run(db, old)
            self.assertEqual(old_events[0]['candidate_id'], 'c1')
            self.assertTrue(V.activate(db, 'T', old, 'use legacy result'))
            new = V.record(db, 'T', S.RULES['version'], '2027-01-01', events, 'new-fixture')
            self.assertEqual(new, V.record(db, 'T', S.RULES['version'], '2027-01-01', events, 'new-fixture'))
            with sqlite3.connect(db) as c:
                self.assertEqual(c.execute('SELECT run_id FROM version_active WHERE symbol=\'T\'').fetchone()[0], old)
            self.assertTrue(V.activate(db, 'T', new, 'reviewed new event rules'))
            self.assertFalse(V.activate(db, 'T', new, 'repeat'))
            self.assertEqual(V.events_for_run(db, old), old_events)
            self.assertEqual(V.events_for_run(db, new), events)
            with self.assertRaises(ValueError):
                V.activate(db, 'OTHER', new, 'wrong symbol')
            with self.assertRaises(ValueError):
                V.record(db, 'T', S.RULES['version'], '2027-01-01', [], 'new-fixture')
            with sqlite3.connect(db) as c:
                self.assertEqual(c.execute('SELECT count(*) FROM version_activations').fetchone()[0], 2)
                self.assertEqual(c.execute('SELECT count(DISTINCT rules_version) FROM version_runs').fetchone()[0], 2)
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute("UPDATE version_active SET run_id=? WHERE symbol='T'", (old,))
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute("INSERT OR REPLACE INTO version_active VALUES ('T',?)", (old,))
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute("DELETE FROM version_active WHERE symbol='T'")
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute('DELETE FROM version_runs')
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute("INSERT INTO version_members VALUES (?,999,'{}')", (old,))
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute('DELETE FROM version_activations')
            with sqlite3.connect(legacy) as c:
                self.assertEqual(c.execute('SELECT count(*) FROM state_event_runs').fetchone()[0], 2)
            # Older as-of activation is an intentional, reasoned rollback.
            self.assertTrue(V.activate(db, 'T', old, 'explicit rollback'))
            with sqlite3.connect(db) as c:
                self.assertEqual(c.execute("SELECT run_id FROM version_active WHERE symbol='T'").fetchone()[0], old)
                self.assertEqual(c.execute('SELECT count(*) FROM version_activations').fetchone()[0], 3)


if __name__ == '__main__':
    unittest.main()
