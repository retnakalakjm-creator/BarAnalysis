from contextlib import closing
import csv,gzip,io,zipfile,unittest,os,tempfile,sqlite3
from pathlib import Path
from instrument_identity import migrate_identity,transaction,resolve,valid_isin,classify

class RealSources(unittest.TestCase):
 def test_selected_source_agreement(self):
    root=Path(os.environ.get('DF03B_FIXTURES',Path(__file__).parent.parent))
    master=next(root.glob('NSE_CM_security_23122026*.gz'))
    bhav=next(root.glob('BhavCopy_NSE_CM_0_0_0_20261224*.zip'))
    with gzip.open(master,'rt',encoding='utf-8-sig') as f: m=list(csv.DictReader(f))
    with zipfile.ZipFile(bhav) as z:
      self.assertIsNone(z.testzip())
      with z.open(z.namelist()[0]) as f: b=list(csv.DictReader(io.TextIOWrapper(f,encoding='utf-8-sig')))
    with tempfile.TemporaryDirectory() as d:
      p=Path(d)/'fixture.db'
      with closing(sqlite3.connect(p)) as c, c: c.execute('CREATE TABLE bars(symbol,date,series,isin,isin_source)')
      migrate_identity(p)
      with transaction(p) as c:
       for symbol,isin in [('SBIN','INE062A01020'),('DIACABS','INE989C01038')]:
        a=[r for r in m if r['TckrSymb']==symbol and r['SctySrs']=='EQ']; q=[r for r in b if r['TckrSymb']==symbol and r['SctySrs']=='EQ']
        self.assertEqual((len(a),len(q)),(1,1)); self.assertEqual(a[0]['ISIN'],isin); self.assertEqual(q[0]['ISIN'],isin); self.assertEqual(a[0]['FinInstrmId'],q[0]['FinInstrmId']); self.assertEqual(q[0]['BizDt'],'2026-12-24'); self.assertTrue(valid_isin(isin)); self.assertEqual(resolve(c,symbol,'EQ','2026-12-24',isin),('source_reported',isin,None)); self.assertEqual(classify(c,isin,'2026-12-24')[1],'unknown')
       self.assertTrue(any(r['TckrSymb']=='SBIN' and r['ISIN']!='INE062A01020' for r in m))
       self.assertEqual(resolve(c,'DIACABS','EQ','2024-12-02')[0],'unresolved')
