"""MP-04 Flask integration tests on disposable databases."""
from contextlib import closing
import hashlib
import os
import subprocess
import sys
from html import unescape
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import app
import market_story_interpretive as I
import market_story_reader as R
import milestone1 as M
import state_engine as S
import test_metrics_v2 as T
from market_story_cached import install_verified_reader
from market_story_interpretive_reader import install_interpretive_reader


class InterpretiveReader(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "source.db"
        self.cache = Path(self.tmp.name) / "cache.db"
        days = T.trading_days("2026-06-01", 26)
        rows = T.flat_rows(days[:24], dq=990)
        rows += [T.bar(days[24], 100, 100, 100.5, 90, 91, 3000, 990),
                 T.bar(days[25], 91, 91, 98, 90.5, 97, 1000, 990)]
        Path(T.make_db(rows)).replace(self.db)
        M.migrate_schema(self.db)
        self.early, self.late = days[-2:]
        self.patch = patch.object(app, "DB", str(self.db))
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.extensions = patch.dict(app.app.extensions, {}, clear=False)
        self.extensions.start()
        self.addCleanup(self.extensions.stop)
        app.app.extensions.pop("story_presentation", None)
        app.app.extensions["grounded_capture"] = (lambda: app.DB, app.capture_story_on)
        self.client = app.app.test_client()

    def url(self, view="daily", cutoff=None):
        return f"/market-story?symbol=T&cutoff={cutoff or self.late}&view={view}"

    def test_opt_in_and_separate_views_are_read_only(self):
        before = hashlib.sha256(self.db.read_bytes()).digest()
        default = self.client.get(self.url())
        self.assertEqual(default.status_code, 200)
        self.assertIn(b"g3-grounded-preview", default.data)
        install_interpretive_reader(app.app)
        for view in ("daily", "weekly"):
            with closing(sqlite3.connect(self.db.as_uri() + "?mode=ro", uri=True)) as c:
                c.row_factory = sqlite3.Row
                c.execute("BEGIN")
                facts = app.capture_story_on(c, "T", self.late)
                text = I.render(facts, view)
                c.rollback()
            page = self.client.get(self.url(view))
            self.assertEqual(page.status_code, 200)
            self.assertIn(I.VERSION.encode(), page.data)
            for line in text.splitlines():
                if line and line not in ("Where the story stands", "What remains open", "What to watch"):
                    self.assertIn(line, unescape(page.get_data(as_text=True)))
            self.assertIn(b"Full dated lifecycle evidence", page.data)
        self.assertEqual(before, hashlib.sha256(self.db.read_bytes()).digest())
        self.assertFalse(self.cache.exists())

    def test_lifecycle_cutoff_and_cached_parity(self):
        install_interpretive_reader(app.app)
        urls = [self.url(v, d) for d in (self.early, self.late) for v in ("daily", "weekly")]
        fresh = [self.client.get(u) for u in urls]
        self.assertTrue(all(r.status_code == 200 for r in fresh))
        self.assertIn(b"opened as a candidate", fresh[0].data)
        self.assertNotIn(b"was confirmed", fresh[0].data)
        self.assertIn(b"was confirmed", fresh[2].data)
        install_verified_reader(app.app, self.cache)
        for u, expected in zip(urls, fresh):
            response = self.client.get(u)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data, expected.data)
        with patch.object(S, "replay", side_effect=AssertionError("unexpected replay")):
            for u, expected in zip(urls, fresh):
                self.assertEqual(self.client.get(u).data, expected.data)

    def test_fail_closed_on_invalid_presentation_or_evidence(self):
        install_interpretive_reader(app.app)
        app.app.extensions["story_presentation"] = (
            lambda f, v: "invalid", I.validate, I.VERSION)
        with self.assertLogs(app.app.logger, level="ERROR"):
            response = self.client.get(self.url())
        self.assertEqual(response.status_code, 409)
        self.assertIn(b"Story withheld", response.data)
        install_interpretive_reader(app.app)
        def bad_capture(c, symbol, day):
            facts = app.capture_story_on(c, symbol, day)
            facts["previous_sessions"] = "2099-01-01: invalid"
            return facts
        app.app.extensions["grounded_capture"] = (lambda: app.DB, bad_capture)
        with self.assertLogs(app.app.logger, level="ERROR"):
            self.assertEqual(self.client.get(self.url()).status_code, 409)

    def test_section_parser_handles_multiline_and_rejects_invalid(self):
        text = "Where the story stands\nFirst paragraph.\n\nSecond paragraph.\n\nWhat remains open\nUncertain.\n\nWhat to watch\nNext close."
        self.assertEqual(R.story_sections(text)[0][1], ["First paragraph.", "Second paragraph."])
        for invalid in ("", "Where the story stands\nOnly one section", text.replace("What to watch", "Other")):
            with self.assertRaises(ValueError):
                R.story_sections(invalid)

    def test_startup_opt_in_is_explicit(self):
        env = os.environ.copy()
        env.pop("BARANALYSIS_VERIFIED_STATE_CACHE", None)
        for flag, expected in (("", "False"), ("0", "False"), ("1", "True")):
            env["BARANALYSIS_INTERPRETIVE_STORY"] = flag
            result = subprocess.run(
                [sys.executable, "-B", "-c",
                 "import app; print('story_presentation' in app.app.extensions)"],
                cwd=Path(__file__).resolve().parent, env=env, text=True,
                capture_output=True, check=True)
            self.assertEqual(result.stdout.strip(), expected)

    def test_bad_requests_remain_rejected(self):
        install_interpretive_reader(app.app)
        page = self.client.get(self.url(cutoff=self.early)).get_data(as_text=True)
        self.assertIn("cutoff=" + self.early, page)
        self.assertEqual(self.client.get(self.url("other")).status_code, 400)
        self.assertEqual(self.client.get("/market-story?symbol=ABSENT").status_code, 404)
        self.assertEqual(self.client.get(self.url(cutoff="2099-01-01")).status_code, 404)


if __name__ == "__main__":
    unittest.main()
