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
