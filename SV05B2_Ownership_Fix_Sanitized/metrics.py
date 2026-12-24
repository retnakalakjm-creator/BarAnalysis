"""Legacy import/CLI adapter for canonical ordinary EQ Layer 1.

All analytical results come directly from metrics_v2. The payload is the
canonical deterministic engine result (including its provenance, WTD fields
and withholding notes), not a publication approval. Story/report consumers
must use metrics_v2.story_layer1 or application_publication_facts.

The original compute_layer1(symbol, day, db) entry remains. Daily/Weekly
helpers now require a symbol and cutoff instead of an unverified DataFrame;
use metrics_v2's explicitly scoped loader for research inputs.
"""
import argparse
import json

import metrics_v2 as M

DB = M.DB
N = M.N
MIN_WEEK_SESSIONS = M.MIN_WEEK_SESSIONS

# Unused private legacy helpers share the canonical implementations.
_none = M._none
_ratio = M._ratio
_week_start = M._week_start
_direction = M._direction


def load_bars(symbol, day, db=DB):
    return M.load_bars(symbol, day, db, primary_scope="EQ")


def compute_layer1(symbol, day, db=DB):
    return M.compute_equity(symbol, day, db=db)


def daily_metrics(symbol, day, db=DB):
    return M.compute_equity(symbol, day, db=db)["daily"]


def weekly_metrics(symbol, day, db=DB):
    return M.compute_equity(symbol, day, db=db)["weekly"]


def _prior_normal(df, idx, n=N):
    """Retired private selector; baseline selection belongs to the engine."""
    raise NotImplementedError("Use canonical Layer 1 with symbol and cutoff")


def compare_with_app(symbol, day):
    """Retired independent-engine diagnostic, retained with explicit notice."""
    raise NotImplementedError("Historical comparison: see GATE_2_LAYER1_TRACE.md")


def main():
    parser = argparse.ArgumentParser(description="Canonical EQ deterministic metric output")
    parser.add_argument("symbol")
    parser.add_argument("day")
    parser.add_argument("--db", default=DB)
    args = parser.parse_args()
    print(json.dumps(compute_layer1(args.symbol, args.day, args.db), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
