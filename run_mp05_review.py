"""Offline MP-05 review on a disposable copy of the pinned research pilot."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3

import app
import market_story_structured as story
import market_story_grounded as grounded

PILOT_SHA = "8ce17526d122a6bf118aff491a396c11357f814c595b242ec88cf038f7a060ba"
IDS = ("01", "02", "03", "06", "08", "09", "10")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(pilot):
    import tempfile
    pilot = Path(pilot).resolve()
    before = sha(pilot)
    if before != PILOT_SHA:
        raise ValueError("pilot SHA-256 differs from frozen source")
    ref = json.loads(Path(__file__).with_name("G3_RESEARCH_REFERENCE.json").read_text(encoding="utf-8"))
    cases = {c["id"]: c for c in ref["cases"]}
    result = {"version": story.VERSION, "pilot_sha256": before, "cases": [],
              "usefulness": "REQUIRES_REVIEW", "real_lifecycle_slot": "BLOCKED",
              "real_weekly_20_slot": "BLOCKED"}
    with tempfile.TemporaryDirectory(prefix="mp05-") as tmp:
        copy = Path(tmp) / "review.db"
        with closing(sqlite3.connect(pilot.as_uri() + "?mode=ro", uri=True)) as src:
            with closing(sqlite3.connect(copy)) as dst:
                src.backup(dst)
        copy_before = sha(copy)
        with closing(sqlite3.connect(copy.as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            for ident in IDS:
                case = cases[ident]
                day, view = case["date"], case["view"]
                f = app.capture_story_on(db, "DIACABS", day)
                frozen_hash = app.evidence_hash(f, view, schema="story-evidence-v1")
                if frozen_hash != case["current_evidence_sha256"]:
                    raise ValueError("frozen evidence mismatch for " + ident)
                text = story.render(f, view)
                story.validate(text, f, view)
                # Repeat capture and rendering independently within the snapshot.
                again = app.capture_story_on(db, "DIACABS", day)
                if (app.evidence_hash(again, view) != app.evidence_hash(f, view)
                        or story.render(again, view) != text):
                    raise ValueError("repeat mismatch for " + ident)
                events = f["story_evidence"]["lifecycle_events"]
                if any(ev["event_date"] > day for ev in events):
                    raise ValueError("future lifecycle event")
                if any(d >= day for d in f["story_evidence"]["historical_session_references"]):
                    raise ValueError("future session reference")
                grounded.validate(grounded.render(f, view), f, view)
                result["cases"].append({"id": ident, "date": day, "view": view,
                    "frozen_hash": frozen_hash, "technical": "PASS", "text": text,
                    "fields": story.interpret(f, view, replay_verified=True),
                    "usefulness": "NOT_REVIEWED"})
            db.rollback()
        if sha(copy) != copy_before:
            raise ValueError("disposable copy changed")
    if sha(pilot) != before:
        raise ValueError("source pilot changed")
    result["source_unchanged"] = True
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pilot", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = run(args.pilot)
    if args.output:
        # Never overwrite an existing review or database.
        with args.output.open("x", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
    print("Technical PASS: 7/7. Usefulness requires review. G3 remains open.")
