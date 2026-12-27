"""G2.8 HTTP evidence parity; disposable DBs and mocked model only."""
from contextlib import closing
import copy
import hashlib
import json
import re
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app
from g3_test_provider import reply
import state_engine as S
import metrics_v2 as M
import milestone1 as G
import test_metrics_v2 as T
from test_g24_availability_parity import L, R, S as OLD_STATE, PILOT
def expected_fields(layer):
    """Test-only mapping from Gate 1 evidence; not app implementation or imported projection."""
    a = layer["availability"]
    d,w = layer["metrics"]["daily"],layer["metrics"]["weekly"]
    prefix = "wtd_" if a["week_in_progress"] else "week_"
    def val(source,key,allowed=True):
        return source.get(key) if allowed else None
    return {
        "date":d["date"], "special_session":a["special_session"],
        "close":d["close"], "prev_close":val(d,"return_reference_close",a["close_comparison_available"]),
        "open":d["open"], "high":d["high"], "low":d["low"],
        "result_pct":val(d,"close_to_close_pct",a["close_comparison_available"]),
        "gap_pct":val(d,"gap_pct",a["gap_and_intraday_available"]),
        "open_to_close_pct":val(d,"open_to_close_pct",a["gap_and_intraday_available"]),
        "close_loc_pct":val(d,"close_location_pct",a["close_location_available"]),
        "spread_ratio":val(d,"spread_ratio",a["baseline_reliable"]),
        "volume_ratio":val(d,"volume_ratio",a["baseline_reliable"]),
        "delivery_qty_ratio":val(d,"dly_qty_ratio",a["delivery_baseline_reliable"]),
        "delivery_pct":layer["delivery_observation_pct"],
        "delivery_pct_median_20":val(d,"dly_pct_median_20",a["delivery_baseline_reliable"]),
        "sessions_in_baseline":a["baseline_n"],
        "baseline_start":val(d,"baseline_start",a["baseline_reliable"]),
        "baseline_end":val(d,"baseline_end",a["baseline_reliable"]),
        "wk_status":a["week_status"],
        "wk_baseline_weeks_used":w.get("prior_weeks_used"),
        "wk_sessions":w.get(prefix+"sessions"),
        "wk_close":val(w,prefix+"close",a["weekly_candle_available"]),
        "wk_high":val(w,prefix+"high",a["weekly_candle_available"]),
        "wk_low":val(w,prefix+"low",a["weekly_candle_available"]),
        **{app_key:val(w,prefix+metric,a["weekly_comparison_reliable"])
           for app_key,metric in (("wk_range_ratio","range_ratio"),("wk_volume_ratio","volume_ratio"),
                                  ("wk_delivery_qty_ratio","dly_qty_ratio"))},
    }

class StoryEvidenceHTTP(unittest.TestCase):
    def setUp(self):
        env=patch.dict('os.environ',{'GROQ_API_KEY':'mock-only'});env.start();self.addCleanup(env.stop)
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=str(Path(self.tmp.name)/'work.sqlite')
        shutil.copy2(PILOT,self.db)
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, date TEXT, created TEXT, text TEXT)")
        app.migrate_report_schema(self.db)
        self.source_hash=hashlib.sha256(PILOT.read_bytes()).hexdigest()
        self.addCleanup(lambda:self.assertEqual(hashlib.sha256(PILOT.read_bytes()).hexdigest(),self.source_hash))
        self.db_patch=patch.object(app,'DB',self.db)
        self.db_patch.start(); self.addCleanup(self.db_patch.stop)
        self.client=app.app.test_client()

    def expected(self,symbol,day,view):
        # Frozen reader and provider are independent of the app's evidence projection.
        with patch.object(R,'G',L),patch.object(R,'S',OLD_STATE):
            reader=R.story(self.db,symbol,day,view)
        layer=L.story_layer1(self.db,symbol,day)
        _,events=OLD_STATE.replay(self.db,symbol,day,primary_scope='EQ')
        # The Gate 1 reader has no history payload: this is an explicitly new
        # reference contract, checked against the isolated EQ classified rows.
        frame=L.M.load_bars(symbol,day,self.db,primary_scope='EQ')
        dates=[r.date for r in frame.itertuples() if r.date<day and r.session_type=='normal'][-3:][::-1]
        evidence = {'availability':layer['availability'],'daily_gate':layer['daily_gate'],
                'weekly_gate':layer['weekly_gate'],
                'lifecycle_events':[{k:e[k] for k in ('candidate_id','event_date','status','level','evidence','payload') } | {'rules_version':'3g'} for e in events],
                'historical_session_references':dates,'metrics':expected_fields(layer)}
        return json.loads(json.dumps(evidence,allow_nan=False)),reader

    def request(self,symbol,day,view):
        with patch.object(app,'call_groq',return_value=reply('TEST ONLY')) as model, \
             patch.object(app.requests,'post',side_effect=AssertionError('network forbidden')):
            if view=='daily':
                response=self.client.get('/',query_string={'symbol':symbol,'date':day,'regen':'1'})
            else:
                week=app.week_start_of(day)
                response=self.client.get('/weekly',query_string={'symbol':symbol,'week':week})
                rejected=self.client.post('/weekly/generate',data={'symbol':symbol,'week':week,'mode':'regenerate'},follow_redirects=True)
                self.assertEqual(rejected.status_code,200)
                self.assertIn('this week is not complete',rejected.get_data(as_text=True))
            self.assertEqual(response.status_code,200)
            html=response.get_data(as_text=True)
            match=re.search(r'<script type="application/json" id="story-evidence">(.*?)</script>',html,re.S)
            self.assertIsNotNone(match,html)
            evidence=json.loads(match.group(1))
            prompt=model.call_args.args[1] if model.called else None
            if prompt is not None:
                line=next(line for line in prompt.splitlines() if line.startswith('story_evidence: '))
                self.assertEqual(json.loads(line.removeprefix('story_evidence: ')),evidence)
                if view == 'daily':
                    previous=next(line for line in prompt.splitlines() if line.startswith('previous_sessions: '))
                    self.assertEqual(re.findall(r'\b\d{4}-\d{2}-\d{2}\b',previous), evidence['historical_session_references'])
            return evidence,prompt,model.call_count

    def test_five_decisive_cases(self):
        for day,view,expected_calls in [('2026-11-16','daily',1),('2026-12-02','daily',1),
                                        ('2026-12-03','daily',1),('2026-11-08','daily',0),('2026-11-08','weekly',0)]:
            with self.subTest(day=day,view=view):
                expected,reader=self.expected('DIACABS',day,view)
                actual,prompt,calls=self.request('DIACABS',day,view)
                self.assertEqual(actual,expected)
                self.assertEqual(calls,expected_calls)
                if day in ('2026-11-16','2026-12-02'):
                    self.assertFalse(actual['availability']['baseline_reliable'])
                    self.assertIsNone(actual['metrics']['spread_ratio'])
                    self.assertIsNone(actual['metrics']['volume_ratio'])
                if view=='weekly': self.assertEqual(reader['status'],'UNAVAILABLE')
                if day=='2026-11-08': self.assertTrue(actual['availability']['special_session'])

    def test_completed_week_provider_receives_gated_evidence(self):
        with patch.object(app,'call_groq',return_value=reply('TEST WEEKLY')) as provider, \
             patch.object(app.requests,'post',side_effect=AssertionError('network forbidden')):
            r=self.client.post('/weekly/generate',data={'symbol':'DIACABS','week':'2026-11-23','mode':'regenerate'},follow_redirects=True)
        self.assertEqual(r.status_code,200)
        provider.assert_called_once()
        prompt=provider.call_args.args[1]
        line=next(x for x in prompt.splitlines() if x.startswith('story_evidence: '))
        evidence=json.loads(line.removeprefix('story_evidence: '))
        expected,_=self.expected('DIACABS','2026-11-27','weekly')
        self.assertEqual(evidence,expected)
        self.assertEqual(evidence['availability']['week_status'],'complete')
        self.assertFalse(evidence['availability']['weekly_comparison_reliable'])
        self.assertIsNone(evidence['metrics']['wk_volume_ratio'])

    def test_close_negative_control_and_prior_invariance(self):
        before,prompt,_=self.request('DIACABS','2026-12-03','daily')
        ref_before,_=self.expected('DIACABS','2026-12-03','daily')
        with closing(sqlite3.connect(self.db)) as c, c:
            prior=c.execute("SELECT * FROM bars WHERE symbol='DIACABS' AND date<'2026-12-03' ORDER BY date").fetchall()
            c.execute("UPDATE bars SET close=356.72 WHERE symbol='DIACABS' AND date='2026-12-03'")
            self.assertEqual(prior,c.execute("SELECT * FROM bars WHERE symbol='DIACABS' AND date<'2026-12-03' ORDER BY date").fetchall())
        after,changed_prompt,_=self.request('DIACABS','2026-12-03','daily')
        ref_after,_=self.expected('DIACABS','2026-12-03','daily')
        self.assertEqual(before,ref_before); self.assertEqual(after,ref_after)
        for k in ('close','result_pct','close_loc_pct','open_to_close_pct'):
            self.assertNotEqual(before['metrics'][k],after['metrics'][k],k)
        self.assertEqual(after['metrics']['close'],356.72)
        for k in ('spread_ratio','volume_ratio','delivery_qty_ratio','delivery_pct_median_20','sessions_in_baseline','gap_pct'):
            self.assertEqual(before['metrics'][k],after['metrics'][k],k)
        self.assertEqual(before['historical_session_references'],after['historical_session_references'])
        self.assertNotEqual(prompt,changed_prompt)

    def test_price_gate_denial_never_leaks_raw_ratios(self):
        raw=M.compute_equity('DIACABS','2026-12-03',self.db)['daily']
        self.assertIsNotNone(raw['volume_ratio'])
        original=G.gate_story_daily
        def denied(db,symbol,day):
            gate=copy.deepcopy(original(db,symbol,day))
            if day=='2026-12-03':
                gate['price_volume']['allowed']=False
                gate['price_volume']['reasons']=['synthetic price gate denied']
            return gate
        with patch.object(G,'gate_story_daily',side_effect=denied):
            evidence,prompt,calls=self.request('DIACABS','2026-12-03','daily')
        self.assertEqual(calls,1)
        self.assertFalse(evidence['availability']['baseline_reliable'])
        self.assertIn('synthetic price gate denied',evidence['daily_gate']['price_volume']['reasons'])
        self.assertIsNone(evidence['metrics']['spread_ratio'])
        self.assertIsNone(evidence['metrics']['volume_ratio'])
        self.assertNotIn(str(raw['volume_ratio']),prompt)
        self.assertTrue(evidence['availability']['delivery_available'])

    def test_replay_failure_blocks_narrative(self):
        with patch.object(S,'replay',side_effect=RuntimeError('replay unavailable')), \
             patch.object(app,'call_groq',return_value=reply('must not run')) as provider:
            response=self.client.get('/',query_string={'symbol':'DIACABS','date':'2026-12-03','regen':'1'})
        self.assertEqual(response.status_code,200)
        self.assertIn('replay unavailable',response.get_data(as_text=True))
        self.assertNotIn('id="story-evidence"',response.get_data(as_text=True))
        provider.assert_not_called()

    def test_synthetic_nonempty_replay_reaches_route_with_level(self):
        days=T.trading_days('2026-06-01',26)
        rows=T.flat_rows(days[:24],dq=990)
        rows.append(T.bar(days[24],100,100,100.5,90,91,3000,990))
        rows.append(T.bar(days[25],91,91,98,90.5,97,1000,990))
        with closing(sqlite3.connect(self.db)) as c, c:
            c.executemany("INSERT INTO bars(symbol,date,prev_close,open,high,low,close,volume,deliv_qty,deliv_pct,series,delivery_status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", [(*row,'EQ','ok') for row in rows])
        actual,prompt,calls=self.request('T',days[25],'daily')
        expected,reader=self.expected('T',days[25],'daily')
        self.assertEqual(actual,expected)
        self.assertEqual(calls,1)
        self.assertGreaterEqual(len(actual['lifecycle_events']),2)
        self.assertEqual([e['status'] for e in actual['lifecycle_events'][:2]],['CANDIDATE','CONFIRMED'])
        self.assertEqual(actual['lifecycle_events'][0]['level'],90)
        self.assertEqual([{'date':e['event_date'],'status':e['status'],'candidate_id':e['candidate_id']} for e in actual['lifecycle_events']],reader['lifecycle_events'])

if __name__=='__main__': unittest.main()
