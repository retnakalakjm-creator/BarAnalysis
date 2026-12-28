"""MP-03 interpretation tests, including a disposable reader integration test."""
from contextlib import closing
from pathlib import Path
import hashlib
import sqlite3
import tempfile
import unittest

import market_story_interpretive as I


def sample():
    return {
        "date": "2026-12-15", "open": 100., "high": 102., "low": 94., "close": 95.,
        "result_pct": -5., "close_loc_pct": 12.5, "volume_ratio": 1.5,
        "spread_ratio": 1.2, "delivery_pct": 50., "delivery_qty_ratio": 1.,
        "delivery_pct_median_20": 48.,
        "previous_sessions": (
            "2026-12-14: result +2.00%, close within range 75.00%, volume vs prior 20 0.80x, high 101.00, low 97.00, close 100.00 | "
            "2026-12-11: result -1.00%, close within range 25.00%, volume vs prior 20 1.10x, high 100.00, low 97.00, close 98.00"),
        "wk_start": "2026-12-14", "wk_open": 100., "wk_high": 102., "wk_low": 94.,
        "wk_close": 95., "wk_prior_high": 103., "wk_prior_low": 96.,
        "wk_daily_summary": "2026-12-14: result +2.00%, spread 1.00x, volume 0.80x vs prior 20 sessions, close within range 75.00%, delivery 50.00% | 2026-12-15: result -5.00%, spread 1.20x, volume 1.50x vs prior 20 sessions, close within range 12.50%, delivery 50.00%",
        "story_evidence": {
            "availability": {"close_comparison_available": True, "close_location_available": True,
                             "baseline_reliable": True, "delivery_available": True,
                             "delivery_baseline_reliable": True, "weekly_candle_available": True,
                             "week_complete": False, "weekly_comparison_reliable": False},
            "daily_gate": {}, "weekly_gate": {"allowed": False, "reasons": ["withheld: incomplete week"]},
            "lifecycle_events": []}}


class Interpretive(unittest.TestCase):
    def test_daily_relationships_and_validation(self):
        f = sample()
        text = I.render(f, "daily")
        self.assertIn("decline came on 1.50x", text)
        self.assertIn("fell below the recorded 2026-12-14 low of 97.00", text)
        self.assertIn("remain below the 2026-12-14 low of 97.00", text)
        self.assertIn("2.00% on 2026-12-14", text)
        self.assertTrue(I.validate(text, f, "daily"))
        with self.assertRaises(ValueError):
            I.validate(text + " invented", f, "daily")

    def test_weekly_path_and_withholding(self):
        text = I.render(sample(), "weekly")
        self.assertIn("5.00% on 2026-12-15", text)
        self.assertNotIn("The final reported gain followed", text)
        self.assertIn("comparisons are withheld", text)
        self.assertNotIn("fell below the prior week's low", text)

    def test_missing_baseline_does_not_invent_volume(self):
        f = sample()
        f["story_evidence"]["availability"]["baseline_reliable"] = False
        f["volume_ratio"] = None
        text = I.render(f, "daily")
        self.assertIn("comparisons are withheld", text)
        self.assertNotIn("above-reference volume", text)

    def test_future_or_duplicate_history_rejected(self):
        for d in ("2026-12-16", "2026-12-15", "2026-12-11"):
            f = sample()
            f["previous_sessions"] = f["previous_sessions"].replace("2026-12-14", d)
            with self.assertRaises(ValueError):
                I.render(f, "daily")

    def test_lifecycle_and_future_event(self):
        f = sample()
        ev = {"candidate_id": "candidate-a", "event_date": "2026-12-11",
              "status": "FAILED", "level": 99., "rules_version": "3g"}
        f["story_evidence"]["lifecycle_events"] = [ev]
        text = I.render(f, "daily")
        self.assertIn("On 2026-12-11 it failed", text)
        self.assertNotIn("recover above or remain below the recorded level of 99.00", text)
        ev["event_date"] = "2026-12-16"
        with self.assertRaises(ValueError):
            I.render(f, "daily")

    def test_weekly_future_rejected(self):
        f = sample()
        f["wk_daily_summary"] = f["wk_daily_summary"].replace("2026-12-15:", "2026-12-16:")
        with self.assertRaises(ValueError):
            I.render(f, "weekly")

    def test_real_capture_on_disposable_synthetic_database(self):
        import app
        import milestone1 as M
        import test_metrics_v2 as T
        days = T.trading_days("2026-06-01", 26)
        rows = T.flat_rows(days[:24], dq=990)
        rows += [T.bar(days[24],100,100,100.5,90,91,3000,990),
                 T.bar(days[25],91,91,98,90.5,97,1000,990)]
        with tempfile.TemporaryDirectory() as root:
            db = Path(root) / "source.db"
            Path(T.make_db(rows)).replace(db)
            M.migrate_schema(db)
            before = hashlib.sha256(db.read_bytes()).digest()
            with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as c:
                c.row_factory = sqlite3.Row
                c.execute("BEGIN")
                facts = app.capture_story_on(c, "T", days[-1])
                for view in ("daily", "weekly"):
                    text = I.render(facts, view)
                    self.assertTrue(I.validate(text, facts, view))
                    self.assertIn("What to watch", text)
                c.rollback()
            self.assertEqual(before, hashlib.sha256(db.read_bytes()).digest())

    def test_replayed_lifecycle_chronology_and_cutoff(self):
        import app
        import milestone1 as M
        import test_metrics_v2 as T
        days = T.trading_days("2026-06-01", 26)
        rows = T.flat_rows(days[:24], dq=990)
        rows += [T.bar(days[24], 100, 100, 100.5, 90, 91, 3000, 990),
                 T.bar(days[25], 91, 91, 98, 90.5, 97, 1000, 990)]
        with tempfile.TemporaryDirectory() as root:
            db = Path(root) / "source.db"
            Path(T.make_db(rows)).replace(db)
            M.migrate_schema(db)
            with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as c:
                c.row_factory = sqlite3.Row
                c.execute("BEGIN")
                early = app.capture_story_on(c, "T", days[24])
                later = app.capture_story_on(c, "T", days[25])
                early_events = early["story_evidence"]["lifecycle_events"]
                late_events = later["story_evidence"]["lifecycle_events"]
                self.assertEqual([e["status"] for e in early_events], ["CANDIDATE"])
                self.assertEqual([e["status"] for e in late_events], ["CANDIDATE", "CONFIRMED"])
                self.assertEqual(early_events[0]["candidate_id"], late_events[1]["candidate_id"])
                self.assertEqual(early_events[0]["level"], late_events[1]["level"])
                for view in ("daily", "weekly"):
                    first = I.render(early, view)
                    final = I.render(later, view)
                    self.assertNotIn(days[25], first)
                    self.assertNotIn("was confirmed", first)
                    self.assertIn("opened as a candidate", final)
                    self.assertIn("was confirmed", final)
                    self.assertIn(late_events[1]["evidence"].split(": ", 1)[1], final)
                    self.assertTrue(I.validate(final, later, view))
                c.rollback()


if __name__ == "__main__":
    unittest.main()
