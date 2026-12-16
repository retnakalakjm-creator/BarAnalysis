"""15 January 2026 is a Capital Market trading holiday (NSE circular NSE/CMTR/72260, 12 January 2026,
amending CMTR71775). The static calendar must treat it as a holiday, not a missing session."""
import unittest

import metrics_v2 as M


class Jan15Holiday(unittest.TestCase):

    def test_15_january_2026_is_in_the_static_holiday_list(self):
        self.assertIn("2026-01-15", M.HOLIDAYS_BY_YEAR[2026])
        self.assertIn("2026-01-15", M.HOLIDAYS_ALL)

    def test_source_map_records_the_amending_circular(self):
        self.assertIn("72260", M.HOLIDAY_SOURCES[2026])
        self.assertIn("71775", M.HOLIDAY_SOURCES[2026])

    def test_15_january_is_not_a_special_session(self):
        self.assertNotIn("2026-01-15", M.SPECIAL_SESSIONS)

    def test_2026_normal_session_count_matches_the_audit(self):
        import datetime as dt
        d, n = dt.date(2026, 1, 1), 0
        while d <= dt.date(2026, 12, 14):
            if d.weekday() < 5 and d.isoformat() not in M.HOLIDAYS_ALL:
                n += 1
            d += dt.timedelta(days=1)
        specials = [s for s in M.SPECIAL_SESSIONS if s.startswith("2026") and s <= "2026-12-14"]
        self.assertEqual(n, 233)
        self.assertEqual(n + len(specials), 235)


if __name__ == "__main__":
    unittest.main()
