"""Compare full story evidence and rendering on an isolated read-only source."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from time import perf_counter

import app
import market_story_grounded as story
from market_story_cached import capture_story_cached


def capture(source, symbol, cutoff, cache=None):
    start = perf_counter()
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as c:
        c.row_factory = sqlite3.Row
        c.execute("BEGIN")
        facts = (app.capture_story_on(c, symbol, cutoff) if cache is None
                 else capture_story_cached(c, symbol, cutoff, cache))
        rendered = {}
        for view in ("daily", "weekly"):
            text = story.render(facts, view)
            story.validate(text, facts, view)
            rendered[view] = (text, app.evidence_hash(facts, view))
        c.rollback()
    return facts, rendered, perf_counter() - start


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--cache", required=True)
    p.add_argument("--symbol", required=True)
    p.add_argument("--cutoff", required=True)
    args = p.parse_args()
    source = Path(args.db).resolve(strict=True)
    cache = Path(args.cache).resolve()
    if cache == source or cache.exists():
        p.error("Use a new, nonexistent sidecar path")
    baseline, rendered, elapsed = capture(source, args.symbol, args.cutoff)
    print(f"Fresh story + both renders: {elapsed:.3f}s")
    for label in ("First cached story", "Repeated cached story"):
        facts, output, elapsed = capture(source, args.symbol, args.cutoff, cache)
        # Check the entire facts object, both rendered stories and evidence hashes.
        if json.dumps(facts, sort_keys=True, allow_nan=False) != json.dumps(
                baseline, sort_keys=True, allow_nan=False) or output != rendered:
            raise SystemExit("FAIL: story evidence or rendering differs")
        print(f"{label}: {elapsed:.3f}s parity=PASS")


if __name__ == "__main__":
    main()
