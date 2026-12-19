"""Fixtures for state_engine.py (rules version 3). Synthetic series; transitions worked out by hand."""
import sqlite3
import unittest

import metrics_v2 as M
import state_engine as S
import test_metrics_v2 as T
import state_engine as _S_scope
_S_scope.DEFAULT_PRIMARY_SCOPE = "ALL"   # synthetic fixtures carry no series label; EQ-only replay is tested in test_eq_flow.py


def base_rows(days):
    return T.flat_rows(days, price=100.0, vol=1000.0, dq=990.0)


class StateFixtures(unittest.TestCase):

    def setUp(self):
        self.days = T.trading_days("2026-06-01", 40)
        self.x = self.days[24]                                   # heavy down, weak close: opens, level 90.0
        self.x_row = T.bar(self.x, 100.0, 100.0, 100.5, 90.0, 91.0, 3000.0, 990.0)

    def _db(self, extra):
        return T.make_db(base_rows(self.days[:24]) + [self.x_row] + extra)

    def test_heavy_down_weak_close_opens_a_candidate(self):
        st, ev = S.replay(self._db([]), "T", self.x)
        self.assertEqual(len(st["candidates"]), 1)
        self.assertEqual(st["candidates"][0]["status"], S.CANDIDATE)
        self.assertEqual(st["candidates"][0]["level"], 90.0)

    def test_support_confirms_and_keeps_the_level(self):
        y = T.bar(self.days[25], 91.0, 91.0, 98.0, 90.5, 97.0, 1000.0, 990.0)
        st, ev = S.replay(self._db([y]), "T", self.days[25])
        self.assertEqual(st["candidates"][0]["status"], S.CONFIRMED)
        self.assertEqual(len(st["confirmed_levels"]), 1)
        self.assertEqual(st["confirmed_levels"][0]["level"], 90.0)
        self.assertEqual(st["confirmed_levels"][0]["status"], S.CONFIRMED)
        self.assertEqual(st["confirmed_levels"][0]["verification"], "held")
        self.assertEqual(st["candidates"][0]["since"], self.days[25])        # since = confirmation day
        self.assertEqual([e["status"] for e in ev], [S.CANDIDATE, S.CONFIRMED])

    def test_quiet_support_on_a_non_material_day_still_confirms(self):
        y = T.bar(self.days[25], 91.0, 91.0, 91.8, 90.8, 91.5, 1000.0, 990.0)   # close location 70%, quiet
        st, ev = S.replay(self._db([y]), "T", self.days[25])
        self.assertEqual(st["candidates"][0]["status"], S.CONFIRMED)

    def test_challenge_then_failure_on_a_second_deep_close(self):
        y = T.bar(self.days[25], 91.0, 91.0, 91.5, 87.0, 88.0, 1000.0, 990.0)   # deep, mid-range: challenged
        z = T.bar(self.days[26], 88.0, 88.0, 88.5, 85.0, 86.0, 1000.0, 990.0)   # deep again: failed
        st, ev = S.replay(self._db([y, z]), "T", self.days[26])
        self.assertEqual(st["candidates"][0]["status"], S.FAILED)
        self.assertEqual(st["failed_levels"], [90.0])
        self.assertEqual([e["status"] for e in ev], [S.CANDIDATE, S.CHALLENGED, S.FAILED])

    def test_quiet_sessions_do_not_count_toward_expiry(self):
        rows, prev = [], 91.0
        for d in self.days[25:35]:          # ten quiet sessions closing exactly on the level
            rows.append(T.bar(d, prev, 91.0, 91.5, 89.5, 90.0, 1000.0, 990.0))
            prev = 90.0
        st, ev = S.replay(self._db(rows), "T", self.days[34])
        self.assertEqual(st["candidates"][0]["status"], S.CANDIDATE)
        self.assertNotIn(S.EXPIRED, [e["status"] for e in ev])

    def test_material_sessions_without_change_expire_after_ten(self):
        rows, prev = [], 91.0
        for k, d in enumerate(self.days[25:35]):   # each session sets a new 20-bar low: material
            rows.append(T.bar(d, prev, 91.0, 91.5, 89.5 - 0.5 * k, 90.0, 1000.0, 990.0))
            prev = 90.0
        st, ev = S.replay(self._db(rows), "T", self.days[34])
        self.assertEqual(st["candidates"][0]["status"], S.EXPIRED)
        self.assertEqual(sum(1 for e in ev if e["status"] == S.RETEST), 10)

    def test_confirmed_level_later_broken_is_recorded_not_erased(self):
        y = T.bar(self.days[25], 91.0, 91.0, 98.0, 90.5, 97.0, 1000.0, 990.0)   # confirms
        z = T.bar(self.days[26], 97.0, 97.0, 97.5, 84.0, 85.0, 1000.0, 990.0)   # later deep close below
        st, ev = S.replay(self._db([y, z]), "T", self.days[26])
        self.assertEqual(len(st["confirmed_levels"]), 1)
        self.assertEqual(st["confirmed_levels"][0]["status"], S.BROKEN)
        self.assertEqual(st["confirmed_levels"][0]["last_broken_on"], self.days[26])
        self.assertEqual(ev[-1]["status"], S.BROKEN)

    def test_post_confirmation_tests_are_counted(self):
        y = T.bar(self.days[25], 91.0, 91.0, 98.0, 90.5, 97.0, 1000.0, 990.0)    # confirms
        z1 = T.bar(self.days[26], 97.0, 96.0, 97.0, 90.5, 95.0, 1000.0, 990.0)   # tests, holds
        z2 = T.bar(self.days[27], 95.0, 95.0, 96.0, 90.5, 95.0, 1000.0, 990.0)
        z3 = T.bar(self.days[28], 95.0, 95.0, 96.0, 90.5, 95.0, 1000.0, 990.0)
        st, ev = S.replay(self._db([y, z1, z2, z3]), "T", self.days[28])
        self.assertEqual(st["confirmed_levels"][0]["test_count"], 4)                 # confirm day + three tests

    def test_broken_then_reclaimed_is_recorded_not_erased(self):
        y = T.bar(self.days[25], 91.0, 91.0, 98.0, 90.5, 97.0, 1000.0, 990.0)    # confirms
        z = T.bar(self.days[26], 97.0, 97.0, 97.5, 84.0, 85.0, 1000.0, 990.0)    # deep break
        r = T.bar(self.days[27], 85.0, 86.0, 97.0, 85.5, 96.0, 1000.0, 990.0)    # reclaim, upper range
        st, ev = S.replay(self._db([y, z, r]), "T", self.days[27])
        dl = st["confirmed_levels"][0]
        self.assertEqual(dl["status"], S.RECLAIMED)
        self.assertEqual(dl["last_broken_on"], self.days[26])
        self.assertEqual(dl["last_reclaimed_on"], self.days[27])
        self.assertEqual([e["status"] for e in ev][-2:], [S.BROKEN, S.RECLAIMED])

    def test_unverified_when_depth_is_unavailable_on_a_confirmed_level(self):
        y = T.bar(self.days[25], 91.0, 91.0, 98.0, 90.5, 97.0, 1000.0, 990.0)    # confirms
        rows = [y]
        # a quarantined previous-close break, then a usable session inside its window: ATR is withheld
        q = T.bar(self.days[26], 50.0, 97.0, 97.5, 96.0, 97.0, 1000.0, 990.0)
        u = T.bar(self.days[27], 97.0, 81.0, 81.5, 80.5, 81.0, 1000.0, 990.0)
        st, ev = S.replay(self._db([y, q, u]), "T", self.days[27])
        dl = st["confirmed_levels"][0]
        self.assertEqual(dl["verification"], "unverified")
        self.assertEqual(dl["break_count"], 0)
        self.assertIn(S.UNVERIFIED, [e["status"] for e in ev])

    def test_far_below_sessions_are_breaks_not_tests(self):
        y = T.bar(self.days[25], 91.0, 91.0, 98.0, 90.5, 97.0, 1000.0, 990.0)    # confirms, one test
        z = T.bar(self.days[26], 97.0, 97.0, 97.5, 84.0, 85.0, 1000.0, 990.0)    # break
        rows = [y, z] + [T.bar(self.days[27 + k], 85.0, 85.0, 85.5, 79.0, 80.0, 1000.0, 990.0) for k in range(4)]
        st, ev = S.replay(self._db(rows), "T", self.days[30])
        self.assertEqual(st["confirmed_levels"][0]["test_count"], 1)
        self.assertEqual(st["confirmed_levels"][0]["status"], S.BROKEN)

    def test_reclaim_by_a_hair_does_not_count(self):
        y = T.bar(self.days[25], 91.0, 91.0, 98.0, 90.5, 97.0, 1000.0, 990.0)
        z = T.bar(self.days[26], 97.0, 97.0, 97.5, 84.0, 85.0, 1000.0, 990.0)
        r = T.bar(self.days[27], 85.0, 85.0, 90.1, 84.5, 90.01, 1000.0, 990.0)   # 0.01 above the level
        st, ev = S.replay(self._db([y, z, r]), "T", self.days[27])
        self.assertNotIn(S.RECLAIMED, [e["status"] for e in ev])
        self.assertEqual(st["confirmed_levels"][0]["status"], S.BROKEN)

    def test_two_break_reclaim_cycles_keep_every_date(self):
        y = T.bar(self.days[25], 91.0, 91.0, 98.0, 90.5, 97.0, 1000.0, 990.0)
        z1 = T.bar(self.days[26], 97.0, 97.0, 97.5, 84.0, 85.0, 1000.0, 990.0)
        r1 = T.bar(self.days[27], 85.0, 85.5, 97.0, 85.5, 96.0, 1000.0, 990.0)
        z2 = T.bar(self.days[28], 96.0, 96.0, 97.0, 84.0, 85.0, 1000.0, 990.0)
        r2 = T.bar(self.days[29], 85.0, 85.5, 97.0, 85.5, 96.0, 1000.0, 990.0)
        st, ev = S.replay(self._db([y, z1, r1, z2, r2]), "T", self.days[29])
        cl = st["confirmed_levels"][0]
        self.assertEqual(cl["broken_dates"], [self.days[26], self.days[28]])
        self.assertEqual(cl["reclaimed_dates"], [self.days[27], self.days[29]])
        self.assertEqual(cl["last_broken_on"], self.days[28])
        self.assertEqual(cl["last_reclaimed_on"], self.days[29])
        self.assertEqual(cl["break_count"], 2)
        self.assertEqual(cl["reclaim_count"], 2)
        self.assertEqual(len(cl["tests_by_cycle"]), 3)                    # before break 1, before break 2, after
        self.assertEqual(sum(cl["tests_by_cycle"]), cl["test_count"])

    def test_dip_that_recovers_is_not_a_test(self):
        y = T.bar(self.days[25], 91.0, 91.0, 98.0, 90.5, 97.0, 1000.0, 990.0)    # confirms, one test
        dip = T.bar(self.days[26], 97.0, 95.0, 96.0, 84.0, 95.0, 1000.0, 990.0)  # low 6 below, close above
        st, ev = S.replay(self._db([y, dip]), "T", self.days[26])
        self.assertEqual(st["confirmed_levels"][0]["test_count"], 1)

    def test_held_sessions_counts_sessions_since_confirmation(self):
        y = T.bar(self.days[25], 91.0, 91.0, 98.0, 90.5, 97.0, 1000.0, 990.0)
        rows = [y] + [T.bar(self.days[26 + k], 97.0, 97.0, 98.0, 96.0, 97.0, 1000.0, 990.0) for k in range(3)]
        st, ev = S.replay(self._db(rows), "T", self.days[28])
        self.assertEqual(st["confirmed_levels"][0]["held_sessions"], 3)

    def test_strong_close_does_not_open_a_candidate(self):
        x_strong = T.bar(self.x, 100.0, 100.0, 100.5, 90.0, 99.0, 3000.0, 990.0)
        db = T.make_db(base_rows(self.days[:24]) + [x_strong])
        st, ev = S.replay(db, "T", self.x)
        self.assertEqual(st["candidates"], [])

    def test_missing_atr_makes_no_transition(self):
        cand = {"level": 90.0, "status": S.CANDIDATE}
        d = {"close": 80.0, "close_location_pct": 10.0, "atr_14": None}
        new, retest, unavailable = S._transition(cand, d)
        self.assertIsNone(new)
        self.assertTrue(unavailable)

    def test_evidence_template_cannot_crash_on_missing_fields(self):
        text = S._evidence({"date": "2026-06-01", "close": None, "close_location_pct": None,
                            "volume_ratio_median_20": None, "close_to_close_pct": None}, 90.0, "x")
        self.assertIn("n/a", text)

    def test_persist_is_idempotent(self):
        y = T.bar(self.days[25], 91.0, 91.0, 98.0, 90.5, 97.0, 1000.0, 990.0)
        db = self._db([y])
        self.assertEqual(S.run(db, "T", self.days[25])["events_logged_this_run"], 2)
        self.assertEqual(S.run(db, "T", self.days[25])["events_logged_this_run"], 0)

    def test_grounding_rejects_a_level_that_is_not_a_session_low(self):
        y = T.bar(self.days[25], 91.0, 91.0, 98.0, 90.5, 97.0, 1000.0, 990.0)
        db = self._db([y])
        st, _ = S.replay(db, "T", self.days[25])
        self.assertEqual(S.grounding_problems(db, st), [])
        st["candidates"][0]["level"] = 90.123
        self.assertEqual(len(S.grounding_problems(db, st)), 1)


class LedgerFixtures(unittest.TestCase):

    def setUp(self):
        self.days = T.trading_days("2026-06-01", 40)
        x = self.days[24]
        rows = base_rows(self.days[:24]) + [T.bar(x, 100.0, 100.0, 100.5, 90.0, 91.0, 3000.0, 990.0)]
        rows += [T.bar(self.days[25], 91.0, 91.0, 98.0, 90.5, 97.0, 1000.0, 990.0)]           # confirms
        rows += [T.bar(self.days[26 + k], 97.0, 97.0, 98.0, 96.0, 97.0, 1000.0, 990.0) for k in range(9)]
        self.rows = rows
        self.db = T.make_db(rows)
        self.as_of = rows[-1][1]

    def _ledger(self, status, horizon):
        c = sqlite3.connect(self.db)
        return c.execute(
            "SELECT close_vs_level_pct, max_adverse_pct, max_favourable_pct FROM outcome_ledger_v2 "
            "WHERE event_status=? AND horizon=?", (status, horizon)).fetchall()

    def test_candidate_outcome_at_horizon_one(self):
        S.run(self.db, "T", self.as_of)
        (close_v, adverse, fav), = self._ledger(S.CANDIDATE, 1)
        self.assertAlmostEqual(close_v, (97.0 / 90.0 - 1) * 100, places=6)    # close of the next session
        self.assertAlmostEqual(adverse, (90.5 / 90.0 - 1) * 100, places=6)    # lowest low next session
        self.assertAlmostEqual(fav, (98.0 / 90.0 - 1) * 100, places=6)        # highest high next session

    def test_rerun_adds_no_rows(self):
        first = S.run(self.db, "T", self.as_of)["ledger_rows_logged_this_run"]
        second = S.run(self.db, "T", self.as_of)["ledger_rows_logged_this_run"]
        self.assertGreater(first, 0)
        self.assertEqual(second, 0)

    def test_horizon_not_yet_observable_is_not_written(self):
        S.run(self.db, "T", self.as_of)
        self.assertEqual(self._ledger(S.CONFIRMED, 10), [])   # only nine sessions follow the confirmation

    def test_ledger_uses_only_sessions_stored_by_as_of(self):
        early = self.days[30]
        S.run(self.db, "T", early)
        self.assertEqual(self._ledger(S.CANDIDATE, 10), [])   # horizon 10 needs sessions after early


def _path_db(path):
    """Candidate at level 100. Forward bars: 'dip' (low 85 on bar 1) or 'late' (low 85 on bar 4)."""
    days = T.trading_days("2026-06-01", 40)
    rows = T.flat_rows(days[:24], price=100.0, vol=1000.0, dq=990.0)
    rows.append(T.bar(days[24], 100.0, 100.0, 100.5, 99.5, 100.0, 1000.0, 990.0))
    fwd = []
    prev = 100.0
    for k in range(5):
        dip = (path == "dip" and k == 0) or (path == "late" and k == 3)
        o, h, l, c = prev, (prev if dip else 101.0), (85.0 if dip else 99.0), (90.0 if dip else 100.0)
        fwd.append(T.bar(days[25 + k], prev, o, max(h, o, c), min(l, o, c), c, 1000.0, 990.0))
        prev = c
    rows += fwd
    return T.make_db(rows), days[24], days[25 + 4]


class LedgerPathFixtures(unittest.TestCase):

    def test_path_order_survives_horizon_five(self):
        out = {}
        for path in ("dip", "late"):
            db, cand_day, as_of = _path_db(path)
            ev = [{"candidate_id": "c", "event_date": cand_day, "status": S.CANDIDATE, "level": 100.0}]
            rows, skipped = S.build_ledger(db, "T", as_of, ev)
            out[path] = {r["horizon"]: r for r in rows}
        self.assertEqual(out["dip"][5]["bars_to_max_adverse"], 1)
        self.assertEqual(out["late"][5]["bars_to_max_adverse"], 4)
        self.assertEqual(out["dip"][5]["close_vs_level_pct"], out["late"][5]["close_vs_level_pct"])

    def test_corrections_are_counted_per_run_and_reruns_report_zero(self):
        db, cand_day, as_of = _path_db("dip")
        ev = [{"candidate_id": "c", "event_date": cand_day, "status": S.CANDIDATE, "level": 100.0}]
        rows_a, _ = S.build_ledger(db, "T", as_of, ev)
        first = S.persist_ledger(db, rows_a)
        self.assertEqual(first["correction_rows"], 0)
        # Correct one bar. Its close is the next session's reference, so the change reaches the
        # forward windows of the horizons that include it. The next bar is then unclean, and
        # that is why this fixture changes results indirectly.
        c = sqlite3.connect(db)
        c.execute("UPDATE bars SET close = 95.0 WHERE symbol='T' AND date=(SELECT date FROM bars WHERE symbol='T' ORDER BY date LIMIT 1 OFFSET 26)")
        c.commit(); c.close()
        rows_b, _ = S.build_ledger(db, "T", as_of, ev)
        second = S.persist_ledger(db, rows_b)
        self.assertGreater(second["correction_rows"], 0)
        self.assertEqual(second["correction_events"], 1)          # one event, however many horizon rows
        third = S.persist_ledger(db, rows_b)                       # unchanged data, re-run
        self.assertEqual(third, {"added": 0, "correction_rows": 0, "correction_events": 0})
        fourth = S.persist_ledger(db, rows_b)
        self.assertEqual(fourth, {"added": 0, "correction_rows": 0, "correction_events": 0})

    def test_events_that_cannot_be_placed_are_reported(self):
        db, cand_day, as_of = _path_db("dip")
        ev = [{"candidate_id": "c", "event_date": "2026-11-08", "status": S.CANDIDATE, "level": 100.0}]
        rows, skipped = S.build_ledger(db, "T", as_of, ev)
        self.assertEqual(rows, [])
        self.assertEqual(len(skipped), 1)
        self.assertIn("usable session", skipped[0]["reason"])


class UsabilityConsistency(unittest.TestCase):

    def test_daily_quarantine_agrees_with_the_loader_flag(self):
        days = T.trading_days("2026-06-01", 30)
        rows = T.flat_rows(days[:24], price=100.0, vol=1000.0, dq=990.0)
        r = rows[-1]
        rows[-1] = (r[0], r[1], 50.0, r[3], r[4], r[5], r[6], r[7], r[8], r[9])  # previous-close break
        rows += T.flat_rows(days[24:27], price=100.0, vol=1000.0, dq=990.0)
        db = T.make_db(rows)
        as_of = days[26]
        df = M.load_bars("T", as_of, db)
        for d in df["date"]:
            if d == as_of:
                continue
            row = df[df["date"] == d].iloc[0]
            if row["session_type"] != "normal":
                continue
            day = M.compute_layer1("T", d, db=db)["daily"]
            self.assertEqual(bool(day["quarantined"]), not bool(row["clean"]), d)


class CalendarFixtures(unittest.TestCase):

    def test_stored_bar_overrides_a_holiday_table_entry_and_is_reported(self):
        days = T.trading_days("2026-06-01", 30)
        rows = T.flat_rows(days[:27], price=100.0, vol=1000.0, dq=990.0)
        conflict_day = days[25]
        db = T.make_db(rows, holidays=[conflict_day])        # a manual mark on a day that has a bar
        as_of = days[26]
        df = M.load_bars("T", as_of, db)
        d_next = M.compute_layer1("T", as_of, db=db)["daily"]
        # the day after the conflicting date must use it as its previous session
        after = M.compute_layer1("T", days[26], db=db)
        self.assertEqual(after["provenance"]["holiday_table_conflicts"], [conflict_day])
        for d in df["date"]:
            row = df[df["date"] == d].iloc[0]
            if row["session_type"] != "normal":
                continue
            day = M.compute_layer1("T", d, db=db)["daily"]
            self.assertEqual(bool(day["quarantined"]), not bool(row["clean"]), d)
        self.assertIsNotNone(d_next["close_to_close_pct"])

    def _budget_rows(self):
        days = T.trading_days("2026-01-26", 8)
        rows = T.flat_rows([d for d in days if d < "2026-01-30"], price=100.0, vol=1000.0, dq=990.0)
        rows.append(T.bar("2026-01-30", 100.0, 100.0, 101.0, 99.0, 100.0, 1000.0, 990.0))
        rows.append(T.bar("2026-02-01", 100.0, 100.0, 101.0, 99.0, 100.0, 12000000.0, 11000000.0))  # Budget Sunday
        rows.append(T.bar("2026-02-02", 100.0, 100.0, 101.0, 99.0, 100.5, 1000.0, 990.0))
        return rows

    def test_day_after_the_circular_budget_session_is_not_provisional(self):
        # 1 February 2026 is stated in NSE/CMTR/72349, so its reference is not provisional
        r = M.compute_layer1("T", "2026-02-02", db=T.make_db(self._budget_rows()))["daily"]
        self.assertFalse(r["reference_provisional"])

    def test_inferred_special_session_still_marks_the_next_day_provisional(self):
        from unittest import mock
        sources = dict(M.SPECIAL_SESSION_SOURCES, **{"2026-02-01": "inferred_from_volume"})
        with mock.patch.object(M, "SPECIAL_SESSION_SOURCES", sources):
            r = M.compute_layer1("T", "2026-02-02", db=T.make_db(self._budget_rows()))["daily"]
        self.assertTrue(r["reference_provisional"])


if __name__ == "__main__":
    unittest.main()
