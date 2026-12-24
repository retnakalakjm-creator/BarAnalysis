"""Reinspect the captured Case 01 response without calling a provider.

The source remains unchanged. This narrow recovery only accepts the reviewed
INSPECT checkpoint and a complete final sentence in balanced Markdown italics.
"""
import argparse,hashlib,json,os,shutil,sqlite3,sys,tempfile
from contextlib import closing
from datetime import datetime,timezone
from pathlib import Path
from uuid import uuid4
import app
import run_g3_v2_review as R

EXPECTED_FAILED_PROMPT='df34d958aeaa0f4781884adb51d56c5115fa49efb7f4dcbb5dfb00df7fd5d12f'
EXPECTED_LENGTH=1463
ENDING='*All observations are based solely on the supplied facts; any missing or withheld metrics are noted as unavailable.*'


def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--from-dir',required=True);args=parser.parse_args()
 manifest=R.check_manifest();original_manifest=R.read_json(R.ROOT/'G3_V2_ORIGINAL_MANIFEST.json')
 source=Path(args.from_dir).expanduser().resolve();db_source=source/'application_working_copy.sqlite'
 if not source.is_dir() or not db_source.is_file():raise R.Stop('Source review folder or database is missing.')
 original=R.fingerprint(source);state=R.read_json(source/'v2_state.json')
 if (state.get('phase')!='INSPECT' or state.get('case')!='01' or state.get('completed_count')!=1 or state.get('prompt_hash')!=EXPECTED_FAILED_PROMPT):raise R.Stop('Checkpoint is not the reviewed Case 01 attempt.')
 previous_preflight=R.read_json(source/'v2_preflight.json')
 if previous_preflight.get('manifest')!=original_manifest:raise R.Stop('Source was not created with the reviewed original v2 files.')
 refs={x['id']:x for x in R.read_json(R.ROOT/'G3_RESEARCH_REFERENCE.json')['cases']}
 # The staging directory is next to the destination, so final promotion is a
 # same-filesystem rename. No source file is changed and no provider is called.
 with tempfile.TemporaryDirectory(prefix='.g3_v2_recovery_',dir=str(Path.cwd())) as temp:
  staged=Path(temp)/'review';staged.mkdir();db=staged/'application_working_copy.sqlite';R.backup(db_source,db)
  for name in ('v1_stories.json','v1_source_state.json','v2_stories.json','v2_preflight.json'):
   shutil.copyfile(source/name,staged/name)
  # Only the scratch checkpoint is normalized for independent validation.
  # The original INSPECT checkpoint is preserved in the recovery audit below.
  R.write(staged/'v2_state.json',{'phase':'READY','completed_count':1})
  v1,saved,_=R.read_source(staged,db,refs)
  if len(v1)!=6 or len(saved)!=1 or saved[0]['case']!='08':raise R.Stop('Prior saved story set is not the reviewed v2 prefix.')
  app.DB=str(db)
  with closing(sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True)) as c:
   c.row_factory=sqlite3.Row
   attempts=c.execute('SELECT * FROM narrative_attempts ORDER BY id').fetchall()
   if len(attempts)!=2:raise R.Stop('Provider attempt count differs; inspect manually.')
   old=attempts[-1]
   if (old['id']!=2 or old['provider']!='groq' or old['status']!='empty_or_incomplete_text' or old['finish_reason']!='stop' or old['prompt_hash']!=EXPECTED_FAILED_PROMPT or old['http_status'] is not None):raise R.Stop('Captured provider attempt differs; inspect manually.')
   raw_text=old['raw_response'];raw=json.loads(raw_text)
   text,finish,usage=app.provider_response('groq',raw)
   if not isinstance(text,str) or finish!='stop' or json.loads(old['usage_json'])!=usage:raise R.Stop('Response or usage metadata does not match its recorded attempt.')
   if len(text.strip())!=EXPECTED_LENGTH or not text.rstrip().endswith(ENDING):raise R.Stop('Captured text does not match the inspected Markdown ending.')
   original_created=old['created']
  facts,_,avoid=app.snapshot_inputs('DIACABS','2026-11-16','2026-11-16')
  prompt=app.build_prompt('DIACABS',facts,avoid,list(app.PROMPT_KEYS))
  if app.prompt_hash(app.SYSTEM,prompt)!=EXPECTED_FAILED_PROMPT:raise R.Stop('Reconstructed prompt differs from the captured request.')
  if app.evidence_hash(facts,'daily',schema=app.LEGACY_EVIDENCE_SCHEMA)!=refs['01']['current_evidence_sha256']:raise R.Stop('Frozen v1 evidence differs for Case 01.')
  expected=next(x['v2_evidence_hash'] for x in previous_preflight['checks'] if x['case']=='01')
  if app.evidence_hash(facts,'daily')!=expected:raise R.Stop('V2 evidence differs from the captured request.')
  reason=app.narrative_rejection(text,finish,facts)
  if reason is not None:raise R.Stop('Response still fails the updated guard: '+reason)
  # Append a reinspection record. The original rejected row is never changed.
  new_attempt=app.record_narrative_attempt('groq',EXPECTED_FAILED_PROMPT,raw,finish,usage,'accepted',raw_text=raw_text)
  narrative=app.AcceptedNarrative(app.scrub(text.strip()),finish,new_attempt)
  result=app.save_generated_report('DIACABS','2026-11-16','2026-11-16',narrative,expected,'daily-prompt-v2',EXPECTED_FAILED_PROMPT)
  if result!='CURRENT':raise R.Stop('Evidence changed during recovery; inspect manually.')
  with closing(sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True)) as c:
   c.row_factory=sqlite3.Row;rows=c.execute('SELECT * FROM reports ORDER BY id DESC LIMIT 1').fetchall();row=rows[0]
   attempt=R.attempt_matches(c,row)
   original_row=c.execute('SELECT status,raw_response FROM narrative_attempts WHERE id=2').fetchone()
   if not attempt or original_row['status']!='empty_or_incomplete_text' or original_row['raw_response']!=raw_text or row['date']!='2026-11-16' or row['generation_input_changed']!=0:raise R.Stop('Recovered report verification failed.')
   saved.append({'case':'01','symbol':'DIACABS','effective_cutoff':'2026-11-16','view':'daily','rules_version':'3g','report_id':row['id'],'created_utc':row['created'],'prompt_version':row['prompt_version'],'prompt_hash':row['prompt_hash'],'evidence_hash':row['evidence_hash'],'evidence_schema_version':row['evidence_schema_version'],'finish_reason':row['finish_reason'],'provider':attempt['provider'],'usage':json.loads(attempt['usage_json']),'provider_attempt_id':row['provider_attempt_id'],'prose':str(narrative),'reviewer':'NOT_YET_REVIEWED','criteria':{k:'NOT_REVIEWED' for k in ('withheld_comparison','available_comparisons','no_hindsight','no_invented_figures','no_invented_lifecycle')},'recovery':{'original_attempt_id':2,'provider_request_made':False,'reason':'Balanced Markdown emphasis after terminal punctuation'}})
  audit={'created_utc':datetime.now(timezone.utc).isoformat(),'source_directory_name':source.name,'source_fingerprint':original,'original_checkpoint':state,'original_attempt_id':2,'original_attempt_created_utc':original_created,'original_status':'empty_or_incomplete_text','reinspection_attempt_id':new_attempt,'provider_request_made':False,'reason':'Balanced Markdown emphasis after terminal punctuation; not a grounding approval.','prompt_hash':EXPECTED_FAILED_PROMPT,'evidence_hash':expected,'original_manifest':original_manifest,'reinspection_manifest':manifest}
  R.write(staged/'v2_stories.json',saved);R.write(staged/'v2_recovery_audit.json',audit);R.write(staged/'v2_state.json',{'phase':'READY','completed_count':2})
  # The normal v2 preflight verifies every frozen case and all saved rows.
  previous_argv=sys.argv
  try:
   sys.argv=[previous_argv[0],'--from-dir',str(staged)]
   if R.main()!=0:raise R.Stop('Recovered copy did not pass v2 preflight.')
  finally:sys.argv=previous_argv
  if R.fingerprint(source)!=original:raise R.Stop('Source changed during recovery; inspect before continuing.')
  output=Path.cwd()/('G3_V2_Recovery_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid4().hex[:8])
  guards=R.ROOT/'.g3_v2_recovery_guards';guards.mkdir(exist_ok=True)
  guard=guards/(hashlib.sha256(R.canonical([str(source),original]).encode()).hexdigest()+'.json')
  try:
   with guard.open('x',encoding='utf8') as f:json.dump({'source':source.name,'output':str(output)},f);f.flush();os.fsync(f.fileno())
  except FileExistsError:raise R.Stop('A recovery for this source already exists; inspect the prior recovery.') from None
  os.replace(staged,output)
  print('Recovered Case 01 without a provider call. Review is still pending.')
  print('Recovery copy ready:',output)
  print('Original source and original rejected attempt remain unchanged.')
  return 0

if __name__=='__main__':
 try:sys.exit(main())
 except (R.Stop,OSError,sqlite3.Error,ValueError,KeyError,StopIteration) as exc:print('Stopped:',str(exc));sys.exit(2)
