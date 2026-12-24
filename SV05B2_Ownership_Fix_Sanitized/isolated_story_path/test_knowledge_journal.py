"""Synthetic source-file corrections through the actual pilot importer."""
import datetime as dt
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'repo_snapshot', 'src'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_milestone1 as F
import knowledge_journal as J
import pilot_story_reader as R
import state_engine as S
import test_calibration as C
import versioned_event_store as V


class KnowledgeJournalTest(unittest.TestCase):
    def test_new_recording_does_not_backdate_reconstructed_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal = os.path.join(tmp,'j.db')
            J.initialize(journal)
            raw = Path(F.write_src(os.path.join(tmp,'a.csv'),[F.src_row('T','EQ','03-Aug-2026',100)])).read_bytes()
            times = [dt.datetime(2026,8,5,tzinfo=dt.timezone.utc)+dt.timedelta(seconds=i) for i in range(2)]
            with patch.object(J,'_now',side_effect=times):
                _, t1 = J.append(journal,'2026-08-03','initial','src','first',raw)
                before = os.path.join(tmp,'before.db')
                J.reconstruct(journal,before,'2026-08-03',t1)
                _, t2 = J.append(journal,'2026-08-03','replace','src','new recording',raw)
            after = os.path.join(tmp,'after.db')
            J.reconstruct(journal,after,'2026-08-03',t2)
            with sqlite3.connect(before) as c:
                self.assertEqual(c.execute('SELECT known_at FROM reconstruction_sources').fetchone()[0],t1)
            with sqlite3.connect(after) as c:
                self.assertEqual(c.execute('SELECT known_at FROM reconstruction_sources').fetchone()[0],t2)
            self.assertLess(t1,t2)

    def test_reinstatement_link_must_be_current_retraction_of_same_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp,'j.db')
            J.initialize(db)
            one = Path(F.write_src(os.path.join(tmp,'a.csv'),[F.src_row('T','EQ','03-Aug-2026',100)])).read_bytes()
            two = Path(F.write_src(os.path.join(tmp,'b.csv'),[F.src_row('T','EQ','04-Aug-2026',100)])).read_bytes()
            times = [dt.datetime(2026,8,5,tzinfo=dt.timezone.utc)+dt.timedelta(seconds=i) for i in range(7)]
            with patch.object(J,'_now',side_effect=times):
                J.append(db,'2026-08-03','initial','src','reason',one)
                r1,_ = J.append(db,'2026-08-03','retract','src','reason')
                J.append(db,'2026-08-03','reinstate','src','reason',one,linked_retraction_id=r1)
                r2,_ = J.append(db,'2026-08-03','retract','src','reason')
                J.append(db,'2026-08-04','initial','src','reason',two)
                other,_ = J.append(db,'2026-08-04','retract','src','reason')
                for stale in (r1, other, 999999):
                    with self.assertRaisesRegex(ValueError,'current retraction'):
                        J.append(db,'2026-08-03','reinstate','src','reason',one,linked_retraction_id=stale)
                restored,_ = J.append(db,'2026-08-03','reinstate','src','reason',one,linked_retraction_id=r2)
            with sqlite3.connect(db) as c:
                self.assertEqual(c.execute('SELECT previous_revision FROM journal_files WHERE revision=?',
                                           (restored,)).fetchone()[0],r2)
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute("INSERT INTO journal_files(trade_date,action,known_at,source,reason,previous_revision) "
                              "VALUES ('2026-08-03','reinstate','9999','src','reason',?)", (r1,))

    def test_mixed_date_file_rejected_before_any_journal_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp,'j.db')
            J.initialize(db)
            rows = [F.src_row(f'S{i}','EQ','03-Aug-2026',100) for i in range(2000)]
            rows[-1] = F.src_row('LAST','EQ','04-Aug-2026',100)
            raw = Path(F.write_src(os.path.join(tmp,'mixed.csv'),rows)).read_bytes()
            with self.assertRaisesRegex(ValueError,'trade date'):
                J.append(db,'2026-08-03','initial','src','reason',raw)
            with sqlite3.connect(db) as c:
                self.assertEqual(c.execute('SELECT count(*) FROM journal_files').fetchone()[0],0)
                self.assertEqual(c.execute('SELECT count(*) FROM journal_rows').fetchone()[0],0)

    def test_concurrent_reconstructions_use_unique_same_parent_scratch(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal = os.path.join(tmp,'j.db')
            J.initialize(journal)
            raw = Path(F.write_src(os.path.join(tmp,'a.csv'),[F.src_row('T','EQ','03-Aug-2026',100)])).read_bytes()
            _, stamp = J.append(journal,'2026-08-03','initial','src','reason',raw)
            barrier = threading.Barrier(2)
            real_link = os.link
            links = []
            def link(source, target):
                links.append((source,target))
                barrier.wait(timeout=10)
                self.assertFalse(os.path.exists(target))
                real_link(source,target)
            def build(i):
                target = os.path.join(tmp,f'out{i}.db')
                J.reconstruct(journal,target,'2026-08-03',stamp)
                return target
            with patch.object(J.os,'link',side_effect=link):
                with ThreadPoolExecutor(max_workers=2) as pool:
                    targets = list(pool.map(build,[1,2]))
            self.assertEqual(len({src for src,_ in links}),2)
            self.assertTrue(all(os.path.dirname(src)==tmp for src,_ in links))
            self.assertTrue(all(os.path.exists(t) for t in targets))

    def test_reinstatement_transition_table_and_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal = os.path.join(tmp,'journal.db')
            J.initialize(journal)
            p1 = F.write_src(os.path.join(tmp,'one.csv'),[F.src_row('T','EQ','03-Aug-2026',100)])
            p2 = F.write_src(os.path.join(tmp,'two.csv'),[F.src_row('T','EQ','04-Aug-2026',100)])
            raw1, raw2 = Path(p1).read_bytes(), Path(p2).read_bytes()
            ticks = [dt.datetime(2026,8,5,tzinfo=dt.timezone.utc)+dt.timedelta(seconds=i) for i in range(10)]
            with patch.object(J,'_now',side_effect=ticks):
                for date, raw, actions in [
                    ('2026-08-03',raw1,['initial','replace','retract','reinstate','replace']),
                    ('2026-08-04',raw2,['initial','retract','reinstate','retract','reinstate'])]:
                    revisions = []
                    for action in actions:
                        rev, _ = J.append(journal,date,action,'src','reason',None if action=='retract' else raw)
                        revisions.append(rev)
                    with sqlite3.connect(journal) as c:
                        for i, action in enumerate(actions):
                            if action == 'reinstate':
                                self.assertEqual(c.execute('SELECT previous_revision FROM journal_files WHERE revision=?',
                                                           (revisions[i],)).fetchone()[0],revisions[i-1])
                    with self.assertRaisesRegex(ValueError,'history'):
                        J.append(journal,date,'reinstate','src','invalid double reinstatement',raw)
            with tempfile.TemporaryDirectory() as other:
                empty = os.path.join(other,'journal.db')
                J.initialize(empty)
                with self.assertRaisesRegex(ValueError,'history'):
                    J.append(empty,'2026-08-03','reinstate','src','never retracted',raw1)

    def test_reinstate_and_nse_date_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal = os.path.join(tmp, 'journal.db')
            J.initialize(journal)
            path = F.write_src(os.path.join(tmp, 'source.csv'), [F.src_row('T','EQ','04-Aug-2026',100)])
            raw = Path(path).read_bytes()
            # 18:29 UTC is still 3 August in India; 18:30 UTC is 4 August.
            early = dt.datetime(2026,8,3,18,29,tzinfo=dt.timezone.utc)
            with patch.object(J, '_now', return_value=early):
                with self.assertRaisesRegex(ValueError, 'precedes trade date'):
                    J.append(journal,'2026-08-04','initial','src','reason',raw)
                with self.assertRaisesRegex(ValueError, 'trade date'):
                    J.append(journal,'2026-08-03','initial','src','mislabeled',raw)
            times = [early + dt.timedelta(minutes=i) for i in (1,2,3,4)]
            with patch.object(J, '_now', side_effect=times):
                _, initial = J.append(journal,'2026-08-04','initial','src','first',raw)
                _, removed = J.append(journal,'2026-08-04','retract','src','incorrect retraction')
                with self.assertRaisesRegex(ValueError, 'history'):
                    J.append(journal,'2026-08-04','replace','src','not reinstatement',raw)
                _, restored = J.append(journal,'2026-08-04','reinstate','src','correct retraction',raw)
            for cutoff, expected in ((initial,1),(removed,0),(restored,1)):
                db = os.path.join(tmp, cutoff.replace(':','_')+'.db')
                with patch.object(J.os, 'link', wraps=os.link) as linked:
                    J.reconstruct(journal,db,'2026-08-04',cutoff)
                self.assertEqual(os.path.dirname(linked.call_args.args[0]), os.path.dirname(os.path.abspath(db)))
                with sqlite3.connect(db) as c:
                    self.assertEqual(c.execute('SELECT count(*) FROM bars').fetchone()[0],expected)
                    if expected:
                        expected_time = initial if cutoff == initial else restored
                        self.assertEqual(c.execute('SELECT known_at FROM reconstruction_sources').fetchone()[0],expected_time)
                        self.assertEqual(c.execute('SELECT imported_at FROM ingest_runs').fetchone()[0],expected_time)

    def test_failure_rolls_back_and_rebuild_does_not_expose_partial_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal = os.path.join(tmp, 'journal.db')
            J.initialize(journal)
            path = F.write_src(os.path.join(tmp,'src.csv'),[F.src_row('T','EQ','03-Aug-2026',100)])
            raw = Path(path).read_bytes()
            with sqlite3.connect(journal) as c:
                c.execute("CREATE TRIGGER test_fail BEFORE INSERT ON journal_rows BEGIN SELECT RAISE(ABORT,'injected'); END")
            with self.assertRaises(sqlite3.IntegrityError):
                J.append(journal,'2026-08-03','initial','src','test failure',raw)
            with sqlite3.connect(journal) as c:
                self.assertEqual(c.execute('SELECT count(*) FROM journal_files').fetchone()[0],0)
                c.execute('DROP TRIGGER test_fail')
            _, cutoff = J.append(journal,'2026-08-03','initial','src','test success',raw)
            target = os.path.join(tmp,'out.db')
            with patch.object(J.M, 'ingest_file', side_effect=RuntimeError('injected')):
                with self.assertRaisesRegex(RuntimeError,'injected'):
                    J.reconstruct(journal,target,'2026-08-03',cutoff)
            self.assertFalse(os.path.exists(target))
            self.assertFalse(any(name.startswith('.baranalysis-') for name in os.listdir(tmp)))

    def test_simultaneous_writers_have_one_initial_winner(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal = os.path.join(tmp, 'journal.db')
            J.initialize(journal)
            path = F.write_src(os.path.join(tmp,'src.csv'),[F.src_row('T','EQ','03-Aug-2026',100)])
            raw = Path(path).read_bytes()
            barrier = threading.Barrier(2)
            def worker():
                barrier.wait()
                try:
                    J.append(journal,'2026-08-03','initial','src','concurrent',raw)
                    return 'ok'
                except ValueError:
                    return 'conflict'
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(lambda _: worker(), range(2)))
            self.assertEqual(sorted(results), ['conflict','ok'])
            with sqlite3.connect(journal) as c:
                self.assertEqual(c.execute('SELECT count(*) FROM journal_files').fetchone()[0],1)
                self.assertEqual(c.execute('SELECT count(*) FROM journal_seals').fetchone()[0],1)

    def test_invalid_sources_and_nonadvancing_clock_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal = os.path.join(tmp, 'journal.db')
            J.initialize(journal)
            path = F.write_src(os.path.join(tmp, 'source.csv'),
                               [F.src_row('T', 'EQ', '03-Aug-2026', 100)])
            raw = Path(path).read_bytes()
            for source, reason in [('', 'reason'), ('source', '  ')]:
                with self.assertRaisesRegex(ValueError, 'required'):
                    J.append(journal, '2026-08-03', 'initial', source, reason, raw)
            instant = dt.datetime(2026, 8, 5, tzinfo=dt.timezone.utc)
            with patch.object(J, '_now', return_value=instant):
                J.append(journal, '2026-08-03', 'initial', 'test', 'test', raw)
                with self.assertRaisesRegex(ValueError, 'clock'):
                    J.append(journal, '2026-08-03', 'replace', 'test', 'test', raw)
            with self.assertRaises(ValueError):
                J.append(journal, '2026-08-04', 'initial', 'test', 'wrong trade date', raw)
            duplicate = F.write_src(os.path.join(tmp, 'duplicate.csv'),
                                    [F.src_row('T','EQ','04-Aug-2026',100)] * 2)
            with self.assertRaisesRegex(ValueError, 'duplicated'):
                J.append(journal, '2026-08-04', 'initial', 'test', 'duplicate', Path(duplicate).read_bytes())
            with sqlite3.connect(journal) as c:
                self.assertEqual(c.execute('SELECT count(*) FROM journal_files').fetchone()[0], 1)

    def test_source_to_replay_story_and_versioned_events(self):
        days = C._days()
        with tempfile.TemporaryDirectory() as tmp:
            journal = os.path.join(tmp, 'journal.db')
            J.initialize(journal)
            ticks = [dt.datetime(2026, 9, 1, tzinfo=dt.timezone.utc) + dt.timedelta(seconds=i) for i in range(27)]
            stamps = []
            with patch.object(J, '_now', side_effect=ticks):
                for i, date in enumerate(days[:25]):
                    source_date = dt.date.fromisoformat(date).strftime('%d-%b-%Y')
                    row = F.src_row('T', 'EQ', source_date, 91 if i == 24 else 100,
                                    vol=3000 if i == 24 else 1000, dq='500',
                                    dp='16.67' if i == 24 else '50', prev=100, o=100,
                                    h=100.5 if i == 24 else 101, l=90 if i == 24 else 99)
                    path = F.write_src(os.path.join(tmp, f'source{i}.csv'), [row])
                    _, stamp = J.append(journal, date, 'initial', f'test:{i}', 'synthetic source', Path(path).read_bytes())
                    stamps.append(stamp)
                date = days[25]
                source_date = dt.date.fromisoformat(date).strftime('%d-%b-%Y')
                path = F.write_src(os.path.join(tmp, 'late.csv'),
                                   [F.src_row('T', 'BE', source_date, 91, dq='-', dp='-')])
                _, interrupted_at = J.append(journal, date, 'initial', 'test:late', 'late BE source', Path(path).read_bytes())
                path = F.write_src(os.path.join(tmp, 'corrected.csv'),
                                   [F.src_row('T', 'EQ', source_date, 91)])
                _, corrected_at = J.append(journal, date, 'replace', 'test:corrected', 'corrected source', Path(path).read_bytes())
            results = []
            version_db = os.path.join(tmp, 'versions.db')
            V.initialize(version_db)
            for i, cutoff in enumerate([stamps[-1], interrupted_at, corrected_at, interrupted_at]):
                db = os.path.join(tmp, f'path{i}.db')
                J.reconstruct(journal, db, days[25], cutoff)
                story = R.story(db, 'T', days[25], 'weekly')
                _, events = S.replay(db, 'T', days[25], primary_scope='EQ')
                run = V.record(version_db, 'T', S.RULES['version'], days[25], events, source_key=f'test:{cutoff}')
                results.append((story['status'], [e['status'] for e in events], run))
            self.assertNotIn(S.INTERRUPTED, results[0][1])
            self.assertEqual(results[1][0], 'PAUSED')
            self.assertIn(S.INTERRUPTED, results[1][1])
            self.assertNotIn(S.INTERRUPTED, results[2][1])
            self.assertEqual(results[1], results[3])
            self.assertTrue(V.activate(version_db, 'T', results[1][2], 'synthetic review'))
            self.assertEqual(V.events_for_run(version_db, results[1][2])[1]['event_date'], days[25])

    def test_real_import_replay_story_and_historical_cutoffs(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal = os.path.join(tmp, 'journal.db')
            J.initialize(journal)
            file1 = F.write_src(os.path.join(tmp, 'a.csv'), [F.src_row('T', 'EQ', '03-Aug-2026', 100)])
            file2 = F.write_src(os.path.join(tmp, 'b.csv'), [F.src_row('T', 'BE', '04-Aug-2026', 100, dq='-', dp='-')])
            file3 = F.write_src(os.path.join(tmp, 'c.csv'), [F.src_row('T', 'EQ', '04-Aug-2026', 100)])
            ticks = [dt.datetime(2026, 8, 5, 10, i, tzinfo=dt.timezone.utc) for i in range(4)]
            with patch.object(J, '_now', side_effect=ticks):
                _, t1 = J.append(journal, '2026-08-03', 'initial', 'test:a', 'first observation', Path(file1).read_bytes())
                _, t2 = J.append(journal, '2026-08-04', 'initial', 'test:b', 'late observation', Path(file2).read_bytes())
                _, t3 = J.append(journal, '2026-08-04', 'replace', 'test:c', 'source correction', Path(file3).read_bytes())
                _, t4 = J.append(journal, '2026-08-04', 'retract', 'test:c', 'source retracted')
            seen = []
            for i, cutoff in enumerate([t1, t2, t3, t4]):
                db = os.path.join(tmp, f'rebuilt{i}.db')
                J.reconstruct(journal, db, '2026-08-04', cutoff)
                seen.append(R.story(db, 'T', '2026-08-04', 'weekly')['status'])
                if i == 1:
                    with sqlite3.connect(db) as c:
                        self.assertEqual(c.execute("SELECT series FROM non_eq_observations WHERE symbol='T'").fetchone()[0], 'BE')
                        self.assertEqual(c.execute("SELECT count(*) FROM bars WHERE date='2026-08-04'").fetchone()[0], 0)
            self.assertEqual(seen, ['UNAVAILABLE', 'PAUSED', 'DESCRIPTIVE_ONLY', 'UNAVAILABLE'])
            with sqlite3.connect(journal) as c:
                self.assertEqual(c.execute('SELECT count(*) FROM journal_files').fetchone()[0], 4)
                self.assertEqual(c.execute('SELECT count(*) FROM journal_rows').fetchone()[0], 3)
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute('DELETE FROM journal_files')
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute('UPDATE journal_rows SET symbol=\'X\'')
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute("INSERT INTO journal_rows VALUES (1,999,'X','EQ','{}')")
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute("INSERT OR REPLACE INTO journal_seals VALUES (1)")
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute("INSERT OR REPLACE INTO journal_files SELECT * FROM journal_files WHERE revision=1")
            # An old cutoff remains unchanged after later records have been appended.
            db = os.path.join(tmp, 'rebuilt_again.db')
            J.reconstruct(journal, db, '2026-08-04', t2)
            self.assertEqual(R.story(db, 'T', '2026-08-04', 'weekly')['status'], 'PAUSED')
            db = os.path.join(tmp, 'effective_before.db')
            J.reconstruct(journal, db, '2026-08-03', t4)
            with sqlite3.connect(db) as c:
                self.assertEqual(c.execute('SELECT MAX(date) FROM bars').fetchone()[0], '2026-08-03')

    def test_reconstruction_detects_row_evidence_disagreement(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal = os.path.join(tmp, 'journal.db')
            J.initialize(journal)
            path = F.write_src(os.path.join(tmp,'src.csv'),[F.src_row('T','EQ','03-Aug-2026',100)])
            _, cutoff = J.append(journal,'2026-08-03','initial','src','test',Path(path).read_bytes())
            # Simulate a privileged operator bypassing a trigger; this is not tamper-proof storage.
            with sqlite3.connect(journal) as c:
                c.execute('DROP TRIGGER journal_rows_no_update')
                c.execute("UPDATE journal_rows SET symbol='X'")
            target = os.path.join(tmp,'out.db')
            with self.assertRaisesRegex(ValueError, 'do not match'):
                J.reconstruct(journal,target,'2026-08-03',cutoff)
            self.assertFalse(os.path.exists(target))


if __name__ == '__main__':
    unittest.main()
