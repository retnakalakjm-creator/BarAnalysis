import unittest
import test_df03b_identity as identity_fixture
from instrument_identity import transaction, assess_bar

class Reassessment(unittest.TestCase):
    def test_open_conflict_survives_reference_correction(self):
        fixture=identity_fixture.Tests(); fixture.setUp(); self.addCleanup(fixture.tearDown)
        p=fixture.p
        with transaction(p) as c:
            fixture.add(c)
            c.execute("UPDATE bars SET isin='INE062A01020' WHERE symbol='DIACABS'")
        self.assertEqual(assess_bar(p,'DIACABS','2024-12-03')[0],'conflict')
        self.assertEqual(assess_bar(p,'DIACABS','2024-12-03')[0],'conflict')
        with transaction(p) as c:
            self.assertEqual(c.execute('SELECT count(*) FROM conflicts').fetchone()[0],1)
            fixture.add(c,'INE062A01020',symbol='SBIN')
            c.execute("""INSERT INTO symbol_aliases(isin,symbol,series,valid_from,supersedes_id,source_type,source_reference,verification_status,verified_at,verification_note) VALUES ('INE062A01020','DIACABS','EQ','2024-12-03',1,'fixture','fixture','verified','2026-12-25','corrected')""")
        self.assertEqual(assess_bar(p,'DIACABS','2024-12-03'),('conflict',None,None))
        with transaction(p) as c:
            self.assertEqual(tuple(c.execute('SELECT isin,identity_status,identity_alias_id FROM bars').fetchone()),('INE062A01020','conflict',None))
            self.assertEqual(c.execute('SELECT count(*) FROM conflicts WHERE status=\'open\'').fetchone()[0],1)
