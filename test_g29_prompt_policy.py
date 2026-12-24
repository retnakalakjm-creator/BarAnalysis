"""Prompt compatibility is distinct from market-evidence freshness."""
from contextlib import closing
import hashlib
import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app
from test_g24_availability_parity import PILOT

def mock_text(text):
    return text + (' Test-only complete fixture.' * 8)

def provider_reply(text):
    return ('groq', {'choices':[{'message':{'content':mock_text(text)},'finish_reason':'stop'}], 'usage':{}})

class PromptPolicy(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.db=str(Path(self.tmp.name)/'working.sqlite');shutil.copy2(PILOT,self.db)
        before=hashlib.sha256(PILOT.read_bytes()).hexdigest()
        self.addCleanup(lambda:self.assertEqual(hashlib.sha256(PILOT.read_bytes()).hexdigest(),before))
        p=patch.object(app,'DB',self.db);p.start();self.addCleanup(p.stop)
        app.init_db();app.migrate_report_schema(self.db)
        env=patch.dict(os.environ, {'GROQ_API_KEY':'mock-only'});env.start();self.addCleanup(env.stop)
        policies=patch.dict(app.PROMPT_POLICIES, {
            'daily':{'current':'daily-prompt-v1','earlier':frozenset(),'revoked':frozenset()},
            'weekly':{'current':'weekly-prompt-v1','earlier':frozenset(),'revoked':frozenset()}})
        policies.start();self.addCleanup(policies.stop)
        self.client=app.app.test_client()
    def daily(self,regen=False):
        return self.client.get('/',query_string={'symbol':'DIACABS','date':'2026-12-03',**({'regen':'1'} if regen else {})}).get_data(as_text=True)
    def weekly(self):
        return self.client.get('/weekly',query_string={'symbol':'DIACABS','week':'2026-11-23'}).get_data(as_text=True)
    def update(self,date,**fields):
        with closing(sqlite3.connect(self.db)) as c, c:
            assignments=','.join(k+'=?' for k in fields)
            c.execute('UPDATE reports SET '+assignments+' WHERE symbol=? AND date=?',(*fields.values(),'DIACABS',date))
    def row(self,date):
        with closing(sqlite3.connect(self.db)) as c, c:
            c.row_factory=sqlite3.Row
            return dict(c.execute('SELECT * FROM reports WHERE symbol=? AND date=? ORDER BY id DESC LIMIT 1',('DIACABS',date)).fetchone())
    def test_daily_weekly_distinct_versions_and_exact_prompt_hashes(self):
        with patch.dict(app.PROMPT_POLICIES, {'daily':{'current':'daily-prompt-v2','earlier':frozenset({'daily-prompt-v1'}),'revoked':frozenset()}, 'weekly':{'current':'weekly-prompt-v2','earlier':frozenset({'weekly-prompt-v1'}),'revoked':frozenset()}}), patch.object(app,'call_groq',side_effect=[('groq', {'choices':[{'message':{'content':'Daily mock account. '*10},'finish_reason':'stop'}], 'usage':{}}),('groq', {'choices':[{'message':{'content':'Weekly mock account. '*10},'finish_reason':'stop'}], 'usage':{}})]) as provider:
            daily=self.daily(True)
            response=self.client.post('/weekly/generate',data={'symbol':'DIACABS','week':'2026-11-23','mode':'regenerate'},follow_redirects=True)
        weekly=response.get_data(as_text=True)
        self.assertIn('Evidence: CURRENT',daily);self.assertIn('Narrative instructions: CURRENT VERSION',daily)
        self.assertIn('Evidence: CURRENT',weekly);self.assertIn('Narrative instructions: CURRENT VERSION',weekly)
        a,b=self.row('2026-12-03'),self.row('WEEK:2026-11-23')
        self.assertEqual(a['prompt_version'],'daily-prompt-v2');self.assertEqual(b['prompt_version'],'weekly-prompt-v2')
        self.assertEqual(a['prompt_hash'],app.prompt_hash(*provider.call_args_list[0].args))
        self.assertEqual(b['prompt_hash'],app.prompt_hash(*provider.call_args_list[1].args))
        self.assertEqual(a['prompt_hash'],app.payload_hash({'system':provider.call_args_list[0].args[0], 'prompt':provider.call_args_list[0].args[1]}))
    def test_earlier_stays_visible_and_evidence_stale_is_independent(self):
        with patch.object(app,'call_groq',return_value=provider_reply('retained daily')) as provider:
            self.daily(True);original=self.row('2026-12-03')
            with patch.dict(app.PROMPT_POLICIES,{'daily':{'current':'daily-prompt-v2','earlier':frozenset({'daily-prompt-v1'}),'revoked':frozenset()}}):
                html=self.daily();self.assertIn('retained daily',html)
                self.assertIn('Evidence: CURRENT',html);self.assertIn('Narrative instructions: EARLIER VERSION',html)
                self.assertIn('Regenerate to apply',html);self.assertEqual(provider.call_count,1)
                with closing(sqlite3.connect(self.db)) as c, c:
                    c.execute("UPDATE bars SET close=345.70 WHERE symbol='DIACABS' AND date='2026-12-02'")
                html=self.daily();self.assertIn('Evidence: STALE',html);self.assertIn('Narrative instructions: EARLIER VERSION',html)
            self.assertEqual(self.row('2026-12-03'),original)
    def test_missing_prompt_identity_does_not_erase_valid_evidence(self):
        with patch.object(app,'call_groq',return_value=provider_reply('still available')):
            self.daily(True)
        for fields in ({'prompt_version':None},{'prompt_version':'unknown-future'},{'prompt_version':'story-prompt-v1'}):
            with self.subTest(fields=fields):
                self.update('2026-12-03',prompt_version='daily-prompt-v1',prompt_hash='1'*64)
                self.update('2026-12-03',**fields)
                html=self.daily();self.assertIn('Evidence: CURRENT',html);self.assertIn('Narrative instructions: VERSION NOT VERIFIED',html)
                self.assertIn('still available',html)
        self.update('2026-12-03',evidence_hash=None,prompt_version='daily-prompt-v1',prompt_hash='1'*64)
        html=self.daily();self.assertIn('Evidence: EVIDENCE_NOT_VERIFIED',html);self.assertIn('Narrative instructions: CURRENT VERSION',html)
    def test_missing_hash_has_separate_daily_and_weekly_statuses(self):
        self.assertEqual(app.narrative_status({'prompt_version':'daily-prompt-v1'},'daily'),'CURRENT VERSION')
        self.assertEqual(app.prompt_audit_status({'prompt_hash':None}),'HASH NOT RECORDED')
        self.assertEqual(app.prompt_audit_status({'prompt_hash':''}),'HASH NOT RECORDED')
        self.assertEqual(app.prompt_audit_status({'prompt_hash':'recorded'}),'HASH RECORDED')
        with patch.object(app,'call_groq',side_effect=[provider_reply('daily cached'),provider_reply('weekly cached')]) as provider:
            self.daily(True)
            self.client.post('/weekly/generate',data={'symbol':'DIACABS','week':'2026-11-23','mode':'regenerate'},follow_redirects=True)
        before_daily=self.row('2026-12-03')
        before_weekly=self.row('WEEK:2026-11-23')
        self.update('2026-12-03',prompt_hash=None)
        self.update('WEEK:2026-11-23',prompt_hash=None)
        for html,text in ((self.daily(),'daily cached'),(self.weekly(),'weekly cached')):
            self.assertIn('Evidence: CURRENT',html)
            self.assertIn('Narrative instructions: CURRENT VERSION',html)
            self.assertIn('Prompt audit: HASH NOT RECORDED',html)
            self.assertIn(text,html)
        self.assertEqual(provider.call_count,2)
        policies={'daily':{'current':'daily-prompt-v2','earlier':frozenset({'daily-prompt-v1'}),'revoked':frozenset()},
                  'weekly':{'current':'weekly-prompt-v2','earlier':frozenset({'weekly-prompt-v1'}),'revoked':frozenset()}}
        with patch.dict(app.PROMPT_POLICIES,policies):
            for html,text in ((self.daily(),'daily cached'),(self.weekly(),'weekly cached')):
                self.assertIn('Evidence: CURRENT',html)
                self.assertIn('Narrative instructions: EARLIER VERSION',html)
                self.assertIn('Prompt audit: HASH NOT RECORDED',html)
                self.assertIn(text,html)
        policies['daily']['revoked']=frozenset({'daily-prompt-v1'})
        policies['weekly']['revoked']=frozenset({'weekly-prompt-v1'})
        with patch.dict(app.PROMPT_POLICIES,policies):
            for html,text in ((self.daily(),'daily cached'),(self.weekly(),'weekly cached')):
                self.assertIn('Evidence: CURRENT',html)
                self.assertIn('Narrative instructions: REVOKED',html)
                self.assertIn('Prompt audit: HASH NOT RECORDED',html)
                self.assertNotIn(text,html)
        # Reading status never modifies historical reports or repairs hashes.
        for old,date in ((before_daily,'2026-12-03'),(before_weekly,'WEEK:2026-11-23')):
            expected=dict(old,prompt_hash=None)
            self.assertEqual(self.row(date),expected)

    def test_stale_evidence_current_version_and_missing_hash_coexist(self):
        with patch.object(app,'call_groq',return_value=provider_reply('earlier evidence')):
            self.daily(True)
        self.update('2026-12-03',prompt_hash=None)
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("UPDATE bars SET close=345.70 WHERE symbol='DIACABS' AND date='2026-12-02'")
        html=self.daily()
        self.assertIn('Evidence: STALE',html)
        self.assertIn('Narrative instructions: CURRENT VERSION',html)
        self.assertIn('Prompt audit: HASH NOT RECORDED',html)
        self.assertIn('earlier evidence',html)

    def test_missing_version_and_hash_are_independently_reported(self):
        with patch.object(app,'call_groq',return_value=provider_reply('unverified version')):
            self.daily(True)
        self.update('2026-12-03',prompt_version=None,prompt_hash=None)
        html=self.daily()
        self.assertIn('Evidence: CURRENT',html)
        self.assertIn('Narrative instructions: VERSION NOT VERIFIED',html)
        self.assertIn('Prompt audit: HASH NOT RECORDED',html)
        self.assertIn('unverified version',html)

    def test_unregistered_daily_v3_is_not_assumed_earlier_than_v5(self):
        with patch.object(app,'call_groq',return_value=provider_reply('retained daily')):
            self.daily(True)
        self.update('2026-12-03',prompt_version='daily-prompt-v3')
        before=self.row('2026-12-03')
        with patch.dict(app.PROMPT_POLICIES,{'daily':{'current':'daily-prompt-v5','earlier':frozenset(),'revoked':frozenset()}}):
            html=self.daily()
        self.assertIn('Evidence: CURRENT',html)
        self.assertIn('Narrative instructions: VERSION NOT VERIFIED',html)
        self.assertIn('Prompt audit: HASH RECORDED',html)
        self.assertIn('retained daily',html)
        self.assertEqual(self.row('2026-12-03'),before)

    def test_unregistered_weekly_v3_is_not_assumed_earlier_than_v5(self):
        with patch.object(app,'call_groq',return_value=provider_reply('retained weekly')):
            self.client.post('/weekly/generate',data={'symbol':'DIACABS','week':'2026-11-23','mode':'regenerate'},follow_redirects=True)
        self.update('WEEK:2026-11-23',prompt_version='weekly-prompt-v3')
        before=self.row('WEEK:2026-11-23')
        with patch.dict(app.PROMPT_POLICIES,{'weekly':{'current':'weekly-prompt-v5','earlier':frozenset(),'revoked':frozenset()}}):
            html=self.weekly()
        self.assertIn('Evidence: CURRENT',html)
        self.assertIn('Narrative instructions: VERSION NOT VERIFIED',html)
        self.assertIn('Prompt audit: HASH RECORDED',html)
        self.assertIn('retained weekly',html)
        self.assertEqual(self.row('WEEK:2026-11-23'),before)

    def test_hash_is_not_recomputed_to_determine_compatibility(self):
        with patch.object(app,'call_groq',return_value=provider_reply('stable version')):
            self.daily(True)
        self.update('2026-12-03',prompt_hash='different-audit-fingerprint')
        html=self.daily();self.assertIn('Evidence: CURRENT',html);self.assertIn('Narrative instructions: CURRENT VERSION',html)
        self.assertIn('Prompt audit: HASH RECORDED',html)  # presence only, not validation
    def test_revoked_daily_and_weekly_are_not_displayed_or_reused(self):
        with patch.object(app,'call_groq',side_effect=[provider_reply('revoked daily text'),provider_reply('revoked weekly text')]) as provider:
            self.daily(True)
            self.client.post('/weekly/generate',data={'symbol':'DIACABS','week':'2026-11-23','mode':'regenerate'},follow_redirects=True)
            policies={'daily':{'current':'daily-prompt-v2','earlier':frozenset(),'revoked':frozenset({'daily-prompt-v1'})},
                      'weekly':{'current':'weekly-prompt-v2','earlier':frozenset(),'revoked':frozenset({'weekly-prompt-v1'})}}
            with patch.dict(app.PROMPT_POLICIES,policies):
                for html,secret in ((self.daily(),'revoked daily text'),(self.weekly(),'revoked weekly text')):
                    self.assertIn('Evidence: CURRENT',html);self.assertIn('Narrative instructions: REVOKED',html)
                    self.assertNotIn(secret,html)
                self.assertEqual(provider.call_count,2)
            self.assertEqual(self.row('2026-12-03')['text'],mock_text('revoked daily text'))
            self.assertEqual(self.row('WEEK:2026-11-23')['text'],mock_text('revoked weekly text'))
    def test_revoked_text_is_not_used_as_regeneration_context(self):
        with patch.object(app,'call_groq',return_value=provider_reply('revoked secret opening')):
            self.daily(True)
        policies={'daily':{'current':'daily-prompt-v2','earlier':frozenset(),'revoked':frozenset({'daily-prompt-v1'})}}
        with patch.dict(app.PROMPT_POLICIES,policies), patch.object(app,'call_groq',return_value=provider_reply('replacement')) as provider:
            html=self.daily(True)
            self.assertIn('replacement',html)
            self.assertIn('Narrative instructions: CURRENT VERSION',html)
            self.assertNotIn('revoked secret opening',provider.call_args.args[1])
        with closing(sqlite3.connect(self.db)) as c, c:
            rows=c.execute("SELECT text,prompt_version FROM reports WHERE symbol='DIACABS' AND date='2026-12-03' ORDER BY id").fetchall()
        self.assertEqual(rows,[(mock_text('revoked secret opening'),'daily-prompt-v1'),(mock_text('replacement'),'daily-prompt-v2')])

    def test_revocation_wins_even_without_evidence_or_prompt_hash(self):
        with patch.object(app,'call_groq',return_value=provider_reply('not for display')):
            self.daily(True)
        self.update('2026-12-03',evidence_hash=None,prompt_hash=None)
        with patch.dict(app.PROMPT_POLICIES,{'daily':{'current':'daily-prompt-v2','earlier':frozenset(),'revoked':frozenset({'daily-prompt-v1'})}}):
            html=self.daily()
        self.assertIn('Evidence: EVIDENCE_NOT_VERIFIED',html)
        self.assertIn('Narrative instructions: REVOKED',html)
        self.assertNotIn('not for display',html)

    def test_revoked_during_provider_is_saved_but_not_displayed(self):
        def provider(system,prompt):
            app.PROMPT_POLICIES['daily']={'current':'daily-prompt-v2','earlier':frozenset(),'revoked':frozenset({'daily-prompt-v1'})}
            return provider_reply('text from revoked version')
        policy=dict(app.PROMPT_POLICIES)
        try:
            with patch.object(app,'call_groq',side_effect=provider):
                html=self.daily(True)
            self.assertIn('Narrative instructions: REVOKED',html)
            self.assertNotIn('text from revoked version',html)
            self.assertEqual(self.row('2026-12-03')['text'],mock_text('text from revoked version'))
            self.assertEqual(self.row('2026-12-03')['prompt_version'],'daily-prompt-v1')
        finally:
            app.PROMPT_POLICIES.clear();app.PROMPT_POLICIES.update(policy)
    def test_weekly_revoked_during_provider_is_saved_but_not_displayed(self):
        def provider(system,prompt):
            app.PROMPT_POLICIES['weekly']={'current':'weekly-prompt-v2','earlier':frozenset(),'revoked':frozenset({'weekly-prompt-v1'})}
            return provider_reply('revoked weekly generation')
        policy=dict(app.PROMPT_POLICIES)
        try:
            with patch.object(app,'call_groq',side_effect=provider):
                response=self.client.post('/weekly/generate',data={'symbol':'DIACABS','week':'2026-11-23','mode':'regenerate'},follow_redirects=True)
            html=response.get_data(as_text=True)
            self.assertIn('Narrative instructions: REVOKED',html)
            self.assertNotIn('revoked weekly generation',html)
            self.assertEqual(self.row('WEEK:2026-11-23')['text'],mock_text('revoked weekly generation'))
            self.assertEqual(self.row('WEEK:2026-11-23')['prompt_version'],'weekly-prompt-v1')
        finally:
            app.PROMPT_POLICIES.clear();app.PROMPT_POLICIES.update(policy)

    def test_generation_hashes_freeze_actual_input_before_provider(self):
        original_system=app.SYSTEM; original_keys=list(app.PROMPT_KEYS)
        before=app.evidence_hash(app.capture_story('DIACABS','2026-12-03'))
        seen=[]
        def provider(system,prompt):
            seen.append((system,prompt))
            app.SYSTEM='modified after call started'
            app.PROMPT_KEYS.append('wk_title')
            return provider_reply('generated using the original contract')
        try:
            with patch.object(app,'call_groq',side_effect=provider):
                html=self.daily(True)
            row=self.row('2026-12-03')
            self.assertEqual(row['evidence_hash'],before)
            self.assertEqual(row['prompt_hash'],app.prompt_hash(*seen[0]))
            self.assertIn('GENERATION_INPUT_CHANGED',html)
        finally:
            app.SYSTEM=original_system
            app.PROMPT_KEYS[:]=original_keys

    def test_active_revoked_version_cannot_start_generation(self):
        with patch.dict(app.PROMPT_POLICIES,{'daily':{'current':'daily-prompt-v1','earlier':frozenset(),'revoked':frozenset({'daily-prompt-v1'})}}), patch.object(app,'call_groq') as provider:
            html=self.daily(True)
        self.assertIn('current narrative instructions are revoked',html);provider.assert_not_called()
    def test_weekly_earlier_version_remains_cached(self):
        with patch.object(app,'call_groq',return_value=provider_reply('retained weekly')) as provider:
            self.client.post('/weekly/generate',data={'symbol':'DIACABS','week':'2026-11-23','mode':'regenerate'},follow_redirects=True)
            with patch.dict(app.PROMPT_POLICIES,{'weekly':{'current':'weekly-prompt-v2','earlier':frozenset({'weekly-prompt-v1'}),'revoked':frozenset()}}):
                html=self.weekly();self.assertIn('Evidence: CURRENT',html);self.assertIn('Narrative instructions: EARLIER VERSION',html);self.assertIn('retained weekly',html)
                self.client.post('/weekly/generate',data={'symbol':'DIACABS','week':'2026-11-23','mode':'generate'},follow_redirects=True)
                self.assertEqual(provider.call_count,1)

if __name__=='__main__':unittest.main()
