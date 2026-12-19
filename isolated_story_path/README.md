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

`knowledge_journal.py` records full single-trade-date source bytes, per-row observations, a system-clock UTC recording time, provenance text, and explicit file replacement or retraction. File revisions and row sets are sealed using SQLite triggers. A retracted file can be restored only by an explicit, reasoned reinstatement. It reconstructs a new scratch database from the most recent non-retracted file revisions with trade date and recording time within requested cutoffs, checks stored observations against the file bytes, and calls the existing EQ importer. A BE row is retained as non-EQ interruption evidence but its OHLCV is not admitted to primary EQ bars. The synthetic test sends an initial file, a later interruption observation, a correction and a retraction through that path, then exercises replay and the reader. Timestamps are controlled synthetic values in the tests.

`versioned_event_store.py` is a separate prototype event store. It imports one legacy event run and its membership without modifying the legacy database, stores new versioned event snapshots alongside it, and requires a separate activation step per symbol. It retains run and activation history and rejects changes to sealed event memberships. The tests use both a legacy fixture and actual pilot replay events.

These are experiments and do not close either acceptance gate. They are not wired into app ingestion, the production state/ledger store or publication. The journal supports one canonical source file per date and whole-file corrections/retractions; it cannot recover arrival times for old data, validate provenance, preserve a historical calendar or historical rule configuration, or reconstruct non-EQ OHLCV as primary bars. Recording time is not the time the historical data first became available: cutoffs before the journal began cannot reconstruct that earlier knowledge. The trade-date sanity check compares dates in NSE local time; it does not prove a source was available on that date. SQLite triggers protect normal data writes, not an administrator who can alter schema or files. Only sealed rows are used for reconstruction; a failed scratch reconstruction should be discarded. Full migration, concurrency/failure tests, security and source reconciliation, and end-to-end sealed publication remain open. The story output remains `knowledge_time_status: UNVERIFIED`.

Run all focused isolated tests from the repository root:

```
python -m unittest discover -s isolated_story_path -p 'test_*' -v
```

Activation deliberately permits switching to an older as-of run, including a rollback; the reason is mandatory and the activation is recorded. The prototype has no freshness guard or warning. Reconstruction creates a scratch database in the target directory and links it into place only after successful ingestion; this requires same-filesystem hard-link support. Trigger protections do not defend against a privileged operator modifying schema or database files.

### Additional pilot contracts

The journal uses one strictly increasing UTC recording clock across the whole journal, not a clock per source. The prototype supports one canonical source file per trade date; it does not yet support combining separate benchmark and equity files. Separate journals have no established total ordering. Recording time starts when evidence is journaled and is not proof of earlier source availability.

Reinstatement is permitted only immediately after a retraction and its `previous_revision` identifies that retraction. A replace or retraction requires a current non-retracted revision. The parser requires every file `DATE1` to match the supplied date; the NSE-local recording-date check applies to that validated date. A reconstruction records each selected revision's original `known_at` and source in `reconstruction_sources`, and places that recording time in its scratch `ingest_runs.imported_at`. These fields do not authorize backdating or re-journaling as if evidence had been available earlier.

Scratch databases use `.baranalysis-*.db` names in the target parent directory and are hard-linked into place only after ingestion succeeds. A forced process termination can leave an orphan; there is no automatic sweeper, durability/fsync guarantee or process-kill test. Do not remove a scratch file while another reconstruction may be using it.

Legacy single-run import checks the membership count, each event's content hash, and the source snapshot hash using this pilot's event-hash algorithm. An unknown or incompatible historical hash scheme fails closed; this is not a bulk legacy migration. Active-pointer insert, update and delete are guarded by SQLite triggers requiring a matching activation record, while the API records the reason and pointer change together. These controls do not protect against privileged database/schema modification and do not establish authorization of the person making a change.

### Review edge policies

Reinstatement automatically links to the current retraction for the same date. A caller may supply `linked_retraction_id`; a missing, stale or cross-date value is rejected. A normal-SQL trigger also checks the current predecessor and transition. File bytes are copied into an immutable Python bytes object and the entire file is parsed before the write transaction begins; an invalid file therefore writes nothing. The validated bytes, observations and seal are inserted in one transaction. The parser currently reports the first invalid row, not all invalid rows.

Reconstruction publishes the completed scratch file using a same-directory hard link, which creates the target without overwriting an existing file; this is not a copy-and-delete operation. Names are generated by `mkstemp` and are unique. It is not a durability or orphan-cleanup guarantee.

A new `append()` always uses a new recording timestamp. A reconstructed database retains the earlier journal time in `reconstruction_sources`, but this API cannot re-journal databases, and it does not automatically carry forward structured ancestry when source bytes are recorded again. Any such ancestry needs an explicit future design.

Legacy import requires the caller to declare `sha256-json-v1`; unrecognized declarations and any hash mismatch are rejected. The legacy source does not itself identify its hash format, so the declaration must be justified separately; this is not automatic format discovery.

Proposed future cross-source policy: for one shared knowledge cutoff T, select each source's latest eligible evidence recorded no later than T and explicitly show sources that were not yet available. A bar recorded at T1 and an index recorded later at T2 would therefore yield a bars-only view at T1.5. This policy and source readiness checks are not implemented; the current one-file-per-date journal cannot represent the two independent sources and must not be used for multi-source stories.

## First-story path (isolated)

`milestone1.story_layer1()` now combines the existing EQ metrics and gates into one `availability` object consumed by the pilot reader. This does not change the application's `metrics_v2.compute_layer1()` API. The first-story mechanism tests, their synthetic versus actual clock boundaries, and the decision to defer real DIACABS lifecycle validation are documented in `DIACABS_FIRST_STORY_ACCEPTANCE.md`. The versioned event store is not called by those acceptance tests. The wider milestone and production integration remain open.
