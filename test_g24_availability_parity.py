"""Gate 1 contract parity tests on synthetic EQ-only fixtures."""
from contextlib import closing
import copy
import importlib.util
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import metrics_v2 as M
import milestone1 as G
import test_metrics_v2 as T

ROOT = Path(__file__).resolve().parent
REFERENCE = ROOT / "isolated_story_path"
# Optional private input for sibling review tests. The repository contains no
# default machine path, file digest, or private pilot fixture.
PILOT = Path(os.environ.get("BARANALYSIS_TEST_PILOT_DB",
                            "__optional_private_pilot_db_not_configured__"))


def module_from(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


L = module_from("g24_gate1_reference", REFERENCE / "milestone1.py")
R = module_from("g24_unchanged_reader", REFERENCE / "pilot_story_reader.py")
S = module_from("g24_gate1_state", REFERENCE / "state_engine.py")
FIELDS = {
    "session_status", "baseline_n", "baseline_window", "baseline_reliable",
    "delivery_available", "delivery_baseline_reliable", "week_complete",
    "weekly_comparison_reliable", "weekly_candle_available", "week_in_progress",
    "week_status", "weekly_ratio_basis", "special_session",
    "close_comparison_available", "close_location_available", "gap_and_intraday_available",
    "prior_week_return_available", "prior_week_low_available", "gates",
}


def serialized(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


class AvailabilityParity(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.days = T.trading_days("2025-01-06", 45)
        self.rows = [T.bar(day, 100+i, 100+i, 103+i, 98+i, 101+i,
                           1000+10*i, 500+5*i, sym="SYN")
                     for i, day in enumerate(self.days)]

    def make_db(self, rows=None):
        path = T.make_db(rows if rows is not None else self.rows)
        self.addCleanup(lambda: os.path.exists(path) and os.unlink(path))
        with closing(sqlite3.connect(path)) as c, c:
            c.execute("ALTER TABLE bars ADD COLUMN delivery_status TEXT DEFAULT 'ok'")
        # Build the required schema on this disposable synthetic database only.
        L.migrate_schema(path)
        G.migrate_schema(path)
        return path

    def reader(self, db, provider, day, view):
        with patch.object(R, "G", provider), patch.object(R, "S", S):
            return R.story(db, "SYN", day, view)

    def compare(self, db, day, view):
        ref = L.story_layer1(db, "SYN", day)
        actual = M.story_layer1(db, "SYN", day)
        self.assertEqual(set(ref["availability"]), FIELDS)
        self.assertEqual(set(actual["availability"]), FIELDS)
        self.assertEqual(serialized(actual["availability"]), serialized(ref["availability"]))
        self.assertEqual(serialized(actual), serialized(ref))
        before = self.reader(db, L, day, view)
        after = self.reader(db, M, day, view)
        self.assertEqual(serialized(after), serialized(before))
        return after

    def test_normal_daily_and_weekly_reader_parity(self):
        db = self.make_db()
        day = self.days[-1]
        for view in ("daily", "weekly"):
            with self.subTest(view=view):
                result = self.compare(db, day, view)
                self.assertEqual(result["symbol"], "SYN")

    def test_short_history_withholds_rolling_comparison_and_keeps_parity(self):
        db = self.make_db(self.rows[:9])
        result = self.compare(db, self.days[8], "daily")
        self.assertFalse(result["availability"]["baseline_reliable"])
        self.assertTrue(result["availability"]["close_comparison_available"])

    def test_incomplete_week_parity_is_descriptive_only(self):
        db = self.make_db()
        day = self.days[-2]
        result = self.compare(db, day, "weekly")
        self.assertEqual(result["status"], "DESCRIPTIVE_ONLY")
        self.assertEqual(result["comparison_status"], "WITHHELD")

    def test_delivery_integrity_denial_preserves_price_availability(self):
        db = self.make_db()
        day = self.days[-1]
        with closing(sqlite3.connect(db)) as c, c:
            c.execute("UPDATE bars SET deliv_pct=101 WHERE symbol='SYN' AND date=?", (day,))
        result = self.compare(db, day, "daily")
        self.assertTrue(result["availability"]["baseline_reliable"])
        self.assertFalse(result["availability"]["delivery_available"])

    def test_canonical_gate_denial_is_named_and_suppresses_ratio(self):
        db = self.make_db()
        day = self.days[-1]
        original = M.story_layer1(db, "SYN", day)
        self.assertIsNotNone(original["metrics"]["daily"]["spread_ratio"])
        gate = copy.deepcopy(original["daily_gate"])
        gate["price_volume"]["allowed"] = False
        gate["price_volume"]["reasons"] = ["synthetic canonical gate denial"]
        with patch.object(G, "gate_story_daily", return_value=gate):
            result = self.reader(db, M, day, "daily")
        prose = " ".join(result.get(k, "") for k in ("where", "open_question", "watch"))
        self.assertFalse(result["availability"]["baseline_reliable"])
        self.assertIn("synthetic canonical gate denial", prose)
        self.assertTrue(result["availability"]["delivery_available"])


if __name__ == "__main__":
    unittest.main()
