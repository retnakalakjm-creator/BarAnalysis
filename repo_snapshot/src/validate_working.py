import sqlite3, sys, json
sys.path.insert(0, "/tmp/m1")
import milestone1 as M
W = "/tmp/dry/working_vsa.db"; B = "/tmp/dry/backup_vsa.db"
out = {}
w = sqlite3.connect(W); b = sqlite3.connect(B)

# 1. no overwrite: every legacy non-NULL value is unchanged
cols = ["prev_close","open","high","low","close","volume","deliv_qty","deliv_pct"]
legacy = {(r[0], r[1]): r[2:] for r in b.execute("SELECT * FROM bars")}
now = {(r[0], r[1]): r[2:10] for r in w.execute("SELECT * FROM bars")}
changed, missing_rows = 0, 0
for k, lv in legacy.items():
    if k not in now:
        missing_rows += 1; continue
    for a, bb in zip(lv, now[k]):
        if a is not None and a != bb:
            changed += 1
out["legacy_rows"] = len(legacy)
out["legacy_rows_missing_after"] = missing_rows
out["legacy_non_null_values_changed"] = changed
out["rows_now"] = w.execute("SELECT COUNT(*) FROM bars").fetchone()[0]
out["rows_added"] = out["rows_now"] - len(legacy)

# 2. legacy NULL-series rows that were filled (enrichment) and what is still unknown
out["series_null_now"] = w.execute("SELECT COUNT(*) FROM bars WHERE series IS NULL").fetchone()[0]
out["series_by_value"] = w.execute("SELECT series, COUNT(*) FROM bars GROUP BY series ORDER BY 2 DESC").fetchall()[:12]
out["enrichment_rows"] = w.execute("SELECT COUNT(*) FROM enrichment_log").fetchone()[0]
out["enrichment_withheld"] = w.execute("SELECT COUNT(*) FROM enrichment_log WHERE old_value='withheld'").fetchone()[0]

# 3. transitions across the whole store
tr = w.execute("SELECT status, COUNT(*) FROM series_transitions GROUP BY status").fetchall()
out["transitions_by_status"] = tr
out["transitions_total"] = sum(n for _, n in tr)
out["diacabs_transitions"] = w.execute("SELECT symbol, from_series, to_series, last_old_session, first_new_session, status, basis FROM series_transitions WHERE symbol='DIACABS'").fetchall()

# 4. DIACABS acceptance on the real copy
out["diacabs_BE_rows_4aug_2nov"] = w.execute("SELECT COUNT(*) FROM bars WHERE symbol='DIACABS' AND series='BE' AND date BETWEEN '2026-08-04' AND '2026-11-02'").fetchone()[0]
out["diacabs_BE_placeholder_missing"] = w.execute("SELECT COUNT(*) FROM bars WHERE symbol='DIACABS' AND series='BE' AND deliv_qty IS NULL AND deliv_pct IS NULL AND delivery_status='placeholder'").fetchone()[0]
out["diacabs_3aug_series"] = w.execute("SELECT series FROM bars WHERE symbol='DIACABS' AND date='2026-08-03'").fetchone()
out["diacabs_3nov_series"] = w.execute("SELECT series FROM bars WHERE symbol='DIACABS' AND date='2026-11-03'").fetchone()
out["diacabs_gate_2026_08_10"] = M.daily_ratio_allowed("/tmp/dry/working_vsa.db", "DIACABS", "2026-08-10", 20)
out["diacabs_gate_2026_11_20"] = M.daily_ratio_allowed("/tmp/dry/working_vsa.db", "DIACABS", "2026-11-20", 20)
out["diacabs_delivery_11sep"] = M.delivery_visible("/tmp/dry/working_vsa.db", "DIACABS", "2026-09-11")
out["diacabs_price_11sep"] = M.price_visible("/tmp/dry/working_vsa.db", "DIACABS", "2026-09-11")

# 5. quarantine: no symbol shows 11 September delivery
q_shown = 0; q_total = 0
for (sym,) in w.execute("SELECT DISTINCT symbol FROM bars WHERE date='2026-09-11'"):
    q_total += 1
    if M.delivery_visible(W, sym, "2026-09-11")[0] is not None: q_shown += 1
out["sep11_symbols"] = q_total; out["sep11_delivery_shown"] = q_shown

# 6. the IIFL collision on 16 Sep
out["iifl_16sep_price_visible"] = M.price_visible(W, "IIFL", "2026-09-16")
out["conflicts_total"] = w.execute("SELECT COUNT(*) FROM conflicts").fetchone()[0]

# 7. engine state tables untouched
out["state_events_v3_rows"] = [w.execute("SELECT COUNT(*) FROM state_events_v3").fetchone()[0], b.execute("SELECT COUNT(*) FROM state_events_v3").fetchone()[0]]
out["outcome_ledger_v2_rows"] = [w.execute("SELECT COUNT(*) FROM outcome_ledger_v2").fetchone()[0], b.execute("SELECT COUNT(*) FROM outcome_ledger_v2").fetchone()[0]]
out["state_tables_identical"] = (w.execute("SELECT * FROM state_events_v3 ORDER BY rowid").fetchall() == b.execute("SELECT * FROM state_events_v3 ORDER BY rowid").fetchall()
                                 and w.execute("SELECT * FROM outcome_ledger_v2 ORDER BY rowid").fetchall() == b.execute("SELECT * FROM outcome_ledger_v2 ORDER BY rowid").fetchall())
out["integrity"] = w.execute("PRAGMA integrity_check").fetchone()[0]
print(json.dumps(out, indent=1, default=str))
