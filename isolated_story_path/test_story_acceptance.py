"""Isolated DIACABS story mechanism; synthetic time is never historical proof."""
import copy
import csv
import datetime as dt
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'repo_snapshot'/'src'))
sys.path.insert(0,str(Path(__file__).resolve().parent))
import knowledge_journal as J
import milestone1 as L
import pilot_story_reader as R
import state_engine as S
import test_calibration as C
import test_milestone1 as F

SOURCES = ROOT/'DIACABS_EQ_Pilot_20261203'/'source'
PILOT = ROOT/'DIACABS_EQ_Pilot_20261203'/'diacabs_eq_pilot.sqlite'


def story_prose(story):
    return ' '.join(story.get(k,'') for k in ('where','open_question','watch'))


def altered_close(raw):
    reader = csv.reader(io.StringIO(raw.decode('utf-8-sig'),newline=''))
    rows = list(reader)
    header = [h.strip() for h in rows[0]]
    for key in ('LAST_PRICE','CLOSE_PRICE'):
        rows[1][header.index(key)] = '360.00'
    out = io.StringIO(newline='')
    csv.writer(out).writerows(rows)
    return out.getvalue().encode('utf-8-sig')


class StoryAcceptance(unittest.TestCase):
    def test_eight_prior_sessions_has_contract_reason_and_no_ratio(self):
        result = R.story(str(PILOT),'DIACABS','2026-11-16','daily')
        a = result['availability']
        self.assertEqual(a['baseline_n'],8)
        self.assertEqual(a['baseline_window'],20)
        self.assertFalse(a['baseline_reliable'])
        self.assertTrue(a['delivery_available'])
        self.assertFalse(a['delivery_baseline_reliable'])
        self.assertEqual(a,L.story_layer1(str(PILOT),'DIACABS','2026-11-16')['availability'])
        gate = next(g for g in a['gates'] if g['name']=='min_prior_sessions')
        self.assertFalse(gate['passed'])
        self.assertIn(gate['reason'],story_prose(result))
        self.assertIn('8 of 20',story_prose(result))
        delivery = L.story_layer1(str(PILOT),'DIACABS','2026-11-16')['delivery_observation_pct']
        self.assertIn(f'Delivery was {delivery:.2f}%',story_prose(result))
        self.assertNotRegex(story_prose(result),r'\d+(?:\.\d+)?\s*[×x]')

    def test_story_uses_current_gate_reason_not_a_hardcoded_count(self):
        layer = copy.deepcopy(L.story_layer1(str(PILOT),'DIACABS','2026-11-16'))
        gate = next(g for g in layer['availability']['gates'] if g['name']=='min_prior_sessions')
        gate['reason'] = 'synthetic changed reason'
        with patch.object(L,'story_layer1',return_value=layer):
            result = R.story(str(PILOT),'DIACABS','2026-11-16','daily')
        self.assertIn('synthetic changed reason',story_prose(result))
        self.assertNotIn('8 of 20',story_prose(result))
        self.assertNotRegex(story_prose(result),r'\d+(?:\.\d+)?\s*[×x]')

    def test_delivery_gate_failure_does_not_suppress_valid_price_ratios(self):
        original=L.gate_daily(str(PILOT),'DIACABS','2026-12-03',20,require_series='EQ')
        forced=copy.deepcopy(original)
        forced['delivery']['allowed']=False
        forced['delivery']['reasons']=['synthetic delivery baseline withheld']
        with patch.object(L,'gate_daily',return_value=forced):
            result=R.story(str(PILOT),'DIACABS','2026-12-03','daily')
        self.assertTrue(result['availability']['baseline_reliable'])
        self.assertFalse(result['availability']['delivery_baseline_reliable'])
        self.assertTrue(result['availability']['delivery_available'])
        self.assertIn('Range was ',story_prose(result))
        self.assertIn('Volume was ',story_prose(result))
        self.assertRegex(story_prose(result),r'\d+(?:\.\d+)?\s*×')
        self.assertIn('Delivery was ',story_prose(result))
        self.assertFalse(next(g for g in result['availability']['gates'] if g['name']=='weekly_gate')['passed'])

    def test_measured_muhurat_remains_ineligible_for_ordinary_ratios(self):
        result=R.story(str(PILOT),'DIACABS','2026-11-08','daily')
        self.assertTrue(result['availability']['special_session'])
        self.assertFalse(result['availability']['baseline_reliable'])
        self.assertNotRegex(story_prose(result),r'\d+(?:\.\d+)?\s*[×x]')

    def test_gate_withholds_numeric_ratios_even_if_metrics_contain_them(self):
        metrics = L.M.compute_layer1('DIACABS','2026-12-03',db=str(PILOT),primary_scope='EQ')['daily']
        self.assertIsNotNone(metrics['spread_ratio'])
        self.assertIsNotNone(metrics['volume_ratio'])
        original = L.gate_daily(str(PILOT),'DIACABS','2026-12-03',20,require_series='EQ')
        forced = copy.deepcopy(original)
        forced['price_volume']['allowed'] = False
        forced['price_volume']['reasons'] = ['synthetic withholding reason']
        with patch.object(L,'gate_daily',return_value=forced):
            result = R.story(str(PILOT),'DIACABS','2026-12-03','daily')
        self.assertFalse(result['availability']['baseline_reliable'])
        self.assertIn('synthetic withholding reason',story_prose(result))
        self.assertNotRegex(story_prose(result),r'\d+(?:\.\d+)?\s*[×x]')

    def test_synthetic_late_source_retraction_and_correction_mechanism(self):
        files=sorted(SOURCES.glob('*_DIACABS.csv'))
        self.assertEqual(len(files),85)
        late=next(p for p in files if p.name.startswith('20261130_'))
        final=next(p for p in files if p.name.startswith('20261203_'))
        with tempfile.TemporaryDirectory() as tmp:
            journal=os.path.join(tmp,'journal.db')
            J.initialize(journal)
            t0=dt.datetime(2026,12,3,17,0,tzinfo=dt.timezone.utc)
            times=[t0+dt.timedelta(microseconds=i) for i in range(len(files)-1)]
            times += [dt.datetime(2026,12,4,9,i,tzinfo=dt.timezone.utc) for i in range(3)]
            with patch.object(J,'_now',side_effect=times):
                for f in files:
                    if f==late:
                        continue
                    day=dt.datetime.strptime(f.name[:8],'%Y%m%d').date().isoformat()
                    _, before=J.append(journal,day,'initial','synthetic:'+f.name,'mechanism test',f.read_bytes())
                def read(stage, cutoff):
                    db=os.path.join(tmp,stage+'.db')
                    J.reconstruct(journal,db,'2026-12-03',cutoff)
                    before_read=hashlib.sha256(Path(db).read_bytes()).hexdigest()
                    daily=R.story(db,'DIACABS','2026-12-03','daily')
                    weekly=R.story(db,'DIACABS','2026-12-03','weekly')
                    state, events=S.replay(db,'DIACABS','2026-12-03',primary_scope='EQ')
                    self.assertEqual(hashlib.sha256(Path(db).read_bytes()).hexdigest(),before_read)
                    brief=[{'date':e['event_date'],'status':e['status'],'candidate_id':e['candidate_id']} for e in events]
                    self.assertEqual(daily['lifecycle_events'],brief)
                    self.assertEqual(weekly['lifecycle_events'],brief)
                    self.assertTrue(all(e['event_date']<='2026-12-03' for e in events))
                    for date in re.findall(r'\b\d{4}-\d{2}-\d{2}\b',json.dumps([daily,weekly])):
                        self.assertLessEqual(date,'2026-12-03')
                    with sqlite3.connect(db) as c:
                        for table in ('bars','non_eq_observations'):
                            dates=[row[0] for row in c.execute('SELECT date FROM '+table)]
                            self.assertTrue(all(day<='2026-12-03' for day in dates))
                    return db,daily,weekly,state,events
                original=read('before',before)
                saved=Path(tmp)/'original_story.json'
                original_bytes=json.dumps({'daily':original[1],'weekly':original[2]},sort_keys=True).encode()
                saved.write_bytes(original_bytes)
                _, later=J.append(journal,'2026-11-30','initial','synthetic:late','late-file test',late.read_bytes())
                after_late=read('late',later)
                _, retracted=J.append(journal,'2026-12-03','retract','synthetic:correction','retract before correction')
                no_current=read('retracted',retracted)
                _, corrected=J.append(journal,'2026-12-03','reinstate','synthetic:correction',
                                     'synthetic corrected file',altered_close(final.read_bytes()))
                after_corrected=read('corrected',corrected)
                old_again=read('old-again',before)
            self.assertFalse(original[1]['availability']['baseline_reliable'])
            self.assertNotRegex(story_prose(original[1]),r'\d+(?:\.\d+)?\s*[×x]')
            self.assertTrue(after_late[1]['availability']['baseline_reliable'])
            self.assertIn('₹364.00',after_late[1]['where'])
            self.assertEqual(no_current[1]['status'],'UNAVAILABLE')
            self.assertEqual(no_current[2]['status'],'UNAVAILABLE')
            with sqlite3.connect(no_current[0]) as c:
                self.assertEqual(c.execute("SELECT count(*) FROM bars WHERE symbol='DIACABS' AND date='2026-12-03'").fetchone()[0],0)
            self.assertEqual(set(no_current[1]['availability']),set(after_late[1]['availability']))
            self.assertIn('₹360.00',after_corrected[1]['where'])
            self.assertNotIn('₹364.00',after_corrected[1]['where'])
            self.assertEqual(saved.read_bytes(),original_bytes)
            self.assertEqual(json.dumps({'daily':old_again[1],'weekly':old_again[2]},sort_keys=True).encode(),original_bytes)
            self.assertEqual(original[4],[])
            self.assertEqual(after_late[4],[])
            self.assertEqual(after_corrected[4],[])
            self.assertFalse(after_corrected[2]['availability']['week_complete'])
            self.assertFalse(after_corrected[2]['availability']['weekly_comparison_reliable'])
            self.assertEqual(after_corrected[2]['status'],'DESCRIPTIVE_ONLY')

    def test_real_recording_time_does_not_claim_knowledge_on_3_december(self):
        today=dt.datetime.now(dt.timezone(dt.timedelta(hours=5,minutes=30))).date()
        if today<=dt.date(2026,12,3):
            self.skipTest('requires actual recording after 3 December 2026')
        with tempfile.TemporaryDirectory() as tmp:
            journal=os.path.join(tmp,'journal.db')
            J.initialize(journal)
            stamps=[]
            for f in sorted(SOURCES.glob('*_DIACABS.csv')):
                day=dt.datetime.strptime(f.name[:8],'%Y%m%d').date().isoformat()
                _, recorded=J.append(journal,day,'initial','retained:'+f.name,'actual recording',f.read_bytes())
                stamps.append(recorded)
            self.assertEqual(len(stamps),85)
            self.assertTrue(all(t>'2026-12-03T18:29:59.000000+00:00' for t in stamps))
            db=os.path.join(tmp,'historical.db')
            revisions=J.reconstruct(journal,db,'2026-12-03','2026-12-03T23:59:59+05:30')
            self.assertEqual(revisions,[])
            with sqlite3.connect(db) as c:
                self.assertEqual(c.execute('SELECT count(*) FROM bars').fetchone()[0],0)
            self.assertEqual(R.story(db,'DIACABS','2026-12-03','daily')['status'],'UNAVAILABLE')

    def test_synthetic_reconstructed_candidate_is_interrupted_and_story_matches(self):
        days=C._days()
        with tempfile.TemporaryDirectory() as tmp:
            journal=os.path.join(tmp,'journal.db')
            J.initialize(journal)
            ticks=[dt.datetime(2026,9,1,tzinfo=dt.timezone.utc)+dt.timedelta(seconds=i) for i in range(26)]
            with patch.object(J,'_now',side_effect=ticks):
                for i,day in enumerate(days[:26]):
                    date=dt.date.fromisoformat(day).strftime('%d-%b-%Y')
                    if i==25:
                        row=F.src_row('T','BE',date,91,dq='-',dp='-')
                    else:
                        row=F.src_row('T','EQ',date,91 if i==24 else 100,
                                      vol=3000 if i==24 else 1000,dq='500',
                                      dp='16.67' if i==24 else '50',prev=100,o=100,
                                      h=100.5 if i==24 else 101,l=90 if i==24 else 99)
                    f=F.write_src(os.path.join(tmp,f'{i}.csv'),[row])
                    _, stamp=J.append(journal,day,'initial',f'synthetic:{i}','positive control',Path(f).read_bytes())
            db=os.path.join(tmp,'candidate.db')
            J.reconstruct(journal,db,days[25],stamp)
            _,events=S.replay(db,'T',days[25],primary_scope='EQ')
            self.assertIn(S.CANDIDATE,[e['status'] for e in events])
            self.assertIn(S.INTERRUPTED,[e['status'] for e in events])
            story=R.story(db,'T',days[25],'daily')
            self.assertEqual(story['status'],'PAUSED')
            self.assertEqual(story['lifecycle_events'],
                             [{'date':e['event_date'],'status':e['status'],'candidate_id':e['candidate_id']} for e in events])


if __name__=='__main__':
    unittest.main()
