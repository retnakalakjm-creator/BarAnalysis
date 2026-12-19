# Isolated Daily and Weekly story review

This is a research prototype, not an integrated or published Market Story. The copies of `milestone1.py` and `state_engine.py` are isolated pilot versions based on commit `168a3d9ef44bd2707d1152146504b23144f9ef64`; the latter uses the pilot rules version and blocks writing into a store with an active different version. They are not replacements for the application modules.

The reader does not intentionally write to its input database. Its initial SQLite connection uses read-only mode, but its engine and metric helpers open ordinary SQLite connections. Read-only enforcement is therefore not guaranteed across the full call chain.

For a Weekly gate denial the reader exposes the gate reasons, sets `comparison_status` to `WITHHELD`, and provides only descriptive candle fields as `DESCRIPTIVE_ONLY`. Prior-week return and prior-week watch level are not published. If the gate allows comparison, those fields may be shown. `knowledge_time_status` remains `UNVERIFIED`.

Run from the repository root with Python, pandas and numpy installed:

```
python -m unittest discover -s isolated_story_path -p 'test_story_time_demo.py' -v
```

The test resolves `repo_snapshot/src` for the existing test helpers and `DIACABS_EQ_Pilot_20261203/diacabs_eq_pilot.sqlite` for the existing pilot database, relative to the repository root. No database is included in this folder. Tests use temporary copies for writes. The synthetic snapshots test only confirms independent copies remain unchanged; its direct SQL insertion and deletion do not exercise immutable timestamps, real ingestion, or a source correction/retraction workflow.

Knowledge-time evidence, event-version coexistence and migration, and end-to-end story publication remain open. The full project suite has not been rerun as part of this change. In the earlier pilot run, two baseline mocks errored and two migration tests conflicted with the version guard.

## Knowledge-time and version-store experiments

`knowledge_journal.py` records full single-trade-date source bytes, per-row observations, a system-clock UTC recording time, provenance text, and explicit file replacement or retraction. File revisions and row sets are sealed using SQLite triggers. It reconstructs a new scratch database from the most recent non-retracted file revisions with trade date and recording time within requested cutoffs, and calls the existing EQ importer. The synthetic test sends an initial file, a later interruption observation, a correction and a retraction through that path, then exercises replay and the reader. Timestamps are controlled synthetic values in the tests.

`versioned_event_store.py` is a separate prototype event store. It imports one legacy event run and its membership without modifying the legacy database, stores new versioned event snapshots alongside it, and requires a separate activation step per symbol. It retains run and activation history and rejects changes to sealed event memberships. The tests use both a legacy fixture and actual pilot replay events.

These are experiments and do not close either acceptance gate. They are not wired into app ingestion, the production state/ledger store or publication. The journal supports one canonical source file per date and whole-file corrections/retractions; it cannot recover arrival times for old data, validate provenance, preserve a historical calendar or historical rule configuration, or restore a retracted date. SQLite triggers protect normal data writes, not an administrator who can alter schema or files. Only sealed rows are used for reconstruction; a failed scratch reconstruction should be discarded. Full migration, concurrency/failure tests, security and source reconciliation, and end-to-end sealed publication remain open. The story output remains `knowledge_time_status: UNVERIFIED`.

Run all focused isolated tests from the repository root:

```
python -m unittest discover -s isolated_story_path -p 'test_*' -v
```
