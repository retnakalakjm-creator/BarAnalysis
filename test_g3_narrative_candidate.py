"""Focused synthetic checks; never call providers or use the operational database."""
from contextlib import closing
import json, os, shutil, sqlite3, tempfile, unittest
import requests
from pathlib import Path
from unittest.mock import patch
import app

class NarrativeCandidate(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.db=str(Path(self.tmp.name)/'test.sqlite')
  with closing(sqlite3.connect(self.db)) as c, c:
   c.execute('CREATE TABLE reports(id INTEGER PRIMARY KEY AUTOINCREMENT,symbol TEXT,date TEXT,created TEXT,text TEXT)')
   c.execute("INSERT INTO reports(symbol,date,created,text) VALUES('DIACABS','2026-11-03','old','old report')")
  self.old=app.DB;app.DB=self.db;self.addCleanup(setattr,app,'DB',self.old)
  app.migrate_report_schema(self.db)
  self.env=patch.dict(os.environ,{'GROQ_API_KEY':'synthetic-key'});self.env.start();self.addCleanup(self.env.stop)
 def rows(self,table):
  with closing(sqlite3.connect(self.db)) as c, c:return c.execute('SELECT * FROM '+table).fetchall()
 def raw(self,text,finish='stop'):
  return {'choices':[{'message':{'content':text},'finish_reason':finish}],'usage':{'completion_tokens':7}}
 def run_response(self,raw):
  with patch.object(app,'call_groq',return_value=('groq',raw)) as provider:
   try:return app.write_narrative('DIACABS',{},[],app.SYSTEM,[])
   finally:self.assertEqual(provider.call_count,1)
 def test_length_empty_missing_finish_never_save_and_are_audited(self):
  for raw in (self.raw('valid-looking text. '*20,'length'),self.raw('', 'stop'),self.raw('valid-looking text. '*20,None)):
   with self.assertRaisesRegex(RuntimeError,'withheld'):self.run_response(raw)
  with closing(sqlite3.connect(self.db)) as c, c:
   rows=c.execute('SELECT finish_reason,usage_json,raw_response,status FROM narrative_attempts ORDER BY id').fetchall()
   self.assertEqual(c.execute('SELECT COUNT(*) FROM reports').fetchone()[0],1)
  self.assertEqual(len(rows),3)
  self.assertEqual(rows[0][0],'length');self.assertEqual(json.loads(rows[0][1])['completion_tokens'],7)
  self.assertEqual(json.loads(rows[1][2])['choices'][0]['message']['content'],'')
  self.assertTrue(all(r[3]!='accepted' for r in rows))
 def test_accepted_report_links_attempt_and_keeps_legacy_row(self):
  text=self.run_response('unused') if False else self.run_response(self.raw('The recorded close was within the range. '*5))
  p=app.build_prompt('DIACABS',{},[],[]); ph=app.prompt_hash(app.SYSTEM,p)
  with patch.object(app,'capture_story_on',return_value={}),patch.object(app,'evidence_hash',return_value='evidence'):
   self.assertEqual(app.save_generated_report('DIACABS','2026-12-03','2026-12-03',text,'evidence','daily-prompt-v2',ph),'CURRENT')
  with closing(sqlite3.connect(self.db)) as c, c:
   self.assertEqual(c.execute('SELECT text FROM reports WHERE id=1').fetchone()[0],'old report')
   row=c.execute('SELECT finish_reason,provider_attempt_id FROM reports WHERE id=2').fetchone()
   self.assertEqual(row,('stop',text.attempt_id))
 def test_unverified_text_cannot_be_saved(self):
  with self.assertRaisesRegex(RuntimeError,'accepted provider response'):
   app.save_generated_report('x','x','x','unverified','x','x','x')
 def test_provider_error_is_recorded_without_key_and_not_retried(self):
  response=requests.Response();response.status_code=429
  response.headers['Retry-After']='24'
  response._content=b'{"error":"synthetic-key"}'
  error=requests.HTTPError('sensitive details',response=response)
  with patch.object(app,'call_groq',side_effect=error) as groq, patch.object(app,'call_gemini') as gemini:
   with self.assertRaisesRegex(RuntimeError,'inspect before retrying'):
    app.write_narrative('DIACABS',{},[],app.SYSTEM,[])
   self.assertEqual(groq.call_count,1);gemini.assert_not_called()
  with closing(sqlite3.connect(self.db)) as c, c:
   data,status,http_status,retry_after=c.execute('SELECT raw_response,status,http_status,retry_after FROM narrative_attempts').fetchone()
  self.assertEqual((status,http_status,retry_after),('http_error',429,'24'));self.assertNotIn('synthetic-key',data)
 def test_malformed_response_retains_received_text_and_is_withheld(self):
  with patch.object(app,'call_groq',return_value=('groq',{'_malformed_response':True},'not valid JSON')):
   with self.assertRaisesRegex(RuntimeError,'invalid_provider_response'):
    app.write_narrative('DIACABS',{},[],app.SYSTEM,[])
  with closing(sqlite3.connect(self.db)) as c, c:
   raw,status=c.execute('SELECT raw_response,status FROM narrative_attempts').fetchone()
  self.assertEqual((raw,status),('not valid JSON','invalid_provider_response'))
 def test_timeout_records_no_response_and_never_retries(self):
  with patch.object(app,'call_groq',side_effect=requests.Timeout('private details')) as provider:
   with self.assertRaisesRegex(RuntimeError,'inspect before retrying'):
    app.write_narrative('DIACABS',{},[],app.SYSTEM,[])
   self.assertEqual(provider.call_count,1)
  with closing(sqlite3.connect(self.db)) as c, c:
   raw,status=c.execute('SELECT raw_response,status FROM narrative_attempts').fetchone()
  self.assertEqual((raw,status),('null','network_error'))
 def test_closed_weekly_gate_redacts_prior_week_and_comparison_inputs(self):
  facts={'wk_previous_weeks':'secret-prior-378.15','wk_prev_close':378.15,'wk_close':363.05,'story_evidence':{'weekly_gate':{'allowed':False}}}
  prompt=app.build_prompt('DIACABS',facts,[],list(facts))
  self.assertNotIn('378.15',prompt);self.assertNotIn('secret-prior',prompt)
  self.assertIn('363.05',prompt);self.assertEqual(facts['wk_prev_close'],378.15)
  facts['story_evidence']['weekly_gate']['allowed']=True
  self.assertIn('378.15',app.build_prompt('DIACABS',facts,[],list(facts)))
 def test_v2_hash_and_prompt_use_same_gated_projection_and_v1_is_preserved(self):
  facts={'wk_previous_weeks':'prior-A','wk_prev_close':378.15,'wk_close':363.05,
         'story_evidence':{'weekly_gate':{'allowed':False}}}
  changed=dict(facts,wk_previous_weeks='prior-B',wk_prev_close=999.0)
  self.assertEqual(app.evidence_hash(facts,'weekly'),app.evidence_hash(changed,'weekly'))
  self.assertEqual(app.build_prompt('DIACABS',facts,[],list(facts)),app.build_prompt('DIACABS',changed,[],list(changed)))
  self.assertNotEqual(app.evidence_hash(facts,'weekly',schema=app.LEGACY_EVIDENCE_SCHEMA),app.evidence_hash(changed,'weekly',schema=app.LEGACY_EVIDENCE_SCHEMA))
  legacy={'evidence_hash':app.evidence_hash(facts,'weekly',schema=app.LEGACY_EVIDENCE_SCHEMA),
          'evidence_schema_version':app.LEGACY_EVIDENCE_SCHEMA,'generation_input_changed':0}
  self.assertEqual(app.report_status(legacy,app.report_evidence_hash(facts,'weekly',legacy)),'CURRENT')
  self.assertEqual(app.report_status(legacy,app.report_evidence_hash(changed,'weekly',legacy)),'STALE — Evidence has changed; regenerate')
  unknown=dict(legacy,evidence_schema_version='unknown')
  self.assertEqual(app.report_status(unknown,app.report_evidence_hash(facts,'weekly',unknown)),'EVIDENCE_NOT_VERIFIED')
 def test_known_bar_contradictions_are_rejected(self):
  self.assertEqual(app.narrative_rejection('The price did not approach the session low. '*5,'stop',{}),'contradicts_session_low')
  self.assertEqual(app.narrative_rejection('The low did not approach the prior low. '*5,'stop',{'low':359.25,'prev_session_low':376.2}),'contradicts_prior_low')
 def test_balanced_markdown_emphasis_can_end_a_complete_response(self):
  prefix='A complete observation about the session. '*5
  self.assertIsNone(app.narrative_rejection(prefix+'\n*All observations are based on facts.*','stop',{}))
  self.assertIsNone(app.narrative_rejection(prefix+'\n**The comparison is unavailable.**','stop',{}))
  self.assertEqual(app.narrative_rejection(prefix+'\n*An incomplete ending*','stop',{}),'empty_or_incomplete_text')
  self.assertEqual(app.narrative_rejection(prefix+'\nNo matching opener.*','stop',{}),'empty_or_incomplete_text')
 def test_v2_and_old_v1_registry(self):
  for v in ('daily','weekly'):
   self.assertEqual(app.active_prompt_version(v),v+'-prompt-v2')
   self.assertEqual(app.narrative_status({'prompt_version':v+'-prompt-v1'},v),'EARLIER VERSION')

if __name__=='__main__':unittest.main()
