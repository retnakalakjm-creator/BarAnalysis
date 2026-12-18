"""EQ-only flow acceptance (design rev 3.11): EQ history -> observed non-EQ interruption -> paused story and
interrupted candidate -> EQ resumption -> baselines rebuild -> story resumes. Written as an executable specification:
each step checks for the capability it needs, and reports 'not implemented' until that capability exists.
Exit 0 only when every step passes. Runs on a WORKING COPY only."""
import argparse, sqlite3, sys
import milestone1 as M

ap = argparse.ArgumentParser()
ap.add_argument("--db", required=True)
args = ap.parse_args()
W = args.db
c = sqlite3.connect(W)
tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
steps = []

def step(name, ok, detail=""):
    steps.append((name, ok, detail))

step("interruption table exists (series_interruptions)", "series_interruptions" in tables,
     "not implemented: no interruption recording yet")
step("primary bars hold EQ rows only (no BE in bars for the interval)",
     c.execute("SELECT COUNT(*) FROM bars WHERE symbol='DIACABS' AND series='BE'").fetchone()[0] == 0,
     "not implemented: EQ-only ingestion default is future work")
step("interruption recorded from observed BE, 4 Aug to 3 Nov",
     "series_interruptions" in tables and c.execute(
         "SELECT COUNT(*) FROM series_interruptions WHERE symbol='DIACABS' AND observed_series='BE' "
         "AND first_non_eq_session='2026-08-04' AND first_eq_after='2026-11-03'").fetchone()[0] == 1,
     "not implemented")
step("candidate spanning the interruption is INTERRUPTED with no outcome",
     False, "not implemented: interrupted lifecycle status is future work")
step("no baseline spans the interruption",
     False, "not implemented: baseline restart after resumption is future work")
step("first comparable Daily ratio after resumption is 3 Dec 2026 when its 20 EQ baseline sessions are present and eligible",
     False, "conditional: 19 baseline sessions still unknown-series in the working copy")
step("story resumes with available evidence after resumption",
     False, "not implemented: story generation is outside this milestone")

passed = sum(1 for _, ok, _ in steps if ok)
for name, ok, detail in steps:
    print("PASS" if ok else "FAIL", name, f"[{detail}]" if detail and not ok else "")
print(f"\n{passed}/{len(steps)} flow steps pass")
sys.exit(0 if passed == len(steps) else 1)
