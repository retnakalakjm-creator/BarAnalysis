# DIACABS Market Story reader — pilot V2

This is an isolated research prototype, not a change to the GitHub repository, the running BarAnalysis application, or the original vsa.db. The Daily and Weekly stories use deterministic templates; no LLM is called. They are recomputed, not saved as original point-in-time publications.

## What changed in the isolated prototype

The synthetic interruption-event date previously changed from 4 August on a during-gap replay to 6 August on a post-resumption replay. The accompanying patch proposes dating the event on the first observed non-EQ session (4 August), with no invented EQ price on that date. The fixture now records the same candidate and interruption date across both replays. A date label is not proof that the source was actually available at the historical cutoff.

This proposal changes an existing contract: the pinned repository's `test_eq_enforcement.AsOfInterruption.test_as_of_after_resumption_remains_interrupted_with_no_outcome` expects the event date to be the first post-resumption EQ session. The unmodified code passes all seven `test_eq_enforcement` tests; the patched pilot passes six and fails that existing test. Do not treat the patch as production-ready or apply it to the main project until the event-date policy and the test expectation are reviewed together. The fix also needs a full project regression using the authoritative, synchronized source and test snapshot.

## Checks actually performed

- A synthetic fixture opens a CANDIDATE on 3 August, records INTERRUPTED on 4 August, and keeps the same event on replay after 6 August. No confirmed/failed outcome is created. The separate pilot reader shows a pause and, after resumption, a baseline-unavailable reading.
- On actual DIACABS pilot data, Daily and Weekly readings pause as of 4 August without displaying the later resumption date; 3 November and 2 December withhold the Daily baseline; 3 December allows the prior-20 Daily baseline; 4 December reports missing EQ data rather than inferring a pause.
- The 3 December Weekly reading is labelled in progress, with fewer than 20 comparable weeks. No completed-week story is asserted.
- The pilot SQLite file's SHA-256 was unchanged by the reader checks: 8ce17526d122a6bf118aff491a396c11357f814c595b242ec88cf038f7a060ba.

The full 47-test lifecycle group could not be established as passing from this GitHub tree: the unmodified control itself had 33 errors and one failure, chiefly because old test fixtures lack the series column required by the current EQ-default replay. The patched copy had the same errors plus the event-date expectation failure noted above. This is separate from the author's prior clean snapshot and does not invalidate that snapshot's reported results.

## Files

- `pilot_story_reader.py`: template reader for Daily and Weekly pilot outputs.
- `state_engine_event_date.patch`: reviewable proposed change to the pinned project engine; it is not applied to the repository.
- `verify_fixture.py`: synthetic lifecycle check that creates a temporary database.
- `story_reader_v2_checks.json`: DIACABS Daily and Weekly outputs from the pilot.
- `diacabs_eq_pilot.sqlite`: the separate DIACABS pilot, not the original vsa.db.

To reproduce, place `metrics_v2.py`, `milestone1.py` and `state_engine.py` from GitHub commit `2842b2f959f5b86967dd831da282b5fe083a6356` beside the reader. Applying the patch is required to reproduce its proposed stable event date. Install the project's pandas and numpy dependencies. Then run `python verify_fixture.py` or `python pilot_story_reader.py --db diacabs_eq_pilot.sqlite --symbol DIACABS --date 2026-12-03 --view weekly`. These commands are for a copy only; no deployment or real-database migration is included.
