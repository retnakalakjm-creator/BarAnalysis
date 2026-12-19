"""Layer 2 calibration harness, implementing CALIBRATION_PROTOCOL.md v1.

The constants below are the protocol's. They are not tuned. Any change requires a new protocol version.

Usage:
    python calibration.py --db "C:\\Users\\User\\vsa\\vsa.db" --symbols SBIN SFL --as-of 2026-12-08
"""
import argparse
import json
import sqlite3
import statistics
from collections import Counter, defaultdict

import metrics_v2 as M
import state_engine as S

PROTOCOL_VERSION = "v1"
# v1 measures outcomes of candidates conditioned on the events within their own horizon. That is a
# classification of candidates after the fact, not a prospective prediction. A predictive claim needs a
# separately versioned protocol with decision-point features (see CALIBRATION_PROTOCOL.md, section 13).
ESTIMAND = "event_conditioned_v1"
EVENT_CONDITIONED_VALIDATED = "validated (event-conditioned)"
HORIZON = 10                       # usable sessions after the opening session
SPLIT_DATE = "2026-08-31"          # candidates opened on or before this are training; after, validation
MIN_VALIDATION_CANDIDATES = 30
MIN_VALIDATION_SYMBOLS = 3
MIN_DIFFERENCE_PCT_POINTS = 1.0
LABELS = ("CONFIRMED", "FAILED", "CHALLENGED_UNRESOLVED", "NO_RESOLUTION")


def usable_sessions(db, symbol, as_of):
    """Usable sessions up to as_of. One rule, shared with the replay (state_engine._usable): a normal
    session that is clean, meaning valid OHLC, valid positive volume, and no unexplained price break.
    test_calibration_v1_review checks the two definitions agree on every session type."""
    # same primary scope as the replay that the candidates come from (S.DEFAULT_PRIMARY_SCOPE: EQ on the EQ workflow)
    df = M.load_bars(symbol, as_of, db, primary_scope=S.DEFAULT_PRIMARY_SCOPE)
    keep = (~df["special"]) & df["clean"]
    sub = df.loc[keep, ["date", "open", "high", "low", "close"]].reset_index(drop=True)
    return sub


def label_for(events_upto_horizon):
    """Protocol section 5. The first of CONFIRMED or FAILED decides; otherwise a challenge or none.
    Returns (label, broken_within_horizon)."""
    statuses = [e["status"] for e in events_upto_horizon]
    terminal = [s for s in statuses if s in (S.CONFIRMED, S.FAILED)]
    broken = S.BROKEN in statuses
    if terminal and terminal[0] == S.CONFIRMED:
        return "CONFIRMED", broken
    if terminal and terminal[0] == S.FAILED:
        return "FAILED", False
    if S.CHALLENGED in statuses:
        return "CHALLENGED_UNRESOLVED", False
    return "NO_RESOLUTION", False


def candidate_rows(db, symbol, as_of):
    """One row per candidate on this symbol, evaluated at as_of. Each candidate appears once."""
    sessions = usable_sessions(db, symbol, as_of)
    pos = {d: i for i, d in enumerate(sessions["date"])}
    state, events = S.replay(db, symbol, as_of)
    rows, excluded = [], []
    for cand in state["candidates"]:
        cid = cand["id"]
        base = {"symbol": symbol, "candidate_id": cid, "opened": cand["opened"],
                "rules_version": S.RULES["version"], "split": "train" if cand["opened"] <= SPLIT_DATE else "validation"}
        if cand["opened"] not in pos:
            excluded.append({**base, "reason": "opening session not usable"})
            continue
        i = pos[cand["opened"]]
        if i + HORIZON >= len(sessions):
            excluded.append({**base, "reason": "horizon not observable by dataset end"})
            continue
        level = cand["level"]
        horizon_date = sessions["date"].iloc[i + HORIZON]
        evs = [e for e in events if e["candidate_id"] == cid and e["event_date"] <= horizon_date]
        label, broken = label_for(evs)
        window = sessions.iloc[i + 1: i + HORIZON + 1]
        rows.append({
            **base,
            "level": level,
            "horizon_date": horizon_date,
            "label": label,
            "broken_within_horizon": broken,
            "fwd_close_pct": (float(window["close"].iloc[-1]) / level - 1) * 100,
            "max_adverse_pct": (float(window["low"].min()) / level - 1) * 100,
            "max_favourable_pct": (float(window["high"].max()) / level - 1) * 100,
        })
    return rows, excluded


def store_rules_versions(db, symbols=None):
    """Rules versions present anywhere in the persisted store. The guard is deliberately database-wide:
    `symbols` is accepted for interface stability and is not used, so a foreign-version row for an
    unrelated stock also blocks the run. A store holding another version is refused, because this
    harness replays the current version only and cannot tell which version generated a historical row.
    Comparing versions needs a harness that reads the persisted runs."""
    found = set()
    with sqlite3.connect(db) as c:
        for table in ("state_event_log", "outcome_ledger_v2"):
            if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                for (v,) in c.execute(f"SELECT DISTINCT rules_version FROM {table}"):
                    found.add(v)
    return found


def build_dataset(db, symbols, as_of):
    foreign = store_rules_versions(db, symbols) - {S.RULES["version"]}
    if foreign:
        raise ValueError(f"store holds rules versions {sorted(foreign)}; this harness supports only "
                         f"{S.RULES['version']}. Mixed-version calibration is refused.")
    rows, excluded = [], []
    for sym in symbols:
        r, e = candidate_rows(db, sym, as_of)
        rows += r
        excluded += e
    keys = [(r["symbol"], r["candidate_id"]) for r in rows + excluded]
    assert len(keys) == len(set(keys)), "a candidate was counted more than once (evaluable or excluded)"
    return rows, excluded


def summarise(rows, excluded):
    """Counts and medians per rules version, label and split. Refuses to pool rules versions."""
    versions = {r["rules_version"] for r in rows} | {e["rules_version"] for e in excluded}
    report = {"protocol": PROTOCOL_VERSION, "estimand": ESTIMAND, "predictive_claims_supported": False,
              "rules_versions": sorted(versions), "horizon_sessions": HORIZON, "split_date": SPLIT_DATE,
              "versions": {}}
    for v in sorted(versions):
        vr = [r for r in rows if r["rules_version"] == v]
        ve = [e for e in excluded if e["rules_version"] == v]
        counts = defaultdict(lambda: defaultdict(int))
        for r in vr:
            counts[r["split"]][r["label"]] += 1
        medians = {}
        for split in ("train", "validation"):
            for label in LABELS:
                vals = [r["fwd_close_pct"] for r in vr if r["split"] == split and r["label"] == label]
                if vals:
                    medians[f"{split}:{label}"] = round(statistics.median(vals), 4)
        report["versions"][v] = {
            "evaluable": len(vr),
            "excluded": len(ve),
            "excluded_reasons": dict(Counter(e["reason"] for e in ve)),
            "counts": {s: dict(c) for s, c in counts.items()},
            "median_fwd_close_pct": medians,
            "evidence": {label: evidence_status(vr, label) for label in LABELS},
            # share of candidates per symbol and label, so concentration in one stock stays visible
            "per_symbol": {sym: dict(Counter(r["label"] for r in vr if r["symbol"] == sym))
                           for sym in sorted({r["symbol"] for r in vr})},
        }
    return report


def evidence_status(rows, label):
    """descriptive, in-sample signal, or validated, per protocol section 9 and 10."""
    def diff(split):
        inside = [r["fwd_close_pct"] for r in rows if r["split"] == split and r["label"] == label]
        outside = [r["fwd_close_pct"] for r in rows if r["split"] == split and r["label"] != label]
        if not inside or not outside:
            return None
        return statistics.median(inside) - statistics.median(outside)

    train_diff = diff("train")
    val = [r for r in rows if r["split"] == "validation" and r["label"] == label]
    val_diff = diff("validation")
    if (len(val) >= MIN_VALIDATION_CANDIDATES
            and len({r["symbol"] for r in val}) >= MIN_VALIDATION_SYMBOLS
            and val_diff is not None and train_diff is not None
            and (val_diff > 0) == (train_diff > 0)
            and abs(val_diff) >= MIN_DIFFERENCE_PCT_POINTS):
        return EVENT_CONDITIONED_VALIDATED
    if train_diff is not None and train_diff != 0:
        return "in-sample signal"
    return "descriptive"


def dataset_metadata(db, symbols, as_of):
    """Per symbol: the usable sessions the harness could see (first, last, count) and the as-of date."""
    out = []
    for sym in symbols:
        s = usable_sessions(db, sym, as_of)
        out.append({"symbol": sym,
                    "usable_sessions": int(len(s)),
                    "first_usable_session": s["date"].iloc[0] if len(s) else None,
                    "last_usable_session": s["date"].iloc[-1] if len(s) else None})
    return {"as_of": as_of, "symbols": out}


def main():
    ap = argparse.ArgumentParser(description="Layer 2 calibration per CALIBRATION_PROTOCOL v1")
    ap.add_argument("--db", required=True)
    ap.add_argument("--symbols", nargs="+", required=True)
    ap.add_argument("--as-of", required=True)
    args = ap.parse_args()
    rows, excluded = build_dataset(args.db, args.symbols, args.as_of)
    report = summarise(rows, excluded)
    report["dataset"] = dataset_metadata(args.db, args.symbols, args.as_of)
    print(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    main()
