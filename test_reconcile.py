from contextlib import closing
import sqlite3
from unittest.mock import patch
import app
from g3_test_provider import reply
import state_engine as S
import test_replay_authority as prior

class Reconciliation(prior.ReplayAuthority):
    def review_token(self, old):
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('BEGIN')
            _, events = S.replay(c, 'T', self.day, primary_scope='EQ')
            return S.reconciliation_review_hash(c, 'T', self.day, old, events)
    def damage(self, kind='membership'):
        events=self.replay(); result=S.persist_event_run(self.db,'T',self.day,events)
        with closing(sqlite3.connect(self.db)) as c, c:
            if kind=='membership':
                c.execute('DELETE FROM state_event_membership WHERE rowid=(SELECT rowid FROM state_event_membership LIMIT 1)')
            elif kind=='log':
                c.execute("UPDATE state_event_log SET payload=? WHERE rowid=(SELECT rowid FROM state_event_log LIMIT 1)", ('{"tampered": true}',))
        return events,result['run_seq']
    def test_reconcile_damaged_membership_append_only(self):
        events, old=self.damage(); before=self.inspect()
        with self.assertRaisesRegex(RuntimeError,'acknowledg'):
            S.reconcile(self.db,'T',self.day,S.RULES['version'],'reviewed',expected_run_seq=old)
        new=S.reconcile(self.db,'T',self.day,S.RULES['version'],'reviewed',acknowledged=True,expected_run_seq=old,review_hash=self.review_token(old))
        self.assertNotEqual(new['run_seq'],old)
        after=self.inspect()
        for key, rows in before.items(): self.assertTrue(all(row in after[key] for row in rows),key)
        with closing(sqlite3.connect(self.db)) as c, c:
            row=c.execute('SELECT previous_run_seq,policy,reason,acknowledged FROM state_event_reconciliations WHERE run_seq=?',(new['run_seq'],)).fetchone()
            self.assertEqual(row,(old,'RECONCILED_V1','reviewed',1))
            self.assertEqual(c.execute("SELECT count(*) FROM state_events_valid WHERE symbol='T'").fetchone()[0],len(events))
        self.assertEqual(len(app.capture_story('T',self.day)['story_evidence']['lifecycle_events']),len(events))
    def test_damaged_log_is_preserved_and_recovered(self):
        events,old=self.damage('log')
        with closing(sqlite3.connect(self.db)) as c, c: before=c.execute('SELECT * FROM state_event_log').fetchall()
        S.reconcile(self.db,'T',self.day,S.RULES['version'],'reviewed tampering',acknowledged=True,expected_run_seq=old,review_hash=self.review_token(old))
        with closing(sqlite3.connect(self.db)) as c, c:
            self.assertTrue(all(row in c.execute('SELECT * FROM state_event_log').fetchall() for row in before))
            self.assertEqual(c.execute("SELECT count(*) FROM state_events_valid WHERE symbol='T'").fetchone()[0],len(events))
        self.assertEqual(len(app.capture_story('T',self.day)['story_evidence']['lifecycle_events']),len(events))
    def test_corrupt_log_recovery_survives_later_ordinary_persistence(self):
        events,old=self.damage('log')
        with closing(sqlite3.connect(self.db)) as c, c: damaged=c.execute("SELECT * FROM state_event_log WHERE payload=?", ('{"tampered": true}',)).fetchone()
        repaired=S.reconcile(self.db,'T',self.day,S.RULES['version'],'reviewed damage',acknowledged=True,expected_run_seq=old,review_hash=self.review_token(old))
        with closing(sqlite3.connect(self.db)) as c, c:
            quarantine=c.execute("SELECT issue,original_payload,values_hash FROM state_event_quarantine WHERE previous_run_seq=?",(old,)).fetchall()
            self.assertEqual(len(quarantine),1)
            self.assertEqual(quarantine[0][0],'CONTENT_HASH_MISMATCH')
            self.assertEqual(quarantine[0][1],'{"tampered": true}')
            self.assertEqual(quarantine[0][2],damaged[5])
            self.assertEqual(repaired['previous_integrity'],'INTEGRITY_FAILED')
            diff=c.execute('SELECT action,old_hashes,new_hashes,old_stored_hashes FROM state_reconciliation_differences WHERE run_seq=?',(repaired['run_seq'],)).fetchone()
            self.assertEqual(diff[0],'RECONCILED_CHANGED')
            self.assertNotEqual(diff[1],diff[2])
            self.assertEqual(diff[2],diff[3])
            self.assertEqual(c.execute('SELECT policy FROM state_event_run_policies WHERE run_seq=?',(repaired['run_seq'],)).fetchone()[0],'RECONCILED_V1')
            c.execute("UPDATE bars SET close=96 WHERE symbol='T' AND date=?",(self.day,))
        updated=self.replay()
        result=S.persist_event_run(self.db,'T',self.day,updated)
        self.assertEqual(result['event_run'],'active')
        with closing(sqlite3.connect(self.db)) as c, c:
            self.assertEqual(c.execute("SELECT * FROM state_event_log WHERE payload=?", ('{"tampered": true}',)).fetchone(),damaged)
            self.assertEqual(c.execute('SELECT policy FROM state_event_run_policies WHERE run_seq=?',(result['run_seq'],)).fetchone()[0],'REPLAY_VALIDATED_V1')
            S.verify_active_replay(c,'T',self.day,updated)
        self.assertEqual(len(app.capture_story('T',self.day)['story_evidence']['lifecycle_events']),len(updated))
    def test_reconciliation_records_removed_as_uncertain_not_ordinary_retractions(self):
        oldevents=self.replay();old=S.persist_event_run(self.db,'T',self.day,oldevents)['run_seq']
        with closing(sqlite3.connect(self.db)) as c, c: c.execute("UPDATE bars SET close=100 WHERE symbol='T' AND date=?",(self.days[24],))
        self.assertEqual(self.replay(),[])
        new=S.reconcile(self.db,'T',self.day,S.RULES['version'],'reviewed correction',acknowledged=True,expected_run_seq=old,review_hash=self.review_token(old))
        with closing(sqlite3.connect(self.db)) as c, c:
            diffs=c.execute('SELECT action,previous_run_seq,run_seq,previous_integrity,reason,acknowledged,created_utc,old_hashes,new_hashes FROM state_reconciliation_differences WHERE run_seq=?',(new['run_seq'],)).fetchall()
            self.assertEqual(len(diffs),2)
            self.assertTrue(all(x[0]=='RECONCILED_REMOVED' and x[1]==old and x[2]==new['run_seq'] and x[4]=='reviewed correction' and x[5]==1 and x[6] and x[7]!='[]' and x[8]=='[]' for x in diffs))
            self.assertEqual(c.execute('SELECT count(*) FROM state_event_revisions WHERE run_seq=?',(new['run_seq'],)).fetchone()[0],0)
    def test_damaged_membership_differences_are_flagged_untrustworthy(self):
        events,old=self.damage(); new=S.reconcile(self.db,'T',self.day,S.RULES['version'],'reviewed damage',acknowledged=True,expected_run_seq=old,review_hash=self.review_token(old))
        self.assertEqual(new['previous_integrity'],'INTEGRITY_FAILED')
        with closing(sqlite3.connect(self.db)) as c, c:
            self.assertEqual(c.execute('SELECT previous_integrity FROM state_event_reconciliations WHERE run_seq=?',(new['run_seq'],)).fetchone()[0],'INTEGRITY_FAILED')
            rows=c.execute('SELECT action,previous_integrity FROM state_reconciliation_differences WHERE run_seq=?',(new['run_seq'],)).fetchall()
            self.assertEqual(rows,[('RECONCILED_ADDED','INTEGRITY_FAILED')])
            self.assertEqual(c.execute('SELECT count(*) FROM state_event_revisions WHERE run_seq=?',(new['run_seq'],)).fetchone()[0],0)
    def test_damaged_prior_removal_is_not_a_proven_retraction(self):
        _,old=self.damage()
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("UPDATE bars SET close=100 WHERE symbol='T' AND date=?",(self.days[24],))
        self.assertEqual(self.replay(),[])
        new=S.reconcile(self.db,'T',self.day,S.RULES['version'],'reviewed damage',acknowledged=True,expected_run_seq=old,review_hash=self.review_token(old))
        with closing(sqlite3.connect(self.db)) as c, c:
            differences=c.execute('SELECT action,previous_integrity FROM state_reconciliation_differences WHERE run_seq=?',(new['run_seq'],)).fetchall()
            self.assertEqual(differences,[('RECONCILED_REMOVED','INTEGRITY_FAILED')])
            self.assertEqual(c.execute('SELECT count(*) FROM state_event_revisions WHERE run_seq=?',(new['run_seq'],)).fetchone()[0],0)
    def test_changed_content_is_reconciliation_specific(self):
        events=self.replay();old=S.persist_event_run(self.db,'T',self.day,events)['run_seq']
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("UPDATE bars SET close=96 WHERE symbol='T' AND date=?",(self.day,))
        new=S.reconcile(self.db,'T',self.day,S.RULES['version'],'reviewed change',acknowledged=True,expected_run_seq=old,review_hash=self.review_token(old))
        with closing(sqlite3.connect(self.db)) as c, c:
            actions={r[0] for r in c.execute('SELECT action FROM state_reconciliation_differences WHERE run_seq=?',(new['run_seq'],))}
        self.assertIn('RECONCILED_CHANGED',actions)
    def test_unambiguous_status_identity_change_is_recorded_as_changed(self):
        import copy, json
        events=self.replay();old=S.persist_event_run(self.db,'T',self.day,events)['run_seq']
        changed=copy.deepcopy(events);changed[1]['status']='CHALLENGED'
        with patch.object(S,'replay',return_value=({},changed)):
            result=S.reconcile(self.db,'T',self.day,S.RULES['version'],'reviewed identity',acknowledged=True,expected_run_seq=old,review_hash=self.review_token(old))
        with closing(sqlite3.connect(self.db)) as c, c:
            diffs=c.execute('SELECT action,old_identity,new_identity FROM state_reconciliation_differences WHERE run_seq=?',(result['run_seq'],)).fetchall()
        self.assertEqual(len(diffs),1)
        self.assertEqual(diffs[0][0],'RECONCILED_CHANGED')
        self.assertEqual(json.loads(diffs[0][1])['status'],'CONFIRMED')
        self.assertEqual(json.loads(diffs[0][2])['status'],'CHALLENGED')
    def test_run_policy_unknown_for_preexisting_and_recorded_for_new(self):
        events=self.replay();run=S.persist_event_run(self.db,'T',self.day,events)
        with closing(sqlite3.connect(self.db)) as c, c:
            self.assertEqual(S.event_run_policy(c,run['run_seq']),'REPLAY_VALIDATED_V1')
            c.execute('DELETE FROM state_event_run_policies WHERE run_seq=?',(run['run_seq'],))
            self.assertEqual(S.event_run_policy(c,run['run_seq']),'POLICY_UNKNOWN')
    def test_reconcile_does_not_write_ledger_or_reports(self):
        _,old=self.damage()
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('CREATE TABLE IF NOT EXISTS outcome_ledger_v2 (marker TEXT)')
            c.execute("INSERT INTO outcome_ledger_v2 VALUES ('sentinel')")
            before=c.execute('SELECT * FROM outcome_ledger_v2').fetchall(), c.execute('SELECT * FROM reports').fetchall()
        S.reconcile(self.db,'T',self.day,S.RULES['version'],'reviewed',acknowledged=True,expected_run_seq=old,review_hash=self.review_token(old))
        with closing(sqlite3.connect(self.db)) as c, c:
            after=c.execute('SELECT * FROM outcome_ledger_v2').fetchall(), c.execute('SELECT * FROM reports').fetchall()
        self.assertEqual(before,after)
    def test_wrong_version_reason_or_stale_run_rejected(self):
        _,old=self.damage();before=self.inspect()
        for version,reason,seq in [('bad','reason',old),(S.RULES['version'],' ',old),(S.RULES['version'],'reason',old+1)]:
            with self.assertRaises((RuntimeError,ValueError)):
                S.reconcile(self.db,'T',self.day,version,reason,acknowledged=True,expected_run_seq=seq,review_hash=self.review_token(old))
            self.assertEqual(before,self.inspect())
    def test_atomic_failure_rolls_back(self):
        _,old=self.damage();before=self.inspect()
        with patch.object(S,'verify_active_replay',side_effect=RuntimeError('injected')):
            with self.assertRaisesRegex(RuntimeError,'injected'):
                S.reconcile(self.db,'T',self.day,S.RULES['version'],'reason',acknowledged=True,expected_run_seq=old,review_hash=self.review_token(old))
        self.assertEqual(before,self.inspect())
        with closing(sqlite3.connect(self.db)) as c, c:
            names={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertNotIn('state_event_reconciliations',names)
        self.assertNotIn('state_reconciliation_differences',names)
        self.assertNotIn('state_event_quarantine',names)
    def test_older_rules_events_are_not_a_conflict_for_new_replay(self):
        from copy import deepcopy
        old=self.replay();self.assertGreaterEqual(len(old),2)
        S.persist_event_run(self.db,'T',self.day,old)
        before=self.inspect();new=deepcopy(old)
        for item in new: item['rules_version']='3h'
        new[1]['status']='CHALLENGED'
        def narrative(system,prompt):
            import json
            line=next(x for x in prompt.splitlines() if x.startswith('story_evidence: '))
            evidence=json.loads(line.removeprefix('story_evidence: '))
            return reply('Current replay: '+', '.join(x['status'] for x in evidence['lifecycle_events']))
        with patch.dict('os.environ',{'GROQ_API_KEY':'mock-only'}), patch.dict(S.RULES,{'version':'3h'}), patch.object(S,'replay',return_value=({},new)), patch.object(app,'call_groq',side_effect=narrative):
            refs=app.capture_story('T',self.day)['story_evidence']['lifecycle_events']
            response=app.app.test_client().get('/',query_string={'symbol':'T','date':self.day,'regen':'1'})
        body=response.get_data(as_text=True)
        self.assertEqual(response.status_code,200)
        self.assertIn('Current replay: CANDIDATE, CHALLENGED',body)
        self.assertNotIn('Current replay: CANDIDATE, CONFIRMED',body)
        self.assertEqual(refs,[{k:e[k] for k in ('candidate_id','event_date','status','level','evidence','payload','rules_version')} for e in new])
        self.assertNotEqual(old[1]['status'],new[1]['status'])
        self.assertEqual(before,self.inspect())
    def test_reconcile_disallows_older_cutoff_or_missing_acknowledgement(self):
        _,old=self.damage()
        before=self.inspect()
        with self.assertRaisesRegex(RuntimeError,'cutoff'):
            S.reconcile(self.db,'T',self.days[24],S.RULES['version'],'reviewed',acknowledged=True,expected_run_seq=old,review_hash=self.review_token(old))
        with self.assertRaisesRegex(RuntimeError,'acknowledg'):
            S.reconcile(self.db,'T',self.day,S.RULES['version'],'reviewed',acknowledged=False,expected_run_seq=old,review_hash=self.review_token(old))
        self.assertEqual(before,self.inspect())
    def test_changed_replay_invalidates_review_token(self):
        _,old=self.damage()
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('BEGIN')
            _,events=S.replay(c,'T',self.day,primary_scope='EQ')
            token=S.reconciliation_review_hash(c,'T',self.day,old,events)
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("UPDATE bars SET close=100 WHERE symbol='T' AND date=?",(self.days[24],))
        before=self.inspect()
        with self.assertRaisesRegex(RuntimeError,'reviewed evidence changed'):
            S.reconcile(self.db,'T',self.day,S.RULES['version'],'reviewed',acknowledged=True,expected_run_seq=old,review_hash=token)
        self.assertEqual(before,self.inspect())
    def test_missing_or_malformed_review_hash_rejected_without_writes(self):
        _, old = self.damage()
        def snapshot():
            with closing(sqlite3.connect(self.db)) as c:
                return tuple(c.iterdump())
        before = snapshot()
        for kwargs in ({}, {'review_hash': None}, {'review_hash': ''},
                       {'review_hash': 'g'*64}, {'review_hash': 123},
                       {'review_hash': 'a'*63}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaisesRegex(ValueError, 'review hash'):
                    S.reconcile(self.db, 'T', self.day, S.RULES['version'],
                                'reviewed', acknowledged=True, expected_run_seq=old, **kwargs)
                self.assertEqual(before, snapshot())
    def test_weekly_story_exposes_the_same_explicit_action(self):
        _,old=self.damage();client=app.app.test_client()
        week=app.week_start_of(self.day)
        page=client.get('/weekly',query_string={'symbol':'T','week':week})
        body=page.get_data(as_text=True)
        self.assertIn('Resolve with fresh replay',body)
        self.assertIn('Stored audit events:',body)
        self.assertIn('Fresh replay events:',body)
        self.assertIn('value="weekly"',body)
        self.assertEqual(old,self.inspect()['state_event_runs'][-1][0])
    def test_explicit_post_and_csrf(self):
        _,old=self.damage();client=app.app.test_client()
        page=client.get('/',query_string={'symbol':'T','date':self.day})
        self.assertIn('Resolve with fresh replay',page.get_data(as_text=True))
        from html.parser import HTMLParser
        class Inputs(HTMLParser):
            def __init__(self): super().__init__(); self.values={}
            def handle_starttag(self, tag, attrs):
                if tag=='input':
                    d=dict(attrs); self.values[d.get('name')]=d.get('value')
        inputs=Inputs();inputs.feed(page.get_data(as_text=True))
        with client.session_transaction() as ses: token=ses['reconcile_csrf']
        review_hash=inputs.values['review_hash']
        before=self.inspect()
        res=client.post('/reconcile',data={'symbol':'T','date':self.day,'run_seq':old,'reason':'reviewed','acknowledged':'yes','rules_version':S.RULES['version'],'csrf_token':'bad'})
        self.assertEqual(res.status_code,400);self.assertEqual(before,self.inspect())
        with patch.object(app,'write_narrative') as provider:
            res=client.post('/reconcile',data={'symbol':'T','date':self.day,'run_seq':old,'reason':'reviewed','acknowledged':'yes','rules_version':S.RULES['version'],'review_hash':review_hash,'csrf_token':token},follow_redirects=True)
        provider.assert_not_called()
        self.assertEqual(res.status_code,200);self.assertIn('reconciliation completed',res.get_data(as_text=True).lower())

if __name__=='__main__': import unittest;unittest.main()
