# DIACABS first-story path: isolated acceptance checks

This is a research prototype on the isolated review branch. It is not an application integration, production publication or evidence that a historical source was available on its trade date. The real database is not used by these tests.

## Availability contract

`milestone1.story_layer1()` combines the existing EQ metrics and daily/weekly gates into one story input. Its `availability` object has the same keys for available, paused and unavailable sessions, including `baseline_n`, `baseline_window`, `baseline_reliable`, `delivery_available`, `delivery_baseline_reliable`, `week_complete`, `special_session` and named gates with `passed` and `reason`. A single delivery observation and a rolling delivery baseline are different decisions. The descriptive-only Daily reader may report a valid individual Delivery percentage even when price/volume ratios and the rolling Delivery baseline are unavailable. Unknown values on a missing session are not treated as known facts.

The pilot story reader consumes this contract for availability decisions. On 16 November the engine reports eight prior sessions, and the story repeats the failing gate's `8 of 20 prior sessions` reason without a range or volume ratio. A negative control injects a denied gate when the underlying engine has numeric ratios; the story still emits no ratio. Weekly comparisons remain withheld when their gate fails.

## Knowledge-time mechanism and truth checks

The mechanism test uses synthetic `known_at` times for the retained DIACABS extracts; they do not establish historical availability. A 30 November file is delayed, then the 3 December file is retracted and reinstated with a **synthetically changed close of 360**, not an assertion of a real market correction. The test reconstructs at the earlier, late-file, retraction and corrected cutoffs. It checks that the late file restores the baseline, the retraction makes the session unavailable, the corrected story reflects the synthetic file, no reconstructed bar or recorded event is dated after the requested session, and the earlier story can be reconstructed unchanged. The earlier story is retained as a temporary test file, not as a production report. The replay and story calls leave the reconstructed database bytes unchanged in this test.

The historical-truth check records all 85 retained extracts using the actual current clock. A 3 December 23:59:59 India-time knowledge cutoff includes no revisions, reconstructs no bars and yields an unavailable story. It does not claim to recover knowledge from 3 December. The source extracts and their exchange provenance remain subject to the existing pilot limitations.

## Lifecycle decision

Replay runs on the reconstructed DIACABS database. It produces no DIACABS candidate events through 3 December in the retained 23-EQ-bar pilot. The test checks that both story event lists match that empty replay; this is **not** proof of a real DIACABS lifecycle. The pilot has no later verified DIACABS range in this package.

A separate **synthetic** positive control ingests enough EQ observations to open a candidate, then a BE observation. Replay emits CANDIDATE and INTERRUPTED, and the paused story reports exactly the event list produced by replay. Real DIACABS lifecycle validation is deferred until a verified DIACABS period with candidate events is available.

## Verification and remaining work

Run from the repository root:

```sh
python -m unittest discover -s isolated_story_path -p 'test_story_acceptance.py' -v
python -m unittest discover -s isolated_story_path -p 'test_*' -v
```

The test results are in `TEST_RESULTS.md`. This is an isolated story-path mechanism check, not an accepted historical publication. The regular application has not been wired to `story_layer1`; no versioned event store is called by these acceptance tests. No permanent story/report archive or report publication was implemented. Historical source arrival times, real DIACABS lifecycle evidence, broader calendar/rules point-in-time proof and deployment remain open. Versioned-event-store wiring, cross-source stories, ledger calibration, legacy migration and RAG remain outside this first-story path.
