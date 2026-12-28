"""Read-only MP-03 preview. Run from the repository root."""
import argparse
from contextlib import closing
from datetime import date
from pathlib import Path
import sqlite3

import app
import market_story_interpretive as I


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--symbol", required=True)
    parser.add_argument("--cutoff", required=True, type=date.fromisoformat)
    parser.add_argument("--view", choices=("daily", "weekly"), required=True)
    args = parser.parse_args()
    path = args.db.resolve(strict=True)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as c:
        c.row_factory = sqlite3.Row
        c.execute("BEGIN")
        try:
            facts = app.capture_story_on(c, args.symbol.upper(), args.cutoff.isoformat())
            text = I.render(facts, args.view)
            I.validate(text, facts, args.view)
        finally:
            c.rollback()
    print(f"{args.symbol.upper()} | {args.cutoff} | {args.view} | {I.VERSION}\n")
    print(text)


if __name__ == "__main__":
    main()
