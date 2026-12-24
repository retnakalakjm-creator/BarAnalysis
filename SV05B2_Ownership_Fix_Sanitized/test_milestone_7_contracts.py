"""Milestone 7 remaining contracts: weekly output keys on every path; the note catalogue; state-output
consistency. Written before the catalogue exists."""
import re
import sqlite3
import unittest

import metrics_v2 as M
import state_engine as S
import test_metrics_v2 as T
import test_output_consistency as C
from test_direction_reference import _nov_rows


def _weekly_scenarios():
    days = T.trading_days("2026-06-01", 25)
    flat = T.flat_rows(days, price=100.0, vol=1000.0, dq=990.0)
    yield "normal", T.make_db(flat), days[-1]
    yield "partial", T.make_db(flat), days[-3]
    yield "single_day_history", T.make_db(flat[-1:]), days[-1]
    yield "zero_volume_today", T.make_db(flat[:-1] + [T.bar(days[-1], 100.0, 100.0, 101.0, 99.0, 100.0, 0.0, 0.0)]), days[-1]
    yield "muhurat_week", T.make_db(_nov_rows()), "2026-11-09"
    yield "unverified_2027", T.make_db(T.flat_rows(T.trading_days("2027-01-04", 10), price=100.0, vol=1000.0, dq=990.0)), T.trading_days("2027-01-04", 10)[-1]


class WeeklyKeysOnEveryPath(unittest.TestCase):

    def test_every_declared_weekly_key_is_present_and_nothing_undeclared(self):
        for name, db, day in _weekly_scenarios():
            w = M.compute_layer1("T", day, db=db, primary_scope="ALL")["weekly"]
            self.assertEqual(sorted(set(M.WEEK_KEYS) - set(w)), [], name)
            self.assertEqual(sorted(set(w) - set(M.WEEK_KEYS)), [], name)


class NoteCatalogue(unittest.TestCase):

    def _source_templates(self):
        # every quoted template on a line that appends to a note list, including ternaries
        src = open(M.__file__, encoding="utf-8").read()
        found = set()
        for line in src.split("\n"):
            if re.search(r"(notes|prior_notes|reasons)\.append\(", line):
                line = re.sub(r'\["[^"]*"\]', "", line)          # dictionary subscripts are not notes
                line = re.sub(r'(==|!=)\s*"[^"]*"', "", line)     # comparisons are not notes
                for m in re.finditer(r'f?"([^"]+)"', line):
                    found.add(m.group(1))
        return {re.sub(r"\{[^}]*\}", "1", s) for s in found}

    def test_every_note_the_source_can_emit_is_catalogued(self):
        uncatalogued = [s for s in self._source_templates() if not M.note_is_catalogued(s)]
        self.assertEqual(uncatalogued, [])

    def test_every_note_emitted_on_the_scenario_matrix_is_catalogued(self):
        seen = []
        for name, db, day in list(_weekly_scenarios()) + [(n, db, d) for n, db, d in C._scenarios()]:
            out = M.compute_layer1("T", day, db=db, primary_scope="ALL")
            seen += out["daily"]["notes"] + out["weekly"]["notes"]
        bad = sorted({n for n in seen if not M.note_is_catalogued(n)})
        self.assertEqual(bad, [])


class StateOutputContract(unittest.TestCase):

    def _run(self):
        days = T.trading_days("2026-06-01", 40)
        x = T.flat_rows(days[:24], price=100.0, vol=1000.0, dq=990.0)
        x.append(T.bar(days[24], 100.0, 100.0, 100.5, 90.0, 91.0, 3000.0, 990.0))
        x.append(T.bar(days[25], 91.0, 91.0, 98.0, 90.5, 97.0, 1000.0, 990.0))
        db = T.make_db(x)
        st = S.run(db, "T", days[25])
        return db, st

    def test_run_status_is_declared(self):
        db, st = self._run()
        self.assertIn(st["event_run"], {"new", "unchanged", "historical", "active"})

    def test_grounding_is_clean(self):
        db, st = self._run()
        self.assertEqual(st["grounding_problems"], [])

    def test_every_state_row_carries_a_rules_version(self):
        db, st = self._run()
        c = sqlite3.connect(db)
        for table in ["state_event_log", "state_event_membership", "state_event_revisions", "outcome_ledger_v2"]:
            nulls = c.execute(f"SELECT COUNT(*) FROM {table} WHERE rules_version IS NULL OR rules_version = ''").fetchone()[0]
            self.assertEqual(nulls, 0, table)

    def test_current_run_membership_carries_the_current_rules_version(self):
        db, st = self._run()
        c = sqlite3.connect(db)
        versions = {r[0] for r in c.execute(
            "SELECT DISTINCT m.rules_version FROM state_event_membership m "
            "JOIN state_event_runs r ON r.run_seq = m.run_seq WHERE r.role = 'active'")}
        self.assertEqual(versions, {S.RULES["version"]})


if __name__ == "__main__":
    unittest.main()
