"""Integration control on a disposable backup; set G3_TEST_DB to the six-story DB."""
import json,os,sqlite3,tempfile,unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
import app
SOURCE=Path(os.getenv('G3_TEST_DB','__missing__')).resolve()
@unittest.skipUnless(SOURCE.is_file(),'set G3_TEST_DB to the six-story review database')
class PilotIntegration(unittest.TestCase):
 def test_pilot_copy_preserves_old_reports_and_v2_saves_mock_responses(self):
  with tempfile.TemporaryDirectory() as t:
   db=Path(t)/'scratch.sqlite'
   with closing(sqlite3.connect(SOURCE.as_uri()+'?mode=ro',uri=True)) as a,closing(sqlite3.connect(db)) as b:a.backup(b)
   previous=app.DB;app.DB=str(db);self.addCleanup(setattr,app,'DB',previous)
   app.migrate_report_schema(str(db))
   with closing(sqlite3.connect(db)) as c, c:
    old=c.execute('select id,text from reports order by id').fetchall()
    self.assertEqual(len(old),6)
    c.execute("insert into reports(symbol,date,created,text,prompt_version) values('DIACABS','2099-01-01','test','FUTURE CANARY MUST NOT ENTER PROMPT','daily-prompt-v1')")
   existing,cached,avoid=app.snapshot_inputs('DIACABS','2026-11-25','2026-11-25')
   self.assertEqual(cached['evidence_schema_version'],app.LEGACY_EVIDENCE_SCHEMA)
   self.assertEqual(app.report_status(cached,app.report_evidence_hash(existing,'daily',cached)),'CURRENT')
   self.assertFalse(any('FUTURE CANARY' in x for x in avoid))
   with closing(sqlite3.connect(db)) as c, c:c.execute("delete from reports where date='2099-01-01'")
   ref={x['id']:x for x in json.loads((Path(__file__).resolve().parent/'G3_RESEARCH_REFERENCE.json').read_text(encoding='utf-8'))['cases']}
   for ident,day,key,view in [('09','2026-11-25','2026-11-25','daily'),('10','2026-11-20','WEEK:2026-11-16','weekly')]:
    facts,_,_=app.snapshot_inputs('DIACABS',day,key)
    self.assertEqual(app.evidence_hash(facts,view,schema=app.LEGACY_EVIDENCE_SCHEMA),ref[ident]['current_evidence_sha256'])
   raw={'choices':[{'message':{'content':('The close is described using the available evidence. The prior twenty-session comparisons are unavailable. '*2)},'finish_reason':'stop'}],'usage':{'completion_tokens':52}}
   with patch.dict(os.environ,{'GROQ_API_KEY':'synthetic'}),patch.object(app,'call_groq',return_value=('groq',raw)):
    app.get_report('DIACABS','2026-11-25',True)
    app.make_week_conclusion('DIACABS','2026-11-16','2026-11-20',True)
   with closing(sqlite3.connect(db)) as c, c:
    self.assertEqual(c.execute('select id,text from reports where id<=6 order by id').fetchall(),old)
    rows=c.execute('select prompt_version,finish_reason,provider_attempt_id from reports where id>6 order by id').fetchall()
    self.assertEqual([x[0] for x in rows],['daily-prompt-v2','weekly-prompt-v2'])
    self.assertTrue(all(x[1]=='stop' and x[2] for x in rows))
    self.assertEqual(c.execute('select count(*) from narrative_attempts').fetchone()[0],2)
if __name__=='__main__':unittest.main()
