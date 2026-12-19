"""SUPERSEDED (rev 3.10 all-series scope). Current DIACABS acceptance is acceptance_eq_flow.py (rev 3.11).
DIACABS acceptance (OPERATIONAL_DESIGN_REV3_9 section 8) on a WORKING COPY built from the supplied source files.
The real database is not touched. Source: DIACABS_source_check.zip (64 daily files, 3 Aug to 3 Nov 2026)."""
import csv, glob, io, os, re, shutil, sqlite3, tempfile, zipfile
import milestone1 as M
M.DEFAULT_PRIMARY_SCOPE = "ALL"   # SUPERSEDED all-series scope: BE regime is allowed by design here

import argparse, sys
_ap = argparse.ArgumentParser(description="DIACABS acceptance on a working copy. Exit code 0 only if every check passes.")
_ap.add_argument("--zip", default=os.environ.get("BARANALYSIS_SOURCE_ZIP", "DIACABS_source_check.zip"),
                 help="ZIP of the 64 original daily files (or set BARANALYSIS_SOURCE_ZIP)")
ZIP = _ap.parse_args().zip
if not os.path.exists(ZIP):
    sys.exit(f"source ZIP not found: {ZIP}")
KEEP = {"DIACABS", "SBIN", "SFL"}
tmp = tempfile.mkdtemp()
legacy = os.path.join(tmp, "legacy.db")
c = sqlite3.connect(legacy)
c.executescript("""CREATE TABLE bars (symbol TEXT, date TEXT, prev_close REAL, open REAL, high REAL,
  low REAL, close REAL, volume REAL, deliv_qty REAL, deliv_pct REAL, PRIMARY KEY (symbol, date));
  CREATE TABLE holidays (date TEXT PRIMARY KEY);""")
c.commit(); c.close()
work = os.path.join(tmp, "working.db")
shutil.copy(legacy, work)
M.migrate_schema(work)

z = zipfile.ZipFile(ZIP)
names = sorted(n for n in z.namelist() if n.endswith(".csv"))
def file_date(n):
    m = re.search(r"_(\d{2})(\d{2})(\d{4})\.csv$", n)
    return f"{m[3]}-{m[2]}-{m[1]}"
names.sort(key=file_date)
for n in names:
    raw = z.read(n).decode("utf-8-sig")
    rdr = csv.reader(io.StringIO(raw))
    header = next(rdr)
    rows = [r for r in rdr if len(r) >= len(header) and r[0].strip() in KEEP]
    out = os.path.join(tmp, os.path.basename(n))
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f); w.writerow(header); w.writerows(rows)
    M.ingest_file(work, out, "run-" + file_date(n), primary_scope="ALL")   # SUPERSEDED rev 3.10 scope: keeps BE rows

results = []
def chk(name, ok, detail=""):
    results.append((name, ok, detail))

def q(sql, args=()):
    cc = sqlite3.connect(work); r = cc.execute(sql, args).fetchall(); cc.close(); return r

chk("03 Aug observed as EQ", q("SELECT series FROM bars WHERE symbol='DIACABS' AND date='2026-08-03'") == [("EQ",)])
tr = M.derive_transitions(work, "DIACABS")
t1 = [t for t in tr if t["first_new_session"] == "2026-08-04"]
t2 = [t for t in tr if t["first_new_session"] == "2026-11-03"]
chk("4 Aug transition EQ->BE", bool(t1) and t1[0]["from_series"] == "EQ" and t1[0]["to_series"] == "BE" and t1[0]["last_old_session"] == "2026-08-03",
    str(t1))
chk("4 Aug transition exact (consecutive expected sessions)", bool(t1) and t1[0]["status"] == "exact", str(t1))
be = q("SELECT COUNT(*) FROM bars WHERE symbol='DIACABS' AND series='BE' AND date BETWEEN '2026-08-04' AND '2026-11-02'")[0][0]
chk("All 62 BE sessions retained", be == 62, f"count={be}")
be_del = q("SELECT COUNT(*) FROM bars WHERE symbol='DIACABS' AND series='BE' AND deliv_qty IS NULL AND deliv_pct IS NULL AND delivery_status='placeholder'")[0][0]
chk("BE Delivery placeholders shown as missing, not zero", be_del == 62, f"missing={be_del}")
chk("BE Delivery never stored as zero", q("SELECT COUNT(*) FROM bars WHERE symbol='DIACABS' AND series='BE' AND (deliv_qty=0 OR deliv_pct=0)")[0][0] == 0)
chk("2 Nov BE and 3 Nov EQ", q("SELECT series FROM bars WHERE symbol='DIACABS' AND date='2026-11-02'") == [("BE",)]
    and q("SELECT series FROM bars WHERE symbol='DIACABS' AND date='2026-11-03'") == [("EQ",)])
t3 = [t for t in tr if t["first_new_session"] == "2026-11-03"]
chk("3 Nov transition BE->EQ, exact in the checked files", bool(t3) and t3[0]["from_series"] == "BE" and t3[0]["status"] == "exact", str(t3))
chk("Daily ratios: no period across 4 Aug transition", not M.daily_ratio_allowed(work, "DIACABS", "2026-08-10", 20)[0])
chk("Daily ratios: no period across 3 Nov transition", not M.daily_ratio_allowed(work, "DIACABS", "2026-11-10", 20)[0])
ok_inside, why_inside = M.daily_ratio_allowed(work, "DIACABS", "2026-10-21", 20)
chk("Daily ratio fully inside the BE regime is allowed", ok_inside, why_inside)
dv, reason = M.delivery_visible(work, "DIACABS", "2026-08-05")
chk("BE delivery reader wording", dv is None and reason == "Delivery was not reported in the source for this session.", reason)
d11, r11 = M.delivery_visible(work, "DIACABS", "2026-09-11")
chk("11 Sep Delivery quarantined (DIACABS)", d11 is None and "pending reconciliation" in r11, r11)
p11 = M.price_visible(work, "SBIN", "2026-09-11")
pd11 = M.price_visible(work, "DIACABS", "2026-09-11")
chk("11 Sep DIACABS price and volume available (BE session, independently valid)", pd11 is not None and pd11["close"] is not None and pd11["volume"] is not None and not pd11["under_review"], str(pd11))
chk("11 Sep price and volume available for control stock", p11 is not None and p11["close"] is not None and p11["volume"] is not None)
chk("EQ control stock keeps EQ series", q("SELECT COUNT(*) FROM bars WHERE symbol='SBIN' AND series='EQ'")[0][0] >= 60)
chk("Weekly: 3 Aug week labelled mixed, excluded", M.weekly_composition(work, "DIACABS", "2026-08-03") == ("mixed_series_week", True))
chk("Weekly: 10 Aug week is BE-only and follows BE (transition was 4 Aug), ordinary single-series week", M.weekly_composition(work, "DIACABS", "2026-08-10") == ("single_series_week", False))
chk("Weekly: 2 Nov week (BE then EQ on 3 Nov) labelled mixed, excluded", M.weekly_composition(work, "DIACABS", "2026-11-02") == ("mixed_series_week", True))
chk("Conflicts recorded for DIACABS: none expected in clean replay", len(q("SELECT * FROM conflicts WHERE symbol='DIACABS'")) == 0)
chk("Integrity check", q("PRAGMA integrity_check")[0][0] == "ok")

passed = sum(1 for _, ok, _ in results if ok)
for name, ok, detail in results:
    print(("PASS" if ok else "FAIL"), name, ("  [" + detail + "]") if detail and not ok else "")
print(f"\n{passed}/{len(results)} checks passed")
shutil.rmtree(tmp, ignore_errors=True) if passed == len(results) else None
sys.exit(0 if passed == len(results) else 1)
print("working copy:", work)
