"""Focused MP-05 and MP-04 correction tests. All databases are disposable."""
from contextlib import closing
import hashlib
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import app
import market_story_grounded as G
import market_story_interpretive as I
import market_story_structured as S
from market_story_structured_reader import install_structured_reader
import milestone1 as M
import test_metrics_v2 as T
from test_interpretive_story import sample


def facts():
    f = sample()
    f["gap_pct"] = 1.0
    e = f["story_evidence"]
    e["availability"].update(gap_and_intraday_available=True)
    e["metrics"] = {"open_to_close_pct": -5.0}
    return f


class StructuredStory(unittest.TestCase):
    def test_gap_and_intraday_on_both_mp04_readers(self):
        f = facts()
        for reader in (G, I):
            text = reader.render(f, "daily")
            self.assertIn("opening gap", text)
            self.assertIn("+1.00%", text)
            self.assertIn("open-to-close move was -5.00%", text)

    def test_prior_bar_is_independent_of_ratio_gate(self):
        f = facts()
        f["story_evidence"]["availability"]["baseline_reliable"] = False
        s = S.interpret(f, "daily", replay_verified=True)
        self.assertIn("2026-12-14", s["controlling_behaviour"]["text"])
        self.assertNotIn("1.50x", s["effort_result"]["text"])
        self.assertTrue(s["effort_result"]["withheld"])

    def test_withheld_values_never_render(self):
        f = facts()
        f["story_evidence"]["availability"].update(
            gap_and_intraday_available=False, close_comparison_available=False,
            baseline_reliable=False, delivery_baseline_reliable=False)
        f["gap_pct"] = 999.99
        f["volume_ratio"] = 888.88
        f["delivery_qty_ratio"] = 777.77
        for reader in (G, I, S):
            text = reader.render(f, "daily")
            self.assertNotIn("999.99", text)
            self.assertNotIn("888.88", text)
            self.assertNotIn("777.77", text)
            self.assertIn("withheld", text)
        self.assertIn("gap and intraday", S.render(f, "daily").lower())

    def test_replay_empty_and_unavailable_are_distinct(self):
        f = facts()
        self.assertEqual(S.interpret(f, "daily")["lifecycle"]["basis"], "unavailable")
        self.assertIn("no qualifying engine candidate",
                      S.interpret(f, "daily", replay_verified=True)["lifecycle"]["text"])

    def test_withheld_gap_does_not_influence_interpretation(self):
        f = facts()
        f["story_evidence"]["availability"]["gap_and_intraday_available"] = False
        f["gap_pct"] = -10
        first = S.render(f, "daily")
        f["gap_pct"] = 10
        self.assertEqual(first, S.render(f, "daily"))

    def test_replay_and_cutoff_reject_future(self):
        f = facts()
        f["story_evidence"]["lifecycle_events"] = [
            {"candidate_id": "x", "event_date": "2026-12-16",
             "status": "CANDIDATE", "level": 94, "rules_version": "3g"}]
        with self.assertRaises(ValueError):
            S.render(f, "daily")
        f = facts()
        f["previous_sessions"] = f["previous_sessions"].replace("2026-12-14", "2026-12-16")
        with self.assertRaises(ValueError):
            S.render(f, "daily")

    def test_mixed_participation_requires_eligible_evidence(self):
        f = facts()
        f.update(open=98, high=101, low=94, close=99, result_pct=1)
        f.update(volume_ratio=.8, spread_ratio=.9, delivery_pct=55, delivery_pct_median_20=50)
        s = S.interpret(f, "daily", replay_verified=True)
        self.assertIn("range trading possible", s["competing_explanation"]["text"])
        f["story_evidence"]["availability"]["delivery_baseline_reliable"] = False
        self.assertIn("No competing", S.interpret(f, "daily")["competing_explanation"]["text"])

    def test_weekly_incomplete_withholds_and_no_future(self):
        f = facts()
        text = S.render(f, "weekly")
        self.assertIn("prior-week price comparisons", text)
        self.assertNotIn("0.80x reference", text)
        f["wk_daily_summary"] = f["wk_daily_summary"].replace("2026-12-15:", "2026-12-16:")
        with self.assertRaises(ValueError):
            S.render(f, "weekly")

    def test_validation_rejects_edits(self):
        f = facts()
        text = S.render(f, "daily")
        self.assertTrue(S.validate(text, f, "daily"))
        with self.assertRaises(ValueError):
            S.validate(text + " confirmed reversal", f, "daily")

    def test_read_only_opt_in_route(self):
        days = T.trading_days("2026-06-01", 26)
        rows = T.flat_rows(days[:24], dq=990)
        rows += [T.bar(days[24], 100, 100, 100.5, 90, 91, 3000, 990),
                 T.bar(days[25], 91, 91, 98, 90.5, 97, 1000, 990)]
        with tempfile.TemporaryDirectory() as root:
            db = Path(root) / "source.db"
            Path(T.make_db(rows)).replace(db)
            M.migrate_schema(db)
            before = hashlib.sha256(db.read_bytes()).hexdigest()
            with patch.object(app, "DB", str(db)), patch.dict(app.app.extensions):
                app.app.extensions.pop("story_presentation", None)
                app.app.extensions.pop("story_interpretation", None)
                app.app.extensions["grounded_capture"] = (lambda: app.DB, app.capture_story_on)
                client = app.app.test_client()
                url = f"/market-story?symbol=T&cutoff={days[-1]}&view=daily"
                self.assertIn(b"g3-grounded-preview", client.get(url).data)
                install_structured_reader(app.app)
                response = client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertIn(b"mp05-structured-v1", response.data)
                self.assertIn(b"Structured interpretation", response.data)
                self.assertIn(b"was confirmed", response.data)
                self.assertEqual(client.get(url.replace("daily", "weekly")).status_code, 200)
            self.assertEqual(before, hashlib.sha256(db.read_bytes()).hexdigest())


if __name__ == "__main__":
    unittest.main()
