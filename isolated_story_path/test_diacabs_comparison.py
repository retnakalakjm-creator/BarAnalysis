"""Controls for the DIACABS reconstruction comparison; no production writes."""
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'repo_snapshot'/'src'))
sys.path.insert(0,str(Path(__file__).resolve().parent))
import compare_diacabs_reconstruction as C


class ComparisonTest(unittest.TestCase):
    def test_comparison_detects_changed_reference_and_short_baseline(self):
        pilot = ROOT/'DIACABS_EQ_Pilot_20261203'/'diacabs_eq_pilot.sqlite'
        sources = ROOT/'DIACABS_EQ_Pilot_20261203'/'source'
        with tempfile.TemporaryDirectory() as tmp:
            altered = os.path.join(tmp,'reference.db')
            with C.ro(pilot) as src, sqlite3.connect(altered) as dst:
                src.backup(dst)
            with sqlite3.connect(altered) as c:
                c.execute("UPDATE bars SET close=close-0.75 WHERE symbol='DIACABS' AND date='2026-12-03'")
            result = C.compare(Path(altered),sources)
            self.assertTrue(any(x['path']=='bars.2026-12-03[4]' for x in result['bar_differences']))
            self.assertTrue(result['metrics_differences'])
            probe = result['short_baseline_probe']
            self.assertEqual(probe['prior_baseline_sessions'],8)
            self.assertIsNone(probe['spread_ratio'])
            self.assertIsNone(probe['volume_ratio'])
            self.assertFalse(probe['price_gate']['allowed'])
            self.assertIn('unavailable',probe['story_where'])
            self.assertNotIn('×',probe['story_open_question'])


if __name__ == '__main__':
    unittest.main()
