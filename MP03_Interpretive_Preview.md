# MP-03 interpretive preview

This opt-in preview adds deterministic interpretation to the grounded story.
Daily and Weekly remain separate. The existing grounded renderer checks the
evidence and cutoff before interpretation. No analytical engine, Flask route,
database schema or default reader is changed.

Version 3 presents connected paragraphs for the candle, recorded price path,
participation and delivery. It retains dated lifecycle transitions and their
recorded evidence. A dated prior-session boundary is used when the daily close
exits that range. Weekly previews identify an incomplete week explicitly.

A disposable synthetic replay tests CANDIDATE to CONFIRMED, stable identity and
level, and the absence of later evidence in the earlier story. This does not
establish real-market lifecycle acceptance.

The preview relates recorded returns, range position, relative participation,
delivery and lifecycle evidence when available. It preserves withheld comparisons.
A volume observation cannot identify institutional activity. A level comparison
does not establish a new lifecycle transition.

## Windows verification

From the repository root on the preview branch, using the existing virtual
environment:

```powershell
python -B -m unittest test_interpretive_story -v
```

For a read-only preview, set `$pilot` to the existing DIACABS pilot database path:

```powershell
python -B preview_interpretive_story.py --db "$pilot" --symbol DIACABS --cutoff 2026-12-03 --view daily
python -B preview_interpretive_story.py --db "$pilot" --symbol DIACABS --cutoff 2026-12-03 --view weekly
```

Review the narrative against the underlying evidence, particularly historical
cutoffs, unavailable comparisons and dated lifecycle transitions. Real-data
quality acceptance and performance measurement remain open. No provider calls
or RAG retrieval are involved.

## Real SBIN lifecycle check

Use the original SBIN EQ CSV. The validator builds and removes a disposable
SQLite database, using the existing COMBINED importer on a derived file.
Original record numbers, tokens and the original file SHA-256 are retained
in the derived records. This checks replay against that supplied file and
does not independently authenticate the exchange source.

```powershell
python -B validate_mp03_sbin.py --csv "$sbinCsv"
python -B validate_mp03_sbin.py --csv "$sbinCsv" --stories
```

The check covers May 8, 11 and 12, including candidate identity, level,
dated transitions, journal parity, repeat writes and both story views.
