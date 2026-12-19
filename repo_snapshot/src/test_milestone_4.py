"""Milestone 4 (R4, R7, R8, R9): ATR-independent confirmation and lifecycle edge cases.
Written before the fix."""
import unittest

import metrics_v2 as M
import state_engine as S
import test_metrics_v2 as T
import state_engine as _S_scope
_S_scope.DEFAULT_PRIMARY_SCOPE = "ALL"   # synthetic fixtures carry no series label; EQ-only replay is tested in test_eq_flow.py


def base_rows(days):
    return T.flat_rows(days, price=100.0, vol=1000.0, dq=990.0)


def _with_candidate(days, extra):
    x = T.bar(days[24], 100.0, 100.0, 100.5, 90.0, 91.0, 3000.0, 990.0)   # heavy down, weak close: level 90
    return T.make_db(base_rows(days[:24]) + [x] + extra)


class ConfirmationWithoutAtr(unittest.TestCase):                           # R4

    def test_valid_close_above_level_confirms_when_atr_is_unavailable(self):
        d = {"close": 95.0, "close_location_pct": 80.0, "atr_14": None}
        self.assertEqual(S._transition({"level": 90.0, "status": S.CANDIDATE}, d)[0], S.CONFIRMED)

    def test_challenged_level_also_confirms_without_atr(self):
        d = {"close": 95.0, "close_location_pct": 80.0, "atr_14": None}
        self.assertEqual(S._transition({"level": 90.0, "status": S.CHALLENGED}, d)[0], S.CONFIRMED)


class ShallowRetestOnConfirmedLevel(unittest.TestCase):                    # R7

    def test_shallow_close_below_a_confirmed_level_is_a_logged_retest(self):
        days = T.trading_days("2026-06-01", 40)
        y = T.bar(days[25], 91.0, 91.0, 98.0, 90.5, 97.0, 1000.0, 990.0)      # confirms
        z = T.bar(days[26], 97.0, 97.0, 97.5, 89.5, 89.9, 1000.0, 990.0)      # shallow close below level
        st, ev = S.replay(_with_candidate(days, [y, z]), "T", days[26])
        self.assertEqual(st["confirmed_levels"][0]["status"], S.CONFIRMED)
        self.assertIn((days[26], S.RETEST), [(e["event_date"], e["status"]) for e in ev])


class BrokenLevelVerification(unittest.TestCase):                          # R8

    def test_broken_level_is_not_reported_as_held_while_still_broken(self):
        days = T.trading_days("2026-06-01", 40)
        y = T.bar(days[25], 91.0, 91.0, 98.0, 90.5, 97.0, 1000.0, 990.0)      # confirms
        z = T.bar(days[26], 97.0, 97.0, 97.5, 84.0, 85.0, 1000.0, 990.0)      # deep break
        w = T.bar(days[27], 85.0, 85.0, 90.0, 84.5, 89.9, 1000.0, 990.0)      # still below, no reclaim
        st, ev = S.replay(_with_candidate(days, [y, z, w]), "T", days[27])
        cl = st["confirmed_levels"][0]
        self.assertEqual(cl["status"], S.BROKEN)
        self.assertEqual(cl["verification"], "broken")


class AgeExpiryWithoutAtr(unittest.TestCase):                              # R9

    def test_age_expiry_is_not_skipped_while_atr_is_unavailable(self):
        days = T.trading_days("2026-06-01", 60)
        quarantined = T.bar(days[25], 50.0, 97.0, 97.5, 96.0, 97.0, 1000.0, 990.0)   # price break: spans window
        later = [T.bar(days[26 + k], 90.0, 90.0, 91.0, 89.5, 90.0, 1000.0, 990.0) for k in range(20)]
        st, ev = S.replay(_with_candidate(days, [quarantined] + later), "T", days[45])
        expired = [e for e in ev if e["status"] == S.EXPIRED]
        self.assertEqual(len(expired), 1)
        self.assertEqual(expired[0]["event_date"], days[45])          # the 20th usable session, not later
        self.assertEqual(st["candidates"][0]["status"], S.EXPIRED)


if __name__ == "__main__":
    unittest.main()
