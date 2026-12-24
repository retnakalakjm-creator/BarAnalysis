"""V2 review runner safety: synthetic providers only, immutable source folder."""
import json,os,shutil,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import requests
import app,run_g3_v2_review as R
SOURCE=Path(os.environ.get('G3_TEST_REVIEW_DIR','__missing__')).resolve()

def response(text):
 return ('groq',{'choices':[{'message':{'content':text},'finish_reason':'stop'}],'usage':{'completion_tokens':3}})

def limit():
 r=requests.Response();r.status_code=429;r.headers['Retry-After']='0';r._content=b'{"error":"limited"}'
 return requests.HTTPError('mock-only',response=r)

@unittest.skipUnless(SOURCE.is_dir(),'set G3_TEST_REVIEW_DIR to the retained six-story review directory')
class RunnerSafety(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
  self.kit=self.root/'kit';self.kit.mkdir();manifest=R.read_json(R.ROOT/'G3_V2_MANIFEST.json')
  for name in list(manifest['files'])+['G3_V2_MANIFEST.json']:
   dst=self.kit/name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(R.ROOT/name,dst)
  self.old_cwd=os.getcwd();os.chdir(self.root);self.addCleanup(os.chdir,self.old_cwd)
  self.original_db=app.DB;self.addCleanup(setattr,app,'DB',self.original_db)
  p=patch.object(R,'ROOT',self.kit);p.start();self.addCleanup(p.stop)
  env=patch.dict(os.environ,{'GROQ_API_KEY':'mock-only'});env.start();self.addCleanup(env.stop)
  self.before=R.fingerprint(SOURCE);self.addCleanup(lambda:self.assertEqual(R.fingerprint(SOURCE),self.before))
 def run_from(self,source,*flags):
  import sys
  with patch.object(sys,'argv',['run_g3_v2_review.py','--from-dir',str(source),*flags]):return R.main()
 def test_preflight_never_calls_provider(self):
  with patch.object(app,'call_groq',side_effect=AssertionError('provider called')) as provider:
   self.assertEqual(self.run_from(SOURCE),0);provider.assert_not_called()
  self.assertFalse(list(self.root.glob('G3_V2_Review_*')))
 def test_rate_limit_resume_preserves_success_and_blocks_empty_retry(self):
  with patch.object(app,'call_groq',side_effect=limit()) as provider:
   self.assertEqual(self.run_from(SOURCE,'--generate','--max-429-retries','0'),1);self.assertEqual(provider.call_count,1)
  first=next(self.root.glob('G3_V2_Review_*'));self.assertEqual(R.read_json(first/'v2_state.json')['phase'],'RATE_LIMITED')
  R.write(first/'v2_recovery_audit.json',{'previous_attempt_id':2,'provider_request_made':False})
  first_before=R.fingerprint(first)
  with patch.object(app,'call_groq',side_effect=[response('Mock complete story. '*9),response('')]) as provider:
   self.assertEqual(self.run_from(first,'--generate'),1);self.assertEqual(provider.call_count,2)
  second=next(x for x in self.root.glob('G3_V2_Review_*') if x!=first)
  saved=R.read_json(second/'v2_stories.json');state=R.read_json(second/'v2_state.json')
  self.assertEqual([x['case'] for x in saved],['08']);self.assertEqual(state['phase'],'INSPECT');self.assertEqual(state['case'],'01')
  self.assertEqual(len(R.read_json(second/'v1_stories.json')),6);self.assertEqual(R.fingerprint(first),first_before)
  self.assertEqual(R.read_json(second/'v2_recovery_audit.json'),{'previous_attempt_id':2,'provider_request_made':False})
  with patch.object(app,'call_groq',side_effect=AssertionError('provider called')) as provider:
   with self.assertRaisesRegex(R.Stop,'may have completed'):self.run_from(second,'--generate')
   provider.assert_not_called()
  # On a synthetic copy, even a manually altered checkpoint cannot hide
  # tampering with the saved story's cutoff metadata.
  tampered=self.root/'tampered_v2';shutil.copytree(second,tampered)
  checkpoint=R.read_json(tampered/'v2_state.json');checkpoint['phase']='READY';R.write(tampered/'v2_state.json',checkpoint)
  records=R.read_json(tampered/'v2_stories.json');records[0]['effective_cutoff']='2026-11-04';R.write(tampered/'v2_stories.json',records)
  with patch.object(app,'call_groq',side_effect=AssertionError('provider called')) as provider:
   with self.assertRaisesRegex(R.Stop,'saved v2 report differs'):self.run_from(tampered,'--generate')
   provider.assert_not_called()
 def test_changed_v1_story_is_rejected(self):
  dest=self.root/'tampered';shutil.copytree(SOURCE,dest)
  p=dest/'story_instances.json';stories=R.read_json(p);stories[0]['prose']+=' changed';R.write(p,stories)
  with patch.object(app,'call_groq',side_effect=AssertionError('provider called')) as provider:
   with self.assertRaisesRegex(R.Stop,'Case 08 record differs'):self.run_from(dest,'--generate')
   provider.assert_not_called()
 def test_all_seven_complete_once_after_a_confirmed_429(self):
  calls=[]
  def provider(system,prompt):
   calls.append(app.prompt_hash(system,prompt))
   if len(calls)==1:raise limit()
   return response('Mock complete story. '*9)
  with patch.object(app,'call_groq',side_effect=provider):
   self.assertEqual(self.run_from(SOURCE,'--generate'),0)
   out=next(self.root.glob('G3_V2_Review_*'))
   saved=R.read_json(out/'v2_stories.json')
   self.assertEqual([x['case'] for x in saved],[x[0] for x in R.CASES])
   self.assertEqual(len(calls),8);self.assertEqual(calls[0],calls[1])
   self.assertEqual(R.read_json(out/'v2_state.json')['phase'],'COMPLETE')
   self.assertEqual(len(R.read_json(out/'v1_stories.json')),6)
   with self.assertRaisesRegex(R.Stop,'already used'):self.run_from(SOURCE,'--generate')
   self.assertEqual(len(calls),8)
 def test_long_retry_after_stops_and_blocks_an_early_resume(self):
  r=requests.Response();r.status_code=429;r.headers['Retry-After']='38';r._content=b'{"error":"limited"}'
  with patch.object(app,'call_groq',side_effect=requests.HTTPError('mock',response=r)) as provider, patch.object(R.time,'sleep',side_effect=AssertionError('must not sleep')):
   self.assertEqual(self.run_from(SOURCE,'--generate'),1);self.assertEqual(provider.call_count,1)
  out=next(self.root.glob('G3_V2_Review_*'));state=R.read_json(out/'v2_state.json')
  self.assertEqual(state['phase'],'RATE_LIMITED');self.assertTrue(state.get('not_before_utc'))
  with patch.object(app,'call_groq',side_effect=AssertionError('provider called')) as provider:
   with self.assertRaisesRegex(R.Stop,'wait has not elapsed'):self.run_from(out,'--generate')
   provider.assert_not_called()
 def test_invalid_retry_instruction_fails_closed(self):
  for value in ('invalid','-1','NaN'):
   with self.subTest(value=value),self.assertRaises(R.Stop):R.retry_delay(value,0)
if __name__=='__main__':unittest.main()
