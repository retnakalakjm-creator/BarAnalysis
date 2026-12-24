"""Frozen G3 v2 review runner. It only writes disposable review copies.

Preflight makes no provider call. Pass --generate for the frozen seven cases.
A definite 429 can be retried; ambiguous outcomes always require inspection.
"""
import argparse, hashlib, json, math, os, sqlite3, sys, tempfile, time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from uuid import uuid4
import app
import state_engine

ROOT=Path(__file__).resolve().parent
CASES=[('08','2026-11-03','daily',None),('01','2026-11-16','daily',None),
       ('10','2026-11-20','weekly','2026-11-16'),('09','2026-11-25','daily',None),
       ('06','2026-11-27','weekly','2026-11-23'),('02','2026-12-02','daily',None),
       ('03','2026-12-03','daily',None)]
ORIGINAL_DB_SHA='d2f697f3426302aff44486a1cb3b4688ce1531429b577c54452d022a97a6e273'
ORIGINAL_CASE08_SHA='70cab38dd0da5295af9f3693de8e95c4e4c94f1016ac165d75f93f334827c3b7'
MAX_WAIT=30
class Stop(RuntimeError):pass

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def canonical(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def fingerprint(path):
 names=('application_working_copy.sqlite','application_working_copy.sqlite-wal','story_instances.json','resume_state.json','run_status.json','provider_trace.json','prior_provider_trace_sanitized.json','resume_provenance.json','original_run_status.json','v1_stories.json','v1_source_state.json','v2_stories.json','v2_state.json','v2_preflight.json','v2_recovery_audit.json')
 return hashlib.sha256(canonical([(n,sha(path/n) if (path/n).is_file() else None) for n in names]).encode()).hexdigest()
def write(path,value):
 temp=path.with_name(path.name+'.tmp')
 with temp.open('w',encoding='utf8',newline='\n') as f:
  json.dump(value,f,ensure_ascii=False,indent=2,allow_nan=False);f.write('\n');f.flush();os.fsync(f.fileno())
 os.replace(temp,path)
def backup(src,dst):
 with closing(sqlite3.connect(src.resolve().as_uri()+'?mode=ro',uri=True)) as a,closing(sqlite3.connect(dst)) as b:a.backup(b)
def read_json(path):return json.loads(path.read_text(encoding='utf8'))
def check_manifest():
 manifest=read_json(ROOT/'G3_V2_MANIFEST.json')
 for name,digest in manifest['files'].items():
  p=(ROOT/name).resolve()
  if not p.is_relative_to(ROOT) or not p.is_file() or sha(p)!=digest:raise Stop('Frozen v2 input mismatch: '+name)
 if state_engine.RULES['version']!='3g':raise Stop('Unexpected state-engine rules version.')
 if (app.active_prompt_version('daily'),app.active_prompt_version('weekly'))!=('daily-prompt-v2','weekly-prompt-v2'):raise Stop('Unexpected prompt versions.')
 if app.EVIDENCE_SCHEMA_VERSION!='story-evidence-v2':raise Stop('Unexpected evidence schema.')
 return manifest

def retry_delay(header,attempt):
 if not header:return float(2**attempt)
 try:seconds=float(header)
 except (TypeError,ValueError):
  try:
   stamp=parsedate_to_datetime(header)
   if stamp.tzinfo is None:raise ValueError('timezone required')
   seconds=max(0.,(stamp-datetime.now(timezone.utc)).total_seconds())
  except (ValueError,TypeError,OverflowError):raise Stop('Unrecognized retry time; inspect before continuing.') from None
 if not math.isfinite(seconds) or seconds<0 or seconds>31536000:raise Stop('Invalid provider retry time; inspect before continuing.')
 return seconds

def attempt_matches(c,row):
 attempt=c.execute('SELECT status,prompt_hash,finish_reason,provider,raw_response,usage_json FROM narrative_attempts WHERE id=?',(row['provider_attempt_id'],)).fetchone()
 if not attempt or (attempt['status'],attempt['prompt_hash'],attempt['finish_reason'])!=('accepted',row['prompt_hash'],row['finish_reason']):return None
 try:
  raw=json.loads(attempt['raw_response']);text,finish,_=app.provider_response(attempt['provider'],raw)
  if not isinstance(text,str) or app.scrub(text.strip())!=row['text'] or finish!=row['finish_reason']:return None
  json.loads(attempt['usage_json'])
 except (AttributeError,KeyError,IndexError,TypeError,ValueError):return None
 return attempt

def read_source(source,db,refs):
 v2=(source/'v2_state.json').exists()
 v1=read_json(source/('v1_stories.json' if v2 else 'story_instances.json'))
 if len(v1)!=6 or [x['case'] for x in v1]!=[x[0] for x in CASES[:6]]:raise Stop('The six original v1 stories do not match the frozen cases.')
 if hashlib.sha256(canonical(v1[0]).encode()).hexdigest()!=ORIGINAL_CASE08_SHA:raise Stop('Original Case 08 record differs.')
 if not v2:
  state=read_json(source/'resume_state.json')
  status=read_json(source/'run_status.json')
  wal=source/'application_working_copy.sqlite-wal'
  if wal.exists() and wal.stat().st_size:raise Stop('Original source has an unreviewed WAL; inspect before continuing.')
  if (sha(source/'application_working_copy.sqlite')!=ORIGINAL_DB_SHA or state.get('phase')!='UNCERTAIN' or state.get('case')!='03' or state.get('completed_count')!=6 or status.get('status')!='STOPPED' or status.get('case')!='03' or status.get('message')!='Provider returned no usable text; inspect before retrying.'):
   raise Stop('Original v1 source differs from the reviewed six-story snapshot.')
  saved=[]
 else:
  state=read_json(source/'v2_state.json');saved=read_json(source/'v2_stories.json')
  if state.get('phase') not in ('READY','RATE_LIMITED','COMPLETE') or state.get('completed_count')!=len(saved):raise Stop('Prior v2 attempt may have completed; inspect before retrying.')
  if state['phase']=='COMPLETE' and len(saved)!=len(CASES):raise Stop('Complete checkpoint has the wrong case count.')
  if state['phase']=='RATE_LIMITED':
   try:until=datetime.fromisoformat(state['not_before_utc'])
   except (KeyError,ValueError,TypeError):raise Stop('Rate-limit checkpoint is invalid.') from None
   if until.tzinfo is None:raise Stop('Rate-limit checkpoint has no timezone.')
   now=datetime.now(timezone.utc)
   if now<until:raise Stop('Rate limit wait has not elapsed; wait at least '+str(math.ceil((until-now).total_seconds()))+' seconds.')
   if len(saved)>=len(CASES) or state.get('case')!=CASES[len(saved)][0] or not state.get('prompt_hash'):
    raise Stop('Rate-limit checkpoint does not identify the next case.')
  if [x['case'] for x in saved]!=[x[0] for x in CASES[:len(saved)]]:raise Stop('Saved v2 stories are not a frozen-case prefix.')
 with closing(sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True)) as c:
  c.row_factory=sqlite3.Row
  rows=c.execute('SELECT * FROM reports ORDER BY id').fetchall()
  if len(rows)!=len(v1)+len(saved):raise Stop('Report rows and saved story records do not agree.')
  for story,row,case in zip(v1,rows,CASES):
   ident,day,view,week=case;key='WEEK:'+week if week else day
   if (row['id']!=story['report_id'] or row['symbol']!='DIACABS' or story.get('symbol')!='DIACABS' or story.get('effective_cutoff')!=day or story.get('view')!=view or row['date']!=key or row['text']!=story['prose'] or row['created']!=story['created_utc'] or story['rules_version']!='3g' or row['prompt_hash']!=story['prompt_hash'] or row['evidence_hash']!=story['evidence_hash'] or row['evidence_hash']!=refs[ident]['current_evidence_sha256'] or row['evidence_schema_version']!=app.LEGACY_EVIDENCE_SCHEMA or row['prompt_version']!=story['prompt_version'] or row['generation_input_changed']!=0):raise Stop('An original v1 report differs: '+ident)
  for story,row,case in zip(saved,rows[len(v1):],CASES):
   ident,day,view,week=case;key='WEEK:'+week if week else day
   attempt=attempt_matches(c,row)
   if (row['id']!=story['report_id'] or row['symbol']!='DIACABS' or story.get('symbol')!='DIACABS' or story.get('effective_cutoff')!=day or story.get('view')!=view or story.get('rules_version')!='3g' or row['date']!=key or row['text']!=story['prose'] or row['created']!=story.get('created_utc') or row['prompt_hash']!=story['prompt_hash'] or row['evidence_hash']!=story['evidence_hash'] or row['evidence_schema_version']!=app.EVIDENCE_SCHEMA_VERSION or story.get('evidence_schema_version')!=row['evidence_schema_version'] or row['prompt_version']!=view+'-prompt-v2' or story.get('prompt_version')!=row['prompt_version'] or story.get('finish_reason')!=row['finish_reason'] or story.get('provider_attempt_id')!=row['provider_attempt_id'] or row['generation_input_changed']!=0 or not attempt or story.get('provider')!=attempt['provider'] or story.get('usage')!=json.loads(attempt['usage_json'])):raise Stop('A saved v2 report differs: '+ident)
  if v2 and state['phase']=='RATE_LIMITED':
   last=c.execute('SELECT status,http_status,prompt_hash FROM narrative_attempts ORDER BY id DESC LIMIT 1').fetchone()
   if not last or tuple(last)!=('http_error',429,state['prompt_hash']):raise Stop('Rate-limit checkpoint has no matching 429 response.')
 return v1,saved,state

def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--from-dir',required=True);parser.add_argument('--generate',action='store_true');parser.add_argument('--max-429-retries',type=int,choices=range(4),default=3);args=parser.parse_args()
 manifest=check_manifest();refs={x['id']:x for x in read_json(ROOT/'G3_RESEARCH_REFERENCE.json')['cases']}
 source=Path(args.from_dir).expanduser().resolve();source_db=source/'application_working_copy.sqlite'
 if not source.is_dir() or not source_db.is_file():raise Stop('Source review folder or database is missing.')
 initial=fingerprint(source)
 with tempfile.TemporaryDirectory(prefix='g3_v2_preflight_') as temp:
  staged=Path(temp)/'preflight.sqlite';backup(source_db,staged);app.migrate_report_schema(str(staged))
  v1,saved,state=read_source(source,staged,refs);app.DB=str(staged)
  checks=[]
  for ident,day,view,week in CASES:
   key='WEEK:'+week if week else day;facts,_,_=app.snapshot_inputs('DIACABS',day,key)
   old_hash=app.evidence_hash(facts,view,schema=app.LEGACY_EVIDENCE_SCHEMA)
   if old_hash!=refs[ident]['current_evidence_sha256']:raise Stop('Frozen v1 evidence differs for case '+ident)
   if week and facts['wk_status']!='complete':raise Stop('Weekly case is not complete: '+ident)
   checks.append({'case':ident,'cutoff':day,'view':view,'v1_evidence_hash':old_hash,'v2_evidence_hash':app.evidence_hash(facts,view)})
  for x in saved:
   if x['evidence_hash']!=next(k['v2_evidence_hash'] for k in checks if k['case']==x['case']):raise Stop('Saved v2 evidence no longer matches: '+x['case'])
  if state.get('phase')=='RATE_LIMITED':
   ident,day,view,week=CASES[len(saved)];key='WEEK:'+week if week else day
   facts,_,avoid=app.snapshot_inputs('DIACABS',day,key)
   if week:
    context={k:v for k,v in facts.items() if k.startswith('wk_')};context['story_evidence']=facts['story_evidence']
    current_prompt=app.prompt_hash(app.WEEKLY_SYSTEM,app.build_prompt('DIACABS',context,[],list(context)))
   else:current_prompt=app.prompt_hash(app.SYSTEM,app.build_prompt('DIACABS',facts,avoid,list(app.PROMPT_KEYS)))
   if current_prompt!=state['prompt_hash']:raise Stop('The rate-limited prompt has changed; inspect before retrying.')
  if fingerprint(source)!=initial:raise Stop('Source changed during preflight.')
  print('Preflight passed:',len(v1),'v1 stories preserved;',len(saved),'v2 stories saved;',len(CASES)-len(saved),'v2 cases unfinished.')
  if not args.generate:return 0
  if len(saved)==len(CASES):print('All v2 cases are already saved.');return 0
  if not os.getenv('GROQ_API_KEY','').strip():raise Stop('GROQ_API_KEY is not configured; no provider called.')
  output=Path.cwd()/('G3_V2_Review_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid4().hex[:8])
  guards=ROOT/'.g3_v2_guards';guards.mkdir(exist_ok=True);guard=guards/(hashlib.sha256(canonical([str(source),initial]).encode()).hexdigest()+'.json')
  try:
   with guard.open('x',encoding='utf8') as f:json.dump({'source':source.name,'output':str(output)},f);f.flush();os.fsync(f.fileno())
  except FileExistsError:raise Stop('This source was already used; inspect its v2 continuation before retrying.') from None
  output.mkdir();db=output/'application_working_copy.sqlite';backup(staged,db);app.DB=str(db)
  original_state=(read_json(source/'v1_source_state.json') if (source/'v1_source_state.json').exists() else
                  {'resume_state':read_json(source/'resume_state.json'),'run_status':read_json(source/'run_status.json'),
                   'provider_trace':read_json(source/'provider_trace.json')})
  for name in ('prior_provider_trace_sanitized.json','resume_provenance.json','original_run_status.json'):
   if name not in original_state and (source/name).exists():original_state[name]=read_json(source/name)
  write(output/'v1_stories.json',v1);write(output/'v1_source_state.json',original_state);write(output/'v2_stories.json',saved);write(output/'v2_preflight.json',{'manifest':manifest,'source_directory_name':source.name,'source_fingerprint':initial,'checks':checks,'rules_version':'3g'})
  if (source/'v2_recovery_audit.json').exists():write(output/'v2_recovery_audit.json',read_json(source/'v2_recovery_audit.json'))
  write(output/'v2_state.json',{'phase':'READY','completed_count':len(saved)})
  for ident,day,view,week in CASES[len(saved):]:
   key='WEEK:'+week if week else day
   facts,_,avoid=app.snapshot_inputs('DIACABS',day,key)
   if week:
    context={k:v for k,v in facts.items() if k.startswith('wk_')};context['story_evidence']=facts['story_evidence'];system=app.WEEKLY_SYSTEM;prompt=app.build_prompt('DIACABS',context,[],list(context))
   else:system=app.SYSTEM;prompt=app.build_prompt('DIACABS',facts,avoid,list(app.PROMPT_KEYS))
   ph=app.prompt_hash(system,prompt);expected=next(x['v2_evidence_hash'] for x in checks if x['case']==ident)
   for attempt_number in range(args.max_429_retries+1):
    with closing(sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True)) as c:
     before_report=c.execute('SELECT coalesce(max(id),0) FROM reports').fetchone()[0];before_attempt=c.execute('SELECT coalesce(max(id),0) FROM narrative_attempts').fetchone()[0]
    write(output/'v2_state.json',{'phase':'IN_FLIGHT','case':ident,'completed_count':len(saved),'prompt_hash':ph})
    try:
     text=app.make_week_conclusion('DIACABS',week,day,True) if week else app.get_report('DIACABS',day,True)[0]
    except Exception:
     with closing(sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True)) as c:
      report_count=c.execute('SELECT count(*) FROM reports WHERE id>?',(before_report,)).fetchone()[0]
      attempts=c.execute('SELECT status,http_status,retry_after,prompt_hash FROM narrative_attempts WHERE id>? ORDER BY id',(before_attempt,)).fetchall()
     if report_count==0 and len(attempts)==1 and attempts[0][0]=='http_error' and attempts[0][1]==429 and attempts[0][3]==ph:
      try:delay=retry_delay(attempts[0][2],attempt_number)
      except Stop:
       write(output/'v2_state.json',{'phase':'INSPECT','case':ident,'completed_count':len(saved),'prompt_hash':ph});print('Invalid retry instruction; inspect:',output);return 1
      until=(datetime.now(timezone.utc)+timedelta(seconds=delay)).isoformat()
      write(output/'v2_state.json',{'phase':'RATE_LIMITED','case':ident,'completed_count':len(saved),'prompt_hash':ph,'not_before_utc':until})
      if attempt_number==args.max_429_retries or delay>MAX_WAIT:
       print('Rate limited; wait at least',math.ceil(delay),'seconds (not before',until,'). Resume from:',output);return 1
      print('Rate limited on case',ident,'— waiting',math.ceil(delay),'seconds.');time.sleep(delay);continue
     write(output/'v2_state.json',{'phase':'INSPECT','case':ident,'completed_count':len(saved),'prompt_hash':ph})
     print('Provider or save outcome requires inspection; do not retry automatically:',output);return 1
    with closing(sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True)) as c:
     c.row_factory=sqlite3.Row;rows=c.execute('SELECT * FROM reports WHERE id>? ORDER BY id',(before_report,)).fetchall()
     if len(rows)!=1:print('Unexpected report count; inspect:',output);return 1
     row=rows[0];attempt=attempt_matches(c,row)
     if (row['text']!=text or row['date']!=key or row['prompt_version']!=view+'-prompt-v2' or row['evidence_schema_version']!=app.EVIDENCE_SCHEMA_VERSION or row['evidence_hash']!=expected or row['prompt_hash']!=ph or row['generation_input_changed']!=0 or not attempt):
      print('Saved report validation failed; inspect:',output);return 1
     saved.append({'case':ident,'symbol':'DIACABS','effective_cutoff':day,'view':view,'rules_version':'3g','report_id':row['id'],'created_utc':row['created'],'prompt_version':row['prompt_version'],'prompt_hash':row['prompt_hash'],'evidence_hash':row['evidence_hash'],'evidence_schema_version':row['evidence_schema_version'],'finish_reason':row['finish_reason'],'provider':attempt['provider'],'usage':json.loads(attempt['usage_json']),'provider_attempt_id':row['provider_attempt_id'],'prose':text,'reviewer':'NOT_YET_REVIEWED','criteria':{k:'NOT_REVIEWED' for k in ('withheld_comparison','available_comparisons','no_hindsight','no_invented_figures','no_invented_lifecycle')}})
    write(output/'v2_stories.json',saved);write(output/'v2_state.json',{'phase':'READY','completed_count':len(saved)});print('Saved case',ident,'— review pending.')
    break
  write(output/'v2_state.json',{'phase':'COMPLETE','completed_count':len(saved)});print('All seven v2 cases saved; review pending. Output:',output);return 0

if __name__=='__main__':
 try:sys.exit(main())
 except (Stop,OSError,sqlite3.Error,ValueError,KeyError) as exc:print('Stopped:',str(exc));sys.exit(2)
