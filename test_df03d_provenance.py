import unittest, tempfile, sqlite3
from pathlib import Path
from contextlib import closing
from source_provenance import *
import milestone1

class Provenance(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.p=Path(self.tmp.name)/'test.db'
        with closing(sqlite3.connect(self.p)) as c, c:
            c.execute('CREATE TABLE bars(symbol TEXT,date TEXT,close REAL,PRIMARY KEY(symbol,date))')
            c.execute("INSERT INTO bars VALUES ('SBIN','2026-12-11',1141)")
        milestone1.migrate_schema(self.p)
    def runreg(self, name='a', **kw):
        args=dict(file_name='a.csv',file_sha256='a'*64,row_count=2,product_type='COMBINED',parser_version='1');args.update(kw)
        return register_run(self.p,name,**args)
    def row(self,name='a',n=2):
        return register_row(self.p,name,n,[' SYMBOL','VALUE'],[' SBIN ','1.00'])
    def test_migration(self):
        with closing(sqlite3.connect(self.p)) as c, c: before=list(c.iterdump()); self.assertEqual(c.execute('SELECT close,source_row_id FROM bars').fetchone(),(1141,None))
        milestone1.migrate_schema(self.p)
        with closing(sqlite3.connect(self.p)) as c, c: self.assertEqual(before,list(c.iterdump()))
    def test_run(self):
        self.runreg()
        with closing(sqlite3.connect(self.p)) as c, c: before=list(c.iterdump())
        self.runreg()
        for k,v in [('file_sha256','b'*64),('parser_version','2'),('product_type','UDIFF_CM'),('row_count',3)]:
            with self.assertRaises(ValueError): self.runreg(**{k:v})
        with closing(sqlite3.connect(self.p)) as c, c: self.assertEqual(before,list(c.iterdump()))
    def test_row(self):
        self.runreg(); i=self.row(); self.assertEqual(i,self.row())
        with closing(sqlite3.connect(self.p)) as c, c: raw,h=c.execute('SELECT raw_tokens,row_sha256 FROM source_row_evidence').fetchone()
        self.assertEqual(json.loads(raw),[[' SYMBOL','VALUE'],[' SBIN ','1.00']]);self.assertEqual(h,hashlib.sha256(raw.encode()).hexdigest())
        with self.assertRaises(ValueError): register_row(self.p,'a',2,['X'],['Y'])
    def test_links(self):
        self.runreg();self.runreg('b');a=self.row();b=self.row('b')
        with closing(sqlite3.connect(self.p)) as c, c:
            c.execute("UPDATE bars SET run_id='a'")
            c.execute("INSERT INTO enrichment_log(symbol,date,field,run_id) VALUES ('SBIN','2026-12-11','deliv_qty','b')")
            c.execute("INSERT INTO conflicts(symbol,date,field,stored_run_id,new_run_id) VALUES ('SBIN','2026-12-11','close','a','b')")
            c.execute("INSERT INTO non_eq_observations(symbol,date,series,run_id) VALUES ('SBIN','2026-12-11','BE','a')")
        link_row(self.p,'bars',('SBIN','2026-12-11'),a);link_row(self.p,'enrichment_log',1,b);link_row(self.p,'non_eq_observations',1,a)
        link_row(self.p,'conflicts',1,a,side='original');link_row(self.p,'conflicts',1,b,side='competing')
        with self.assertRaises(ValueError): link_row(self.p,'bars',('SBIN','2026-12-11'),b)
        with closing(sqlite3.connect(self.p)) as c, c:
            self.assertEqual(c.execute('SELECT source_row_id FROM bars').fetchone(),(a,));self.assertEqual(c.execute('SELECT source_row_id FROM enrichment_log').fetchone(),(b,));self.assertEqual(c.execute('SELECT original_source_row_id,competing_source_row_id FROM conflicts').fetchone(),(a,b));self.assertEqual(c.execute('SELECT source_row_id FROM non_eq_observations').fetchone(),(a,))
    def test_transaction(self):
        with closing(sqlite3.connect(self.p)) as c, c:
            c.execute('BEGIN');register_run(c,'a','a.csv','a'*64,1,'COMBINED','1');register_row(c,'a',2,['X'],['Y']);self.assertTrue(c.in_transaction);c.rollback()
            self.assertEqual(c.execute('SELECT count(*) FROM ingest_runs').fetchone()[0],0);self.assertEqual(c.execute('SELECT count(*) FROM source_row_evidence').fetchone()[0],0)
            with self.assertRaises(RuntimeError): register_run(c,'a','a.csv','a'*64,1)
        with self.assertRaises(ValueError): register_row(self.p,'missing',2,['X'],['Y'])
