"""Read-only source benchmark. Supply a disposable, separate cache path."""
import argparse
from contextlib import closing
import json
import sqlite3
from pathlib import Path
from time import perf_counter

import state_engine as engine
from verified_state_reuse import get_state


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--cache", required=True)
    parser.add_argument("--symbol", required=True)
    parser.add_argument("--cutoff", required=True)
    args = parser.parse_args()
    source = Path(args.db).resolve(strict=True)
    cache = Path(args.cache).resolve()
    if source == cache or (cache.exists() and source.samefile(cache)):
        parser.error("Cache must be separate from source")
    start = perf_counter()
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as c:
        c.row_factory = sqlite3.Row
        c.execute("BEGIN")
        expected = engine.replay(c, args.symbol, args.cutoff, primary_scope="EQ")
        engine.verify_active_replay(c, args.symbol, args.cutoff, expected[1])
        c.rollback()
    print(f"Baseline replay + audit: {perf_counter()-start:.3f}s")
    for i in range(1, 3):
        state, events, hit, timings = get_state(source, cache, args.symbol, args.cutoff)
        # JSON normalizes tuples as persisted by the cache.
        actual = json.dumps([state, events], sort_keys=True, allow_nan=False)
        baseline = json.dumps(expected, sort_keys=True, allow_nan=False)
        if actual != baseline:
            raise SystemExit("FAIL: state or events differ from fresh replay")
        print(f"Run {i}: {'HIT' if hit else 'MISS'} parity=PASS " +
              " ".join(f"{k}={v:.3f}s" for k, v in timings.items()))


if __name__ == "__main__":
    main()
