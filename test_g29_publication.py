"""G2.9 isolated report freshness and shared-snapshot checks."""
from contextlib import closing
import copy
import hashlib
import io
import json
import shutil
import sqlite3
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
import unittest
from pathlib import Path
from unittest.mock import patch

import app
from g3_test_provider import reply, text as mock_text
import metrics_v2 as M
import milestone1 as G
import state_engine as S
import test_milestone1 as F
import test_metrics_v2 as T
from test_g24_availability_parity import PILOT

class Publication(unittest.TestCase):
    def setUp(self):
        env=patch.dict('os.environ',{'GROQ_API_KEY':'mock-only'});env.start();self.addCleanup(env.stop)
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.db=str(Path(self.tmp.name)/'work.sqlite');shutil.copy2(PILOT,self.db)
        source=hashlib.sha256(PILOT.read_bytes()).hexdigest()
        self.addCleanup(lambda:self.assertEqual(hashlib.sha256(PILOT.read_bytes()).hexdigest(),source))
        p=patch.object(app,'DB',self.db);p.start();self.addCleanup(p.stop)
        app.init_db()
        app.migrate_report_schema(self.db)
        self.client=app.app.test_client()
    def report(self,regen=False):
        return self.client.get('/',query_string={'symbol':'DIACABS','date':'2026-12-03',**({'regen':'1'} if regen else {})})
    def rows(self):
        with closing(sqlite3.connect(self.db)) as c, c:
            c.row_factory=sqlite3.Row
            return [dict(r) for r in c.execute("SELECT * FROM reports WHERE symbol='DIACABS' AND date='2026-12-03' ORDER BY id")]
    def change(self):
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("UPDATE bars SET close=345.70 WHERE symbol='DIACABS' AND date='2026-12-02'")
    def test_existing_schema_is_not_migrated_by_page_initialization(self):
        other=str(Path(self.tmp.name)/'legacy.sqlite');shutil.copy2(PILOT,other)
        with closing(sqlite3.connect(other)) as c, c:
            c.execute('CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY AUTOINCREMENT,symbol TEXT,date TEXT,created TEXT,text TEXT)')
            before=c.execute('PRAGMA table_info(reports)').fetchall()
        with patch.object(app,'DB',other):
            app.init_db()
            with self.assertRaisesRegex(RuntimeError,'report schema migration required'):
                app.snapshot_inputs('DIACABS','2026-12-03','2026-12-03')
        with closing(sqlite3.connect(other)) as c, c:
            self.assertEqual(before,c.execute('PRAGMA table_info(reports)').fetchall())
        app.migrate_report_schema(other)
        app.migrate_report_schema(other)  # explicitly idempotent
        with closing(sqlite3.connect(other)) as c, c:
            app.require_report_schema(c)

    def test_stale_report_and_append_only_regeneration(self):
        with patch.object(app,'call_groq',side_effect=[reply('first story'),reply('second story')]) as provider:
            r=self.report(True);self.assertIn('first story',r.get_data(as_text=True))
            one=self.rows();self.assertEqual(len(one),1)
            for key in ('evidence_hash','evidence_schema_version','prompt_version','prompt_hash','created'):
                self.assertTrue(one[0][key],key)
            self.assertTrue(one[0]['created'].endswith('Z'))
            actual_prompt=provider.call_args.args[1];system=provider.call_args.args[0]
            self.assertEqual(one[0]['prompt_hash'],app.prompt_hash(system,actual_prompt))
            self.assertEqual(one[0]['evidence_hash'],app.evidence_hash(app.capture_story('DIACABS','2026-12-03')))
            self.change()
            stale=self.report();self.assertIn('STALE',stale.get_data(as_text=True));self.assertIn('first story',stale.get_data(as_text=True))
            self.assertEqual(provider.call_count,1)
            r=self.report(True);self.assertIn('second story',r.get_data(as_text=True))
        two=self.rows();self.assertEqual(len(two),2);self.assertEqual(two[0],one[0]);self.assertNotEqual(two[0]['evidence_hash'],two[1]['evidence_hash'])
        self.assertIn('second story',self.report().get_data(as_text=True))
        self.assertNotIn('STALE',self.report().get_data(as_text=True))
    def test_weekly_cache_rechecks_evidence_and_keeps_old_report(self):
        with patch.object(app,'call_groq',side_effect=[reply('week one'),reply('week two')]) as provider:
            r=self.client.post('/weekly/generate',data={'symbol':'DIACABS','week':'2026-11-23','mode':'regenerate'},follow_redirects=True)
            self.assertIn('week one',r.get_data(as_text=True))
            with closing(sqlite3.connect(self.db)) as c, c:
                c.execute("UPDATE bars SET close=360.95 WHERE symbol='DIACABS' AND date='2026-11-27'")
            r=self.client.get('/weekly',query_string={'symbol':'DIACABS','week':'2026-11-23'})
            self.assertIn('STALE',r.get_data(as_text=True));self.assertIn('week one',r.get_data(as_text=True))
            r=self.client.post('/weekly/generate',data={'symbol':'DIACABS','week':'2026-11-23','mode':'regenerate'},follow_redirects=True)
            self.assertIn('week two',r.get_data(as_text=True));self.assertEqual(provider.call_count,2)
        with closing(sqlite3.connect(self.db)) as c, c:
            rows=c.execute("SELECT text,evidence_hash FROM reports WHERE symbol='DIACABS' AND date='WEEK:2026-11-23' ORDER BY id").fetchall()
        self.assertEqual([r[0] for r in rows],[mock_text('week one'),mock_text('week two')]);self.assertNotEqual(rows[0][1],rows[1][1])

    def test_evidence_and_prompt_identities_are_distinct(self):
        facts=app.capture_story('DIACABS','2026-12-03')
        evidence=app.evidence_hash(facts)
        p1=app.build_prompt('DIACABS',facts,[],app.PROMPT_KEYS)
        p2=app.build_prompt('DIACABS',facts,['different opening'],app.PROMPT_KEYS)
        self.assertEqual(evidence,app.evidence_hash(facts))
        self.assertNotEqual(app.prompt_hash(app.SYSTEM,p1),app.prompt_hash(app.SYSTEM,p2))
        self.assertNotEqual(app.prompt_hash(app.SYSTEM,p1),app.prompt_hash(app.SYSTEM+' changed',p1))

    def test_unhashed_legacy_is_unverified(self):
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("INSERT INTO reports(symbol,date,created,text) VALUES('DIACABS','2026-12-03','legacy','old story')")
        html=self.report().get_data(as_text=True)
        self.assertIn('EVIDENCE_NOT_VERIFIED',html);self.assertIn('old story',html)
    def test_writer_during_provider_marks_generation_race(self):
        def provider(system,prompt):
            self.change();return reply('before correction story')
        with patch.object(app,'call_groq',side_effect=provider):
            html=self.report(True).get_data(as_text=True)
        row=self.rows()[0]
        self.assertEqual(row['generation_input_changed'],1)
        self.assertIn('GENERATION_INPUT_CHANGED',html)
        self.assertIn('GENERATION_INPUT_CHANGED',self.report().get_data(as_text=True))
    def test_shared_snapshot_during_wal_writer(self):
        with closing(sqlite3.connect(self.db)) as c, c:
            self.assertEqual(c.execute('PRAGMA journal_mode=WAL').fetchone()[0].lower(),'wal')
        before=app.capture_story('DIACABS','2026-12-03')
        original=app.compute; fired=[]
        writer = ThreadPoolExecutor(max_workers=1)
        self.addCleanup(writer.shutdown, wait=True)
        def interrupt(symbol,day,db=None):
            result=original(symbol,day,db=db)
            if db is not None and not fired:
                fired.append(True); writer.submit(self.change).result(timeout=15)
            return result
        with patch.object(app,'compute',side_effect=interrupt):
            observed=app.capture_story('DIACABS','2026-12-03')
        after=app.capture_story('DIACABS','2026-12-03')
        self.assertEqual(fired,[True]);self.assertEqual(observed,before);self.assertNotEqual(after,before)
        self.assertEqual(after['close'],before['close'])
        self.assertNotEqual(after['result_pct'],before['result_pct'])
        for key in ('availability','daily_gate','weekly_gate','historical_session_references','lifecycle_events','metrics'):
            self.assertEqual(observed['story_evidence'][key],before['story_evidence'][key],key)
    def test_one_connection_is_used_for_complete_evidence(self):
        with closing(sqlite3.connect(self.db)) as c, c:
            self.assertEqual(c.execute('PRAGMA journal_mode').fetchone()[0].lower(),'delete')
        real_connect=sqlite3.connect
        with patch('sqlite3.connect', wraps=real_connect) as connect:
            evidence=app.capture_story('DIACABS','2026-12-03')
        self.assertEqual(connect.call_count,1)
        self.assertEqual(evidence['story_evidence']['availability']['baseline_n'],20)

    def test_snapshot_keeps_lifecycle_consistent_during_writer(self):
        days=T.trading_days('2026-06-01',26)
        rows=T.flat_rows(days[:24],dq=990)
        rows.append(T.bar(days[24],100,100,100.5,90,91,3000,990))
        rows.append(T.bar(days[25],91,91,98,90.5,97,1000,990))
        with closing(sqlite3.connect(self.db)) as c, c:
            c.executemany("INSERT INTO bars(symbol,date,prev_close,open,high,low,close,volume,deliv_qty,deliv_pct,series,delivery_status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",[(*r,'EQ','ok') for r in rows])
            c.commit()
            self.assertEqual(c.execute('PRAGMA journal_mode=WAL').fetchone()[0].lower(),'wal')
        before=app.capture_story('T',days[25])
        self.assertGreaterEqual(len(before['story_evidence']['lifecycle_events']),2)
        def write_candidate():
            with closing(sqlite3.connect(self.db)) as c, c:
                c.execute("UPDATE bars SET close=100 WHERE symbol='T' AND date=?",(days[24],))
        writer=ThreadPoolExecutor(max_workers=1);self.addCleanup(writer.shutdown,wait=True)
        original=app.compute;fired=[]
        def interrupt(symbol,day,db=None):
            result=original(symbol,day,db=db)
            if not fired:
                fired.append(True);writer.submit(write_candidate).result(timeout=15)
            return result
        with patch.object(app,'compute',side_effect=interrupt):
            observed=app.capture_story('T',days[25])
        after=app.capture_story('T',days[25])
        self.assertEqual(observed,before)
        self.assertNotEqual(after['story_evidence']['lifecycle_events'],before['story_evidence']['lifecycle_events'])
        self.assertNotEqual(after['story_evidence'],before['story_evidence'])

    def test_weekly_cutoff_change_before_snapshot_fails_closed(self):
        real=app.weeks_for; fired=[]
        def interleaved(symbol):
            result=real(symbol)
            if not fired:
                fired.append(True)
                with closing(sqlite3.connect(self.db)) as c, c:
                    c.execute("INSERT INTO bars(symbol,date,prev_close,open,high,low,close,volume,deliv_qty,deliv_pct,series,delivery_status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",('DIACABS','2026-12-04',364,364,365,363,364,1000,500,50,'EQ','ok'))
            return result
        with patch.object(app,'weeks_for',side_effect=interleaved), patch.object(app,'call_groq') as provider:
            r=self.client.get('/weekly',query_string={'symbol':'DIACABS','week':'2026-11-30'})
        self.assertIn('weekly cutoff changed during selection; reload',r.get_data(as_text=True))
        self.assertNotIn('id="story-evidence"',r.get_data(as_text=True))
        provider.assert_not_called()

    def test_ingestion_visibility_is_atomic_in_wal(self):
        G.migrate_schema(self.db)
        with closing(sqlite3.connect(self.db)) as c, c:
            self.assertEqual(c.execute('PRAGMA journal_mode=WAL').fetchone()[0].lower(),'wal')
        file=F.write_src(str(Path(self.tmp.name)/'atomic.csv'),[F.src_row('DIACABS','BE','04-Dec-2026',350,dq='-',dp='-')])
        started, release=threading.Event(), threading.Event()
        refresh=G._refresh_interruptions
        def paused(connection,symbol):
            started.set()
            if not release.wait(15): raise TimeoutError('reader did not release writer')
            return refresh(connection,symbol)
        pool=ThreadPoolExecutor(max_workers=1);self.addCleanup(pool.shutdown,wait=True)
        with patch.object(G,'_refresh_interruptions',side_effect=paused):
            future=pool.submit(G.ingest_file,self.db,file,'atomic-ok',primary_scope='EQ')
            try:
                self.assertTrue(started.wait(15))
                with closing(sqlite3.connect(self.db)) as c, c:
                    self.assertEqual(c.execute("SELECT count(*) FROM non_eq_observations WHERE run_id='atomic-ok'").fetchone()[0],0)
                    self.assertEqual(c.execute("SELECT count(*) FROM ingest_runs WHERE run_id='atomic-ok'").fetchone()[0],0)
                    self.assertEqual(c.execute("SELECT count(*) FROM series_interruptions WHERE source_run_id='atomic-ok'").fetchone()[0],0)
            finally: release.set()
            future.result(timeout=15)
        with closing(sqlite3.connect(self.db)) as c, c:
            self.assertEqual(c.execute("SELECT count(*) FROM non_eq_observations WHERE run_id='atomic-ok'").fetchone()[0],1)
            self.assertEqual(c.execute("SELECT count(*) FROM ingest_runs WHERE run_id='atomic-ok'").fetchone()[0],1)
            self.assertEqual(c.execute("SELECT count(*) FROM series_interruptions WHERE source_run_id='atomic-ok'").fetchone()[0],1)

    def test_legacy_weekly_cache_lookup_cannot_bypass_freshness(self):
        with self.assertRaisesRegex(RuntimeError,'unverified cache lookup disabled'):
            app.cached_week_text('DIACABS','2026-11-23')

    def test_legacy_app_importer_cannot_bypass_atomic_ingestion(self):
        with closing(sqlite3.connect(self.db)) as c, c:
            before=c.execute('SELECT * FROM bars ORDER BY symbol,date').fetchall()
        with self.assertRaisesRegex(RuntimeError,'Legacy app ingestion is disabled'):
            app.ingest(io.StringIO('SYMBOL,SERIES\nDIACABS,EQ\n'))
        with closing(sqlite3.connect(self.db)) as c, c:
            after=c.execute('SELECT * FROM bars ORDER BY symbol,date').fetchall()
        self.assertEqual(before,after)

    def test_borrowed_ingest_requires_caller_transaction(self):
        G.migrate_schema(self.db)
        file=F.write_src(str(Path(self.tmp.name)/'borrowed.csv'),[F.src_row('DIACABS','BE','04-Dec-2026',350,dq='-',dp='-')])
        with closing(sqlite3.connect(self.db,isolation_level=None)) as c, c:
            with self.assertRaisesRegex(RuntimeError,'active transaction'):
                G.ingest_file(c,file,'borrowed',primary_scope='EQ')
            c.execute('BEGIN')
            G.ingest_file(c,file,'borrowed',primary_scope='EQ')
            self.assertTrue(c.in_transaction)
            c.rollback()
            self.assertEqual(c.execute("SELECT count(*) FROM ingest_runs WHERE run_id='borrowed'").fetchone()[0],0)

    def test_ingest_failure_rolls_back_bars_evidence_and_interruptions(self):
        G.migrate_schema(self.db)
        file=F.write_src(str(Path(self.tmp.name)/'be.csv'),[F.src_row('DIACABS','BE','04-Dec-2026',350,dq='-',dp='-')])
        with closing(sqlite3.connect(self.db)) as c, c:
            tables=('bars','non_eq_observations','ingest_runs','series_interruptions','same_day_alternates','series_transitions')
            before={t:c.execute(f'SELECT * FROM {t}').fetchall() for t in tables}
        with patch.object(G,'_refresh_interruptions',side_effect=RuntimeError('injected')):
            with self.assertRaisesRegex(RuntimeError,'injected'):G.ingest_file(self.db,file,'atomic-fail',primary_scope='EQ')
        with closing(sqlite3.connect(self.db)) as c, c:
            after={t:c.execute(f'SELECT * FROM {t}').fetchall() for t in tables}
        self.assertEqual(before,after)

if __name__=='__main__':unittest.main()
