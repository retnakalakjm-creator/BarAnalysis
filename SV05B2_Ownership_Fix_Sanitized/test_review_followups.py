"""Review follow-ups: quiet clock on depth-unavailable material sessions, retests on broken levels,
rules-version views, and the unverified decision for broken levels. Written before the fix."""
import sqlite3
import unittest
from unittest import mock

import metrics_v2 as M
import state_engine as S
import test_metrics_v2 as T
from test_milestone_4 import _with_candidate


class QuietClockOnDepthUnavailable(unittest.TestCase):

    def test_material_session_without_atr_still_ticks_the_quiet_clock(self):
        days = T.trading_days("2026-06-01", 60)
        rows = [T.bar(days[25], 90.0, 90.0, 91.0, 89.5, 90.0, 1000.0, 990.0)]    # closes at the level
        rows += [T.bar(days[26 + k], 90.0, 90.0, 91.0, 89.5, 90.0, 1000.0, 990.0) for k in range(12)]
        db = _with_candidate(days, rows)
        real = M.compute_layer1

        def forced(symbol, day, db=None, primary_scope=None):
            out = real(symbol, day, db=db, primary_scope=primary_scope)
            if day >= days[25]:
                out["daily"]["atr_14"] = None           # depth unavailable
                out["daily"]["materiality_pass"] = True  # but the session is material
            return out

        with mock.patch.object(S.M, "compute_layer1", side_effect=forced):
            st, ev = S.replay(db, "T", days[37])
        expired = [e for e in ev if e["status"] == S.EXPIRED]
        self.assertEqual(len(expired), 1)
        self.assertIn("10 material", expired[0]["evidence"])
        self.assertEqual(expired[0]["event_date"], days[35])     # tenth material session


class BrokenLevelRetest(unittest.TestCase):

    def test_shallow_close_back_at_a_broken_level_is_a_logged_retest(self):
        days = T.trading_days("2026-06-01", 40)
        y = T.bar(days[25], 91.0, 91.0, 98.0, 90.5, 97.0, 1000.0, 990.0)
        z = T.bar(days[26], 97.0, 97.0, 97.5, 84.0, 85.0, 1000.0, 990.0)
        w = T.bar(days[27], 85.0, 85.0, 90.0, 84.5, 89.9, 1000.0, 990.0)      # shallow, back at the level
        st, ev = S.replay(_with_candidate(days, [y, z, w]), "T", days[27])
        self.assertEqual(st["confirmed_levels"][0]["status"], S.BROKEN)
        self.assertIn((days[27], S.RETEST), [(e["event_date"], e["status"]) for e in ev])


class BrokenLevelWithoutAtr(unittest.TestCase):

    def test_broken_level_stays_broken_and_is_unverified_when_atr_is_unavailable(self):
        days = T.trading_days("2026-06-01", 40)
        y = T.bar(days[25], 91.0, 91.0, 98.0, 90.5, 97.0, 1000.0, 990.0)
        z = T.bar(days[26], 97.0, 97.0, 97.5, 84.0, 85.0, 1000.0, 990.0)
        real = M.compute_layer1

        def no_atr(symbol, day, db=None, primary_scope=None):
            out = real(symbol, day, db=db, primary_scope=primary_scope)
            if day == days[27]:
                out["daily"]["atr_14"] = None
            return out

        with mock.patch.object(S.M, "compute_layer1", side_effect=no_atr):
            st, ev = S.replay(_with_candidate(days, [y, z, T.bar(days[27], 85.0, 85.0, 90.0, 84.5, 89.9, 1000.0, 990.0)]),
                              "T", days[27])
        cl = st["confirmed_levels"][0]
        self.assertEqual(cl["status"], S.BROKEN)
        self.assertEqual(cl["verification"], "unverified")


class RulesVersionViews(unittest.TestCase):

    def test_current_ledger_view_excludes_other_rule_versions(self):
        days = T.trading_days("2026-06-01", 40)
        db = _with_candidate(days, [T.bar(days[25], 91.0, 91.0, 98.0, 90.5, 97.0, 1000.0, 990.0)])
        S.run(db, "T", days[25])
        c = sqlite3.connect(db)
        c.execute("INSERT INTO outcome_ledger_v2 SELECT symbol, candidate_id, event_date, event_status, level, horizon, "
                  "horizon_date, close_vs_level_pct, max_adverse_pct, max_favourable_pct, bars_to_max_adverse, "
                  "bars_to_max_favourable, 'stale', as_of, '3e' FROM outcome_ledger_v2 LIMIT 1")
        c.commit()
        total = c.execute("SELECT COUNT(*) FROM outcome_ledger_v2").fetchone()[0]
        current = c.execute("SELECT COUNT(*) FROM outcome_ledger_current").fetchone()[0]
        self.assertEqual(current, total - 1)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM outcome_ledger_current WHERE rules_version<>?",
                                   (S.RULES["version"],)).fetchone()[0], 0)

    def test_current_state_view_exists(self):
        days = T.trading_days("2026-06-01", 40)
        db = _with_candidate(days, [])
        S.run(db, "T", days[24])
        c = sqlite3.connect(db)
        names = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='view'")}
        self.assertIn("state_events_current", names)


if __name__ == "__main__":
    unittest.main()
