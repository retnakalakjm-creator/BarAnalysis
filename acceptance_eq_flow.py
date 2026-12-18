"""EQ-only flow acceptance (rev 3.11), exercising the real implementation on a FRESH WORKING COPY.
Source: the 64 supplied daily files (3 Aug to 3 Nov 2026), filtered to DIACABS, SBIN, SFL and ingested under the EQ-only
default. Checks each step this dataset can evidence; steps that need data after 3 Nov 2026 are reported separately and
are not counted as passed. Exit 0 only when every evidenced step passes. Never run against the real database."""
import argparse, csv, datetime as dt, io, os, re, shutil, sqlite3, sys, tempfile, zipfile
import milestone1 as M
import state_engine as S

ap = argparse.ArgumentParser()
ap.add_argument("--zip", default=os.environ.get("BARANALYSIS_SOURCE_ZIP", "DIACABS_source_check.zip"))
args = ap.parse_args()
if not os.path.exists(args.zip):
    sys.exit(f"source ZIP not found: {args.zip}")

tmp = tempfile.mkdtemp()
db = os.path.join(tmp, "fresh_working.db")
c0 = sqlite3.connect(db)
c0.executescript("""CREATE TABLE bars (symbol TEXT, date TEXT, prev_close REAL, open REAL, high REAL, low REAL,
  close REAL, volume REAL, deliv_qty REAL, deliv_pct REAL, PRIMARY KEY (symbol, date));
  CREATE TABLE holidays (date TEXT PRIMARY KEY);""")
c0.commit(); c0.close()
M.migrate_schema(db)

z = zipfile.ZipFile(args.zip)
names = sorted((n for n in z.namelist() if n.endswith(".csv")),
               key=lambda n: dt.datetime.strptime(re.search(r"_(\d{8})\.csv$", n)[1], "%d%m%Y"))
KEEP = {"DIACABS", "SBIN", "SFL"}
for n in names:
    rdr = csv.reader(io.StringIO(z.read(n).decode("utf-8-sig")))
    header = next(rdr)
    rows = [r for r in rdr if len(r) >= len(header) and r[0].strip() in KEEP]
    out = os.path.join(tmp, os.path.basename(n))
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f); w.writerow(header); w.writerows(rows)
    M.ingest_file(db, out, "run-" + os.path.basename(n))

def q(sql, args=()):
    c = sqlite3.connect(db); r = c.execute(sql, args).fetchall(); c.close(); return r

steps = []          # (name, passed, detail, evidenced)
def step(name, ok, detail="", evidenced=True):
    steps.append((name, bool(ok), detail, evidenced))

# 1. EQ-only primary history
step("DIACABS BE sessions are not in primary bars",
     q("SELECT COUNT(*) FROM bars WHERE symbol='DIACABS' AND series='BE'")[0][0] == 0)
step("DIACABS 62 BE observations retained as evidence",
     q("SELECT COUNT(*) FROM non_eq_observations WHERE symbol='DIACABS' AND series='BE'")[0][0] == 62)
step("DIACABS EQ on 3 Aug and 3 Nov in primary bars",
     q("SELECT COUNT(*) FROM bars WHERE symbol='DIACABS' AND series='EQ' AND date IN ('2026-08-03','2026-11-03')")[0][0] == 2)

# 2. observed interruption, with evidence
ints = q("SELECT observed_series, first_non_eq_session, last_eq_before, first_eq_after, status, cause "
         "FROM series_interruptions WHERE symbol='DIACABS'")
step("DIACABS interruption: BE from 4 Aug, last EQ 3 Aug, resumes 3 Nov, closed",
     ints == [("BE", "2026-08-04", "2026-08-03", "2026-11-03", "closed", "observed_non_eq_series:BE")], str(ints))
step("No same-day alternates for DIACABS", q("SELECT COUNT(*) FROM same_day_alternates WHERE symbol='DIACABS'")[0][0] == 0)
step("SBIN has EQ history and no interruption",
     q("SELECT COUNT(*) FROM bars WHERE symbol='SBIN' AND series='EQ'")[0][0] == 64 and
     q("SELECT COUNT(*) FROM series_interruptions WHERE symbol='SBIN'")[0][0] == 0)

# 3. gate: no baseline spans the interruption
g = M.gate_daily(db, "DIACABS", "2026-11-03", window_sessions=20)
step("Baseline for 3 Nov is withheld by the interruption, with its reason",
     not g["price_volume"]["allowed"] and any("interruption from 2026-08-04 overlaps" in r
                                             for r in g["price_volume"]["reasons"]), str(g["price_volume"]["reasons"][:2]))
g2 = M.gate_daily(db, "DIACABS", "2026-08-03", window_sessions=20)
step("3 Aug (first session in the window) is withheld: its baseline precedes the supplied data",
     not g2["price_volume"]["allowed"] and any("missing from baseline" in r for r in g2["price_volume"]["reasons"]),
     str(g2["price_volume"]["reasons"][:2]))

# 4. replay runs on the real implementation with interruptions present
try:
    st, ev = S.replay(db, "DIACABS", "2026-11-03")
    step("Replay completes for DIACABS with the interruption present", True, f"{len(ev)} events")
except Exception as e:
    step("Replay completes for DIACABS with the interruption present", False, f"{type(e).__name__}: {e}")

# steps that need later data, reported but not counted as failures of this milestone
step("First comparable Daily ratio after resumption (3 Dec 2026): 20 post-resumption EQ sessions",
     False, "needs EQ evidence after 3 Nov 2026 (not in this dataset); unknown-series provenance still open",
     evidenced=False)
step("Story resumes with available evidence after resumption", False,
     "story generation is outside this milestone", evidenced=False)

evidenced = [s for s in steps if s[3]]
passed = sum(1 for s in evidenced if s[1])
for name, ok, detail, ev in steps:
    tag = "PASS" if ok else ("FAIL" if ev else "DEFERRED")
    print(tag, name, f"[{detail}]" if detail and not ok else "")
print(f"\n{passed}/{len(evidenced)} evidenced flow steps pass; {len(steps)-len(evidenced)} step(s) deferred to later data")
print("working copy:", db)
shutil.rmtree(tmp, ignore_errors=True) if passed == len(evidenced) else None
sys.exit(0 if passed == len(evidenced) else 1)
