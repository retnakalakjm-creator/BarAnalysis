"""Gate 1 availability and unchanged-consumer parity; no story wrapper transforms."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import metrics_v2 as M
import milestone1 as G

ROOT = Path(__file__).resolve().parent
REFERENCE = ROOT / "isolated_story_path"
PILOT = ROOT / "DIACABS_EQ_Pilot_20261203" / "diacabs_eq_pilot.sqlite"


def module_from(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# Load the exact Gate 1 source under separate names: the canonical engine's
# import of milestone1 must continue to resolve to the root production module.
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


def serialized(obj):
    # Preserve types, list order, and literal strings, not just Python's bool/int equality.
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False)


def prose(result):
    return " ".join(result.get(k, "") for k in ("where", "open_question", "watch"))


class AvailabilityParity(unittest.TestCase):
    def setUp(self):
        if not PILOT.exists():
            self.skipTest("retained DIACABS pilot missing")
        self.digest = hashlib.sha256(PILOT.read_bytes()).hexdigest()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = str(Path(self.tmp.name) / "working.sqlite")
        shutil.copy2(PILOT, self.db)

    def tearDown(self):
        self.assertEqual(hashlib.sha256(PILOT.read_bytes()).hexdigest(), self.digest)

    def read(self, provider, day, view):
        # Exact original reader implementation; ONLY substitute the provider
        # object. Same Gate 1 lifecycle replay on both sides.
        with patch.object(R, "G", provider), patch.object(R, "S", S):
            return R.story(self.db, "DIACABS", day, view)

    def compare(self, day, view):
        ref = L.story_layer1(self.db, "DIACABS", day)
        actual = M.story_layer1(self.db, "DIACABS", day)
        self.assertEqual(set(ref["availability"]), FIELDS)
        self.assertEqual(set(actual["availability"]), FIELDS)
        self.assertEqual(serialized(actual["availability"]), serialized(ref["availability"]))
        self.assertEqual(serialized(actual), serialized(ref))
        before = self.read(L, day, view)
        after = self.read(M, day, view)
        self.assertEqual(serialized(after), serialized(before))
        for key in ("where", "open_question", "watch"):
            self.assertEqual(after[key], before[key], key)
        return after

    def test_five_decisive_cases_exact_unchanged_reader_output(self):
        for day, view, n, reliable, status in (
            ("2026-11-16", "daily", 8, False, "DESCRIPTIVE_ONLY"),
            ("2026-12-02", "daily", 19, False, "DESCRIPTIVE_ONLY"),
            ("2026-12-03", "daily", 20, True, "AVAILABLE"),
            ("2026-11-08", "daily", None, False, "DESCRIPTIVE_ONLY"),
            ("2026-11-08", "weekly", None, False, "UNAVAILABLE"),
        ):
            with self.subTest(day=day, view=view):
                after = self.compare(day, view)
                a = after["availability"]
                self.assertEqual(a["baseline_n"], n)
                self.assertIs(a["baseline_reliable"], reliable)
                self.assertEqual(after["status"], status)
                self.assertFalse(a["weekly_comparison_reliable"])
                if reliable:
                    self.assertTrue(a["delivery_baseline_reliable"])
                    self.assertIn("Range was 0.76×", prose(after))
                else:
                    self.assertNotRegex(prose(after), r"\d+(?:\.\d+)?\s*[×x]")
                self.assertNotIn("scope", a)
                if n == 8:
                    self.assertIn("8 of 20 prior sessions", prose(after))
                    self.assertIn("Delivery was 58.83%", prose(after))
                    self.assertTrue(a["delivery_available"])
                    self.assertFalse(a["delivery_baseline_reliable"])

    def test_additional_weekly_views_exact_parity(self):
        for day in ("2026-11-16", "2026-12-02", "2026-12-03"):
            with self.subTest(day=day):
                after = self.compare(day, "weekly")
                self.assertEqual(after["status"], "DESCRIPTIVE_ONLY")
                self.assertEqual(after["comparison_status"], "WITHHELD")

    def test_paused_and_missing_sessions_exact_parity(self):
        for day, status in (("2026-08-04", "PAUSED"), ("2026-12-04", "UNAVAILABLE")):
            for view in ("daily", "weekly"):
                with self.subTest(day=day, view=view):
                    after = self.compare(day, view)
                    self.assertEqual(after["status"], status)
                    self.assertIsNone(after["availability"]["baseline_n"])

    def test_delivery_integrity_measured_and_baseline_denial_preserve_valid_price(self):
        # Actual DB copies only. Different scope of failure for measured versus prior observation.
        for date in ("2026-11-30", "2026-12-03"):
            with self.subTest(date=date):
                shutil.copy2(PILOT, self.db)
                with sqlite3.connect(self.db) as c:
                    c.execute("UPDATE bars SET deliv_pct=101 WHERE symbol='DIACABS' AND date=?", (date,))
                after = self.compare("2026-12-03", "daily")
                a = after["availability"]
                self.assertTrue(a["baseline_reliable"])
                self.assertFalse(a["delivery_baseline_reliable"])
                self.assertIs(a["delivery_available"], date != "2026-12-03")
                self.assertIn("Range was 0.76×", prose(after))
                self.assertEqual("Delivery was " in prose(after), date != "2026-12-03")
                self.assertIsNone(M.story_layer1(self.db, "DIACABS", "2026-12-03")["metrics"]["daily"]["dly_qty_ratio"])

    def test_reason_and_numeric_denial_negative_control_on_canonical_provider(self):
        original = M.story_layer1(self.db, "DIACABS", "2026-12-03")
        self.assertIsNotNone(original["metrics"]["daily"]["spread_ratio"])
        gate = copy.deepcopy(original["daily_gate"])
        gate["price_volume"]["allowed"] = False
        gate["price_volume"]["reasons"] = ["synthetic canonical gate denial"]
        with patch.object(G, "gate_story_daily", return_value=gate):
            after = self.read(M, "2026-12-03", "daily")
        self.assertFalse(after["availability"]["baseline_reliable"])
        self.assertIn("synthetic canonical gate denial", prose(after))
        self.assertNotRegex(prose(after), r"\d+(?:\.\d+)?\s*[×x]")
        self.assertTrue(after["availability"]["delivery_available"])

    def test_canonical_story_entry_no_scope_override_and_no_db_mutation(self):
        digest = hashlib.sha256(Path(self.db).read_bytes()).hexdigest()
        with patch.object(M, "compute_equity", wraps=M.compute_equity) as compute:
            self.compare("2026-12-03", "daily")
        self.assertEqual(compute.call_count, 2)  # direct canonical read and reader invocation
        with self.assertRaises(TypeError):
            M.story_layer1(self.db, "DIACABS", "2026-12-03", primary_scope="ALL")
        self.assertEqual(hashlib.sha256(Path(self.db).read_bytes()).hexdigest(), digest)


if __name__ == "__main__":
    unittest.main()
