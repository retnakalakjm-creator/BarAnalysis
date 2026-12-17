"""DIACABS first-comparable-Daily-ratio acceptance (rev 3.11 section 13.2), run on a WORKING COPY.
Verifies each condition for 3 Dec 2026 separately: the 20 baseline sessions 3 Nov to 2 Dec are present, clean and of
known series, and the gate allows the measured session. Exit 0 only when every condition holds."""
import argparse, datetime as dt, os, sqlite3, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import milestone1 as M
import metrics_v2 as E

ap = argparse.ArgumentParser()
ap.add_argument("--db", required=True, help="working copy of vsa.db (never the real database)")
args = ap.parse_args()
W = args.db
hol = M._engine_holidays(W)

def sessions(start, n):
    out, a = [], dt.date.fromisoformat(start)
    while len(out) < n:
        s = a.isoformat()
        if M._is_trading_day(a, hol) and s not in E.SPECIAL_SESSIONS:
            out.append(s)
        a += dt.timedelta(days=1)
    return out

base = sessions("2026-11-03", 20)
measured = sessions("2026-11-03", 21)[-1]          # 3 Dec 2026 is the 21st normal session counted from 3 Nov
eng = {str(r["date"]): r for r in E.load_bars("DIACABS", "2026-12-02", W).to_dict("records")}
c = sqlite3.connect(W)
checks = []
present = [d for d in base if d in eng]
checks.append(("20 baseline sessions present", len(present) == 20, f"{len(present)}/20"))
clean = [d for d in base if d in eng and bool(eng[d]["clean"])]
checks.append(("20 baseline sessions clean (engine rules)", len(clean) == 20, f"{len(clean)}/20"))
known = [d for d in base if c.execute("SELECT series FROM bars WHERE symbol='DIACABS' AND date=?", (d,)).fetchone()[0] is not None]
checks.append(("20 baseline sessions of known series", len(known) == 20, f"{len(known)}/20"))
checks.append(("baseline all EQ", all(c.execute("SELECT series FROM bars WHERE symbol='DIACABS' AND date=?", (d,)).fetchone()[0] == "EQ"
                                       for d in known) and len(known) == 20, ""))
ok, reason = M.daily_ratio_allowed(W, "DIACABS", measured, 20)
checks.append((f"gate allows {measured}", ok, reason))

passed = sum(1 for _, ok, _ in checks if ok)
for name, ok, detail in checks:
    print("PASS" if ok else "FAIL", name, f"[{detail}]" if detail else "")
print(f"\n{passed}/{len(checks)} conditions met for first comparable ratio {measured}")
sys.exit(0 if passed == len(checks) else 1)
