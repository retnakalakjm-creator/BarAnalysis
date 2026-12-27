import csv, os, sqlite3, tempfile, unittest, zipfile
from pathlib import Path
from contextlib import closing
from canonical_vwap import map_vwap, reconcile_vwap, migrate_vwap
import milestone1

class VWAP(unittest.TestCase):
    def test_migration(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'db.sqlite'
            with closing(sqlite3.connect(p)) as c, c:
                c.execute('CREATE TABLE bars(symbol TEXT,date TEXT,close REAL,PRIMARY KEY(symbol,date))')
                c.execute("INSERT INTO bars VALUES ('SBIN','2026-12-11',1141)")
            milestone1.migrate_schema(p)
            with closing(sqlite3.connect(p)) as c:
                before=list(c.iterdump())
                self.assertEqual(c.execute('SELECT close,vwap,vwap_method,vwap_status FROM bars').fetchone(),(1141,None,None,None))
            milestone1.migrate_schema(p)
            with closing(sqlite3.connect(p)) as c:
                self.assertEqual(before,list(c.iterdump()))
    def test_mapping(self):
        row=dict(Sgmt='CM',TtlTrfVal='1001.25',TtlTradgVol='10',LwPric='99',HghPric='101')
        self.assertEqual(map_vwap(row,'UDIFF_CM'),(100.125,'CALCULATED','VALID'))
        for bad in ('0','-1','NaN','Infinity','abc','1.5'):
            self.assertEqual(map_vwap(dict(row,TtlTradgVol=bad),'UDIFF_CM')[2],'INVALID')
        self.assertEqual(map_vwap(dict(row,TtlTrfVal='-'),'UDIFF_CM')[2],'UNAVAILABLE')
        self.assertEqual(map_vwap(dict(row,TtlTrfVal='5000'),'UDIFF_CM')[2],'INVALID')
        self.assertEqual(map_vwap(dict(row,Sgmt='FO'),'UDIFF_CM')[2],'INVALID')
    def test_conflict(self):
        a=(100.0,'REPORTED','VALID'); b=(101.0,'CALCULATED','VALID')
        self.assertEqual(reconcile_vwap(a,b),(None,None,'CONFLICT'))
        self.assertEqual(reconcile_vwap(a,(100.004,'CALCULATED','VALID')),a)
        self.assertEqual(reconcile_vwap((None,None,'CONFLICT'),a),(None,None,'CONFLICT'))
    def test_real_combined(self):
        root=Path(os.environ['DF03C_FIXTURES'])
        for date in ('02122026','03122026','15122026'):
            with (root/f'sec_bhavdata_full_{date}.csv').open() as f:
                rows=[{k.strip():v.strip() for k,v in r.items()} for r in csv.DictReader(f)]
            for sym in ('SBIN','DIACABS'):
                r,=[r for r in rows if r['SYMBOL']==sym and r['SERIES']=='EQ']
                v,m,s=map_vwap(r,'COMBINED')
                self.assertEqual((m,s),('REPORTED','VALID'))
                self.assertAlmostEqual(v,float(r['TURNOVER_LACS'])*100000/float(r['TTL_TRD_QNTY']),places=2)
    def test_real_udiff(self):
        root=Path(os.environ['DF03C_FIXTURES'])
        p,=root.glob('BhavCopy_NSE_CM_0_0_0_20261224_F_0000*.zip')
        with zipfile.ZipFile(p) as z:
            self.assertIsNone(z.testzip())
            rows=list(csv.DictReader(z.read(z.namelist()[0]).decode().splitlines()))
        for sym,expected in [('SBIN',1091.34),('DIACABS',398.16)]:
            r,=[r for r in rows if r['TckrSymb']==sym and r['SctySrs']=='EQ']
            v,m,s=map_vwap(r,'UDIFF_CM'); self.assertEqual((m,s),('CALCULATED','VALID'))
            self.assertEqual(round(v,2),expected)
