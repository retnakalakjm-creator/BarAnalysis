"""Reproduce the Markdown false rejection and recover without a provider call."""
import json,os,shutil,sqlite3,sys,tempfile,unittest
import requests
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
import app,run_g3_v2_review as R,recover_g3_v2_case01_markdown as recovery
SOURCE=Path(os.environ.get('G3_TEST_REVIEW_DIR','__missing__')).resolve()
@unittest.skipUnless(SOURCE.is_dir(),'set G3_TEST_REVIEW_DIR to the retained six-story review directory')
class MarkdownRecovery(unittest.TestCase):
 def test_original_attempt_preserved_and_recovered_without_provider(self):
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);kit=root/'kit';kit.mkdir();manifest=R.read_json(R.ROOT/'G3_V2_MANIFEST.json')
   for name in list(manifest['files'])+['G3_V2_MANIFEST.json']:
    p=kit/name;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(R.ROOT/name,p)
   original_cwd=os.getcwd();original_db=app.DB;os.chdir(root)
   try:
    tail=recovery.ENDING;body='A'*(recovery.EXPECTED_LENGTH-len(tail)-1)+'\n'+tail
    self.assertEqual(len(body.strip()),recovery.EXPECTED_LENGTH)
    calls=[]
    def provider(system,prompt):
     calls.append(1);text=('A complete synthetic observation. '*6) if len(calls)==1 else body
     return ('groq',{'choices':[{'message':{'content':text},'finish_reason':'stop'}],'usage':{'completion_tokens':123}})
    old_guard=lambda text:text.rstrip()[-1:] in '.!?'
    with patch.object(R,'ROOT',kit),patch.object(app,'complete_narrative_ending',side_effect=old_guard),patch.dict(os.environ,{'GROQ_API_KEY':'synthetic'}),patch.object(app,'call_groq',side_effect=provider),patch.object(sys,'argv',['runner','--from-dir',str(SOURCE),'--generate']):
     self.assertEqual(R.main(),1)
    source=next(root.glob('G3_V2_Review_*'));state=R.read_json(source/'v2_state.json')
    self.assertEqual((state['phase'],state['case'],state['completed_count']),('INSPECT','01',1));self.assertEqual(len(calls),2)
    # Simulate the original v2 manifest recorded before this guard correction.
    pre=R.read_json(source/'v2_preflight.json');pre['manifest']=R.read_json(kit/'G3_V2_ORIGINAL_MANIFEST.json');R.write(source/'v2_preflight.json',pre)
    before=R.fingerprint(source)
    # Mutated text must fail closed, not be silently accepted.
    bad=root/'bad';shutil.copytree(source,bad)
    with closing(sqlite3.connect(bad/'application_working_copy.sqlite')) as c, c:
     raw=json.loads(c.execute('SELECT raw_response FROM narrative_attempts WHERE id=2').fetchone()[0]);raw['choices'][0]['message']['content']=body[:-1]
     c.execute('UPDATE narrative_attempts SET raw_response=? WHERE id=2',(json.dumps(raw),))
    with patch.object(R,'ROOT',kit),patch.object(recovery,'EXPECTED_FAILED_PROMPT',state['prompt_hash']),patch.object(app,'call_groq',side_effect=AssertionError('no provider call')),patch.object(sys,'argv',['recover','--from-dir',str(bad)]):
     with self.assertRaisesRegex(R.Stop,'does not match the inspected'):recovery.main()
    with patch.object(R,'ROOT',kit),patch.object(recovery,'EXPECTED_FAILED_PROMPT',state['prompt_hash']),patch.object(app,'call_groq',side_effect=AssertionError('no provider call')) as provider,patch.object(sys,'argv',['recover','--from-dir',str(source)]):
     self.assertEqual(recovery.main(),0);provider.assert_not_called()
    out=next(root.glob('G3_V2_Recovery_*'));stories=R.read_json(out/'v2_stories.json');checkpoint=R.read_json(out/'v2_state.json');audit=R.read_json(out/'v2_recovery_audit.json')
    self.assertEqual([x['case'] for x in stories],['08','01']);self.assertEqual(checkpoint,{'phase':'READY','completed_count':2})
    self.assertFalse(stories[1]['recovery']['provider_request_made']);self.assertFalse(audit['provider_request_made'])
    with closing(sqlite3.connect(out/'application_working_copy.sqlite')) as c:
     rows=c.execute('SELECT id,status,raw_response FROM narrative_attempts ORDER BY id').fetchall()
    self.assertEqual([r[1] for r in rows],['accepted','empty_or_incomplete_text','accepted']);self.assertEqual(rows[1][2],rows[2][2])
    self.assertEqual(R.fingerprint(source),before)
    # Normal preflight admits the recovered copy without any provider call.
    with patch.object(R,'ROOT',kit),patch.object(app,'call_groq',side_effect=AssertionError('no provider call')) as provider,patch.object(sys,'argv',['runner','--from-dir',str(out)]):
     self.assertEqual(R.main(),0);provider.assert_not_called()
    # A later continuation starts with Case 10 and carries the recovery audit.
    response=requests.Response();response.status_code=429;response.headers['Retry-After']='0';response._content=b'{"error":"mock limit"}'
    with patch.object(R,'ROOT',kit),patch.dict(os.environ,{'GROQ_API_KEY':'synthetic'}),patch.object(app,'call_groq',side_effect=requests.HTTPError('mock',response=response)) as provider,patch.object(sys,'argv',['runner','--from-dir',str(out),'--generate','--max-429-retries','0']):
     self.assertEqual(R.main(),1);self.assertEqual(provider.call_count,1)
    continuation=next(x for x in root.glob('G3_V2_Review_*') if x!=source)
    self.assertEqual(R.read_json(continuation/'v2_state.json')['case'],'10')
    self.assertEqual(R.read_json(continuation/'v2_recovery_audit.json'),audit)
    self.assertEqual([x['case'] for x in R.read_json(continuation/'v2_stories.json')],['08','01'])
   finally:os.chdir(original_cwd);app.DB=original_db
if __name__=='__main__':unittest.main()
