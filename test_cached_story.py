"""Full reader parity tests on disposable synthetic databases."""
from contextlib import closing
import hashlib
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import app
import market_story_grounded as G
import milestone1 as M
import state_engine as S
import test_metrics_v2 as T
from market_story_cached import install_verified_reader


class CachedStory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "source.db"
        self.cache = Path(self.tmp.name) / "cache.sqlite"
        days = T.trading_days("2026-06-01", 26)
        rows = T.flat_rows(days[:24], dq=990)
        rows += [T.bar(days[24],100,100,100.5,90,91,3000,990),
                 T.bar(days[25],91,91,98,90.5,97,1000,990)]
        Path(T.make_db(rows)).replace(self.db)
        M.migrate_schema(self.db)
        self.day = days[-1]
        db_patch = patch.object(app, "DB", str(self.db))
        db_patch.start()
        self.addCleanup(db_patch.stop)
        ext = app.app.extensions["grounded_capture"]
        self.addCleanup(app.app.extensions.__setitem__, "grounded_capture", ext)
        self.client = app.app.test_client()

    def capture(self):
        with closing(sqlite3.connect(self.db.as_uri()+"?mode=ro", uri=True)) as c:
            c.row_factory = sqlite3.Row
            c.execute("BEGIN")
            facts = app.capture_story_on(c, "T", self.day)
            c.rollback()
            return facts

    def test_daily_weekly_reader_matches_and_warm_skips_replay(self):
        before = hashlib.sha256(self.db.read_bytes()).hexdigest()
        expected = self.capture()
        urls = [f"/market-story?symbol=T&cutoff={self.day}&view={v}"
                for v in ("daily", "weekly")]
        pages = [self.client.get(u) for u in urls]
        self.assertTrue(all(p.status_code == 200 for p in pages))
        install_verified_reader(app.app, self.cache)
        for u, page in zip(urls, pages):
            result = self.client.get(u)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.data, page.data)
        with patch.object(S, "replay", side_effect=AssertionError("unexpected replay")):
            for u, page in zip(urls, pages):
                self.assertEqual(self.client.get(u).data, page.data)
        for view in ("daily", "weekly"):
            self.assertEqual(G.render(expected, view), G.render(self.capture(), view))
        self.assertEqual(before, hashlib.sha256(self.db.read_bytes()).hexdigest())

    def test_correction_changes_reader_evidence(self):
        install_verified_reader(app.app, self.cache)
        url = f"/market-story?symbol=T&cutoff={self.day}"
        self.assertEqual(self.client.get(url).status_code, 200)
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("UPDATE bars SET close=96 WHERE symbol='T' AND date=?", (self.day,))
        cached = self.client.get(url)
        self.assertEqual(cached.status_code, 200)
        old = app.app.extensions["grounded_capture"]
        try:
            app.app.extensions["grounded_capture"] = (lambda: app.DB, app.capture_story_on)
            self.assertEqual(cached.data, self.client.get(url).data)
        finally:
            app.app.extensions["grounded_capture"] = old


if __name__ == "__main__":
    unittest.main()
