"""G3 non-generation controls on a disposable retained research snapshot."""
import hashlib,os,re,shutil,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import app
PILOT=Path(__file__).resolve().parent/'DIACABS_EQ_Pilot_20261203'/'diacabs_eq_pilot.sqlite'

@unittest.skipUnless(PILOT.is_file(),'retained DIACABS pilot database not supplied')
class NonGeneration(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.original=hashlib.sha256(PILOT.read_bytes()).hexdigest();self.addCleanup(lambda:self.assertEqual(hashlib.sha256(PILOT.read_bytes()).hexdigest(),self.original))
  self.db=Path(self.tmp.name)/'copy.sqlite';shutil.copy2(PILOT,self.db)
  p=patch.object(app,'DB',str(self.db));p.start();self.addCleanup(p.stop)
  app.init_db();app.migrate_report_schema(str(self.db));self.client=app.app.test_client()
 def test_04_muhurat_static(self):
  with patch.object(app,'call_groq',side_effect=AssertionError('provider invoked')) as provider:
   response=self.client.get('/',query_string={'symbol':'DIACABS','date':'2026-11-08','regen':'1'})
  html=response.get_data(as_text=True)
  self.assertEqual(response.status_code,200);self.assertIn('Special trading session',html);self.assertIn('not comparable',html)
  report=re.search(r'<div class="report">(.*?)</div>',html,re.S)
  self.assertIsNotNone(report);self.assertNotRegex(report.group(1),r'\d+(?:\.\d+)?\s*[×x]');provider.assert_not_called()
 def test_05_and_07_incomplete_week_refuse_generation(self):
  for week in ('2026-11-02','2026-11-30'):
   with self.subTest(week=week),patch.object(app,'call_groq',side_effect=AssertionError('provider invoked')) as provider:
    get=self.client.get('/weekly',query_string={'symbol':'DIACABS','week':week})
    post=self.client.post('/weekly/generate',data={'symbol':'DIACABS','week':week,'mode':'regenerate'},follow_redirects=True)
    self.assertEqual(get.status_code,200);html=get.get_data(as_text=True);self.assertIn('not complete',html)
    self.assertRegex(html,r'<button name="mode" value="generate"\s+disabled')
    self.assertRegex(html,r'<button name="mode" value="regenerate"\s+disabled')
    self.assertIn('not complete',post.get_data(as_text=True));provider.assert_not_called()
if __name__=='__main__':unittest.main()
