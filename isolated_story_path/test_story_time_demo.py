"""Synthetic snapshot experiment; this is not the production ingestion contract."""
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

# Resolve the source helpers relative to the repository, not the caller's cwd.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'repo_snapshot', 'src'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_calibration as C
import test_eq_enforcement as E
import state_engine as S
import pilot_story_reader as R


def copy_db(source, target):
    with sqlite3.connect(source) as src, sqlite3.connect(target) as dst:
        src.backup(dst)


class SnapshotExperiment(unittest.TestCase):
    def test_diacabs_story_reports_weekly_gate_and_does_not_claim_point_in_time(self):
        db = os.path.join(ROOT, 'DIACABS_EQ_Pilot_20261203', 'diacabs_eq_pilot.sqlite')
        daily = R.story(db, 'DIACABS', '2026-12-03', 'daily')
        weekly = R.story(db, 'DIACABS', '2026-12-03', 'weekly')
        self.assertEqual(daily['knowledge_time_status'], 'UNVERIFIED')
        self.assertTrue(daily['gate']['price_volume']['allowed'])
        self.assertEqual(weekly['knowledge_time_status'], 'UNVERIFIED')
        self.assertEqual(weekly['status'], 'DESCRIPTIVE_ONLY')
        self.assertEqual(weekly['comparison_status'], 'WITHHELD')
        self.assertFalse(weekly['weekly_gate']['allowed'])
        self.assertTrue(any('week in progress' in r for r in weekly['weekly_gate']['reasons']))
        self.assertTrue(any('baseline not established' in r for r in weekly['weekly_gate']['reasons']))
        self.assertIn('in progress', weekly['where'])
        self.assertNotIn('prior-week close', weekly['where'])
        self.assertNotIn('0.29%', weekly['where'])
        self.assertNotIn('345.85', weekly['watch'])

    def test_weekly_gate_controls_comparison_output(self):
        db = os.path.join(ROOT, 'DIACABS_EQ_Pilot_20261203', 'diacabs_eq_pilot.sqlite')
        denied = R.story(db, 'DIACABS', '2026-12-03', 'weekly')
        self.assertEqual(denied['comparison_status'], 'WITHHELD')
        self.assertNotIn('prior-week close', denied['where'])
        with patch.object(R.G, 'gate_weekly', return_value={'allowed': True, 'reasons': []}):
            allowed = R.story(db, 'DIACABS', '2026-12-03', 'weekly')
        self.assertEqual(allowed['comparison_status'], 'ALLOWED')
        self.assertIn('prior-week close', allowed['where'])
        self.assertIn('345.85', allowed['watch'])

    def test_late_observation_and_retraction_do_not_change_earlier_snapshot(self):
        d = C._days()
        original = E.build(d, [d[25]])
        with tempfile.TemporaryDirectory() as tmp:
            early = os.path.join(tmp, 'early.db')
            later = os.path.join(tmp, 'later.db')
            retracted = os.path.join(tmp, 'retracted.db')
            copy_db(original, early)
            copy_db(early, later)
            # Synthetic observation added later with an earlier effective session.
            E.add_interruption(later, d[25], d[24], d[26])
            copy_db(later, retracted)
            with sqlite3.connect(retracted) as c:
                c.execute('DELETE FROM series_interruptions')

            early_before = R.story(early, 'T', d[25], 'weekly')
            late_story = R.story(later, 'T', d[25], 'weekly')
            retracted_story = R.story(retracted, 'T', d[25], 'weekly')
            early_after = R.story(early, 'T', d[25], 'weekly')
            self.assertEqual(early_before, early_after)
            self.assertEqual(late_story['status'], 'PAUSED')
            self.assertTrue(any(e['status'] == S.INTERRUPTED for e in late_story['lifecycle_events']))
            self.assertNotEqual(retracted_story['status'], 'PAUSED')
            self.assertEqual(early_after['knowledge_time_status'], 'UNVERIFIED')

            # Event persistence is performed on a disposable copy, not on an archived input.
            work = os.path.join(tmp, 'work.db')
            copy_db(later, work)
            _, events = S.replay(work, 'T', d[25], primary_scope='EQ')
            saved = S.persist_event_run(work, 'T', d[25], events)
            self.assertEqual(S.persist_event_run(work, 'T', d[25], events)['event_run'], 'unchanged')
            with sqlite3.connect(work) as c:
                self.assertEqual(c.execute("SELECT count(*) FROM state_event_log WHERE status='INTERRUPTED'").fetchone()[0], 1)
            self.assertGreaterEqual(saved['added'], 1)


if __name__ == '__main__':
    unittest.main()
