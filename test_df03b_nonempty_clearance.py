import os, unittest
from test_metrics_v2 import make_db, flat_rows, trading_days, bar
import milestone1 as G
import state_engine as S
from instrument_identity import transaction, clear_and_revalidate

class NonemptyClearance(unittest.TestCase):
    def test_nonempty_outcomes_survive_clearance(self):
        days=trading_days('2026-09-01',40)
        rows=flat_rows(days[:24])+[bar(days[24],100,100,100.5,90,91,3000,990),bar(days[25],91,91,98,90.5,97,1000,990)]+flat_rows(days[26:],price=97)
        db=make_db(rows); self.addCleanup(os.unlink,db)
        G.migrate_schema(db)
        _,events=S.replay(db,'T',days[-1]); self.assertEqual([e['status'] for e in events[:2]], [S.CANDIDATE,S.CONFIRMED])
        S.persist_event_run(db,'T',days[-1],events)
        outcomes,skipped=S.build_ledger(db,'T',days[-1],events)
        self.assertFalse(skipped); self.assertGreaterEqual(len(outcomes),8)
        S.persist_ledger(db,outcomes)
        with transaction(db) as c:
            before=list(c.execute('SELECT * FROM outcome_ledger_valid ORDER BY candidate_id,event_date,event_status,horizon'))
            self.assertEqual(len(before),len(outcomes))
            c.execute("INSERT INTO instruments(isin,canonical_name,source_type,source_reference,verification_status,verified_at,verification_note) VALUES ('INE062A01020','T','fixture','fixture','verified','2026-12-25','synthetic')")
            c.execute("INSERT INTO symbol_aliases(isin,symbol,series,valid_from,source_type,source_reference,verification_status,verified_at,verification_note) VALUES ('INE062A01020','T','EQ','2026-09-01','fixture','fixture','verified','2026-12-25','synthetic')")
            c.execute("UPDATE bars SET isin='INE062A01020',identity_status='conflict' WHERE date=?",(days[24],))
            c.execute("INSERT INTO conflicts(symbol,date,field,status) VALUES ('T',?,'isin','open')",(days[24],))
            self.assertEqual(c.execute('SELECT count(*) FROM outcome_ledger_valid').fetchone()[0],0)
        clear_and_revalidate(db,'T',days[-1],reviewer='test reviewer',evidence='synthetic reference',conflict_ids=[1])
        with transaction(db) as c:
            self.assertEqual(before,list(c.execute('SELECT * FROM outcome_ledger_valid ORDER BY candidate_id,event_date,event_status,horizon')))
            self.assertEqual(c.execute('SELECT count(*) FROM identity_outcome_holds').fetchone()[0],0)
