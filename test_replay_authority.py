"""Replay is the authority; persisted events are checked audit records."""
from contextlib import closing
import copy
import hashlib
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app
import state_engine as S
import test_metrics_v2 as T
from test_g24_availability_parity import PILOT

class ReplayAuthority(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.db=str(Path(self.tmp.name)/"working.sqlite");shutil.copy2(PILOT,self.db)
        digest=hashlib.sha256(PILOT.read_bytes()).hexdigest()
        self.addCleanup(lambda:self.assertEqual(hashlib.sha256(PILOT.read_bytes()).hexdigest(),digest))
        patcher=patch.object(app,"DB",self.db);patcher.start();self.addCleanup(patcher.stop)
        app.init_db();app.migrate_report_schema(self.db)
        self.days=T.trading_days("2026-06-01",26)
        rows=T.flat_rows(self.days[:24],dq=990)
        rows.append(T.bar(self.days[24],100,100,100.5,90,91,3000,990))
        rows.append(T.bar(self.days[25],91,91,98,90.5,97,1000,990))
        with closing(sqlite3.connect(self.db)) as c, c:
            c.executemany("INSERT INTO bars(symbol,date,prev_close,open,high,low,close,volume,deliv_qty,deliv_pct,series,delivery_status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",[(*r,"EQ","ok") for r in rows])
        self.day=self.days[25]
    def replay(self):
        return S.replay(self.db,"T",self.day,primary_scope="EQ")[1]
    def inspect(self):
        with closing(sqlite3.connect(self.db)) as c, c:
            tables={x[0] for x in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            return {t:c.execute("SELECT * FROM "+t+" ORDER BY rowid").fetchall() for t in ("state_event_runs","state_event_membership","state_event_revisions","state_event_log") if t in tables}
    def test_supplied_empty_or_modified_events_cannot_retract_replay_events(self):
        events=self.replay();self.assertGreaterEqual(len(events),2)
        S.persist_event_run(self.db,"T",self.day,events)
        before=self.inspect()
        for bad in ([],events[:-1], [{**events[0],"level":events[0]["level"]+1},*events[1:]]):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(RuntimeError,"replay"):
                    S.persist_event_run(self.db,"T",self.day,bad)
                self.assertEqual(before,self.inspect())
    def test_real_correction_retracts_only_when_current_replay_agrees(self):
        events=self.replay();S.persist_event_run(self.db,"T",self.day,events)
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("UPDATE bars SET close=100 WHERE symbol='T' AND date=?",(self.days[24],))
        corrected=self.replay();self.assertNotEqual(events,corrected)
        result=S.persist_event_run(self.db,"T",self.day,corrected)
        self.assertGreater(result["retracted"],0)
        with closing(sqlite3.connect(self.db)) as c, c:
            self.assertEqual(c.execute("SELECT count(*) FROM state_events_valid WHERE symbol='T'").fetchone()[0],len(corrected))
    def test_matching_run_and_reconciled_correction_use_replay_for_story(self):
        events=self.replay();S.persist_event_run(self.db,"T",self.day,events)
        original=app.capture_story("T",self.day)
        self.assertEqual(len(original["story_evidence"]["lifecycle_events"]),len(events))
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("UPDATE bars SET close=100 WHERE symbol='T' AND date=?",(self.days[24],))
        with self.assertRaisesRegex(RuntimeError,"persisted"):
            app.capture_story("T",self.day)
        corrected=self.replay();S.persist_event_run(self.db,"T",self.day,corrected)
        current=app.capture_story("T",self.day)
        self.assertEqual(len(current["story_evidence"]["lifecycle_events"]),len(corrected))

    def test_correction_reversal_reactivates_replayed_events(self):
        original=self.replay();S.persist_event_run(self.db,"T",self.day,original)
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("UPDATE bars SET close=100 WHERE symbol='T' AND date=?",(self.days[24],))
        changed=self.replay();S.persist_event_run(self.db,"T",self.day,changed)
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("UPDATE bars SET close=91 WHERE symbol='T' AND date=?",(self.days[24],))
        restored=self.replay();self.assertEqual(original,restored)
        result=S.persist_event_run(self.db,"T",self.day,restored)
        self.assertEqual(result["event_run"],"active")
        with closing(sqlite3.connect(self.db)) as c, c:
            self.assertEqual(c.execute("SELECT count(*) FROM state_events_valid WHERE symbol='T'").fetchone()[0],len(restored))
        self.assertEqual(len(app.capture_story("T",self.day)["story_evidence"]["lifecycle_events"]),len(restored))

    def test_existing_conflict_fails_closed_without_mutation_or_provider(self):
        events=self.replay();S.persist_event_run(self.db,"T",self.day,events)
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("DELETE FROM state_event_membership WHERE rowid=(SELECT rowid FROM state_event_membership LIMIT 1)")
        before=self.inspect()
        with patch.object(app,"call_groq") as provider:
            r=app.app.test_client().get("/",query_string={"symbol":"T","date":self.day,"regen":"1"})
        self.assertIn("persisted",r.get_data(as_text=True).lower())
        provider.assert_not_called();self.assertEqual(before,self.inspect())
    def test_existing_corrupt_membership_cannot_be_silently_accepted_as_unchanged(self):
        events=self.replay();S.persist_event_run(self.db,"T",self.day,events)
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("DELETE FROM state_event_membership WHERE rowid=(SELECT rowid FROM state_event_membership LIMIT 1)")
        before=self.inspect()
        with self.assertRaisesRegex(RuntimeError,"persisted"):
            S.persist_event_run(self.db,"T",self.day,events)
        self.assertEqual(before,self.inspect())
    def test_wrong_symbol_and_duplicate_events_are_rejected(self):
        events=self.replay()
        for bad in ([{**events[0],"symbol":"OTHER"},*events[1:]],events+[events[0]]):
            with self.assertRaisesRegex(RuntimeError,"replay"):
                S.persist_event_run(self.db,"T",self.day,bad)
        self.assertEqual(self.inspect(),{})
    def test_events_from_obsolete_bar_snapshot_are_rejected(self):
        old=self.replay()
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("UPDATE bars SET close=100 WHERE symbol='T' AND date=?",(self.days[24],))
        before=self.inspect()
        with self.assertRaisesRegex(RuntimeError,"replay"):
            S.persist_event_run(self.db,"T",self.day,old)
        self.assertEqual(before,self.inspect())
    def test_a_later_asof_persisted_run_is_not_compared_to_earlier_story(self):
        events=self.replay();S.persist_event_run(self.db,"T",self.day,events)
        before=self.inspect()
        facts=app.capture_story("T",self.days[24])
        self.assertEqual(facts["date"],self.days[24]);self.assertEqual(before,self.inspect())
    def test_different_rules_run_is_not_mistaken_for_a_comparable_run(self):
        events=self.replay();S.persist_event_run(self.db,"T",self.day,events)
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("UPDATE state_event_runs SET rules_version='older' WHERE symbol='T'")
            c.execute("DELETE FROM state_event_membership WHERE symbol='T'")
        before=self.inspect()
        self.assertEqual(app.capture_story("T",self.day)["date"],self.day)
        self.assertEqual(before,self.inspect())
    def test_missing_event_log_row_fails_closed(self):
        events=self.replay();S.persist_event_run(self.db,"T",self.day,events)
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("DELETE FROM state_event_log WHERE rowid=(SELECT rowid FROM state_event_log LIMIT 1)")
        before=self.inspect()
        with self.assertRaisesRegex(RuntimeError,"persisted"):
            app.capture_story("T",self.day)
        self.assertEqual(before,self.inspect())
    def test_owned_persistence_blocks_competing_write_during_replay(self):
        events=self.replay();real_replay=S.replay;attempted=[]
        def guarded_replay(db, symbol, as_of, primary_scope=None):
            with closing(sqlite3.connect(self.db, timeout=0.05)) as other, other:
                with self.assertRaises(sqlite3.OperationalError):
                    other.execute("UPDATE bars SET close=100 WHERE symbol='T' AND date=?",(self.days[24],))
            attempted.append(True)
            return real_replay(db,symbol,as_of,primary_scope=primary_scope)
        with patch.object(S,"replay",side_effect=guarded_replay):
            S.persist_event_run(self.db,"T",self.day,events)
        self.assertEqual(attempted,[True])
        self.assertEqual(len(self.replay()),len(events))
    def test_borrowed_write_connection_is_not_silently_committed(self):
        events=self.replay()
        with closing(sqlite3.connect(self.db,isolation_level=None)) as c, c:
            with self.assertRaisesRegex(RuntimeError,"transaction"):
                S.persist_event_run(c,"T",self.day,events)
            c.execute("BEGIN IMMEDIATE")
            S.persist_event_run(c,"T",self.day,events)
            self.assertTrue(c.in_transaction)
            c.rollback()
        self.assertEqual(self.inspect(),{})

if __name__=="__main__":unittest.main()
