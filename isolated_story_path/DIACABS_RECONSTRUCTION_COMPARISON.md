# DIACABS: reconstruction comparison

Research-only comparison for trade date 2026-12-03. The journal recorded the retained source extracts at 2026-12-19T10:01:33.332792+00:00; this is current recording time, not evidence that they were available at the historical market cutoff. The retained files contain extracted DIACABS rows and are not an independently verified download receipt for complete NSE files.

## Like-for-like EQ pilot

The journal ingested 85 retained daily extracts and reconstructed a fresh temporary database. It produced 23 EQ bars and 62 BE observations. Compared with `DIACABS_EQ_Pilot_20261203/diacabs_eq_pilot.sqlite` through the selected date:

- Eight numeric bar fields across all 23 EQ sessions: no differences.
- Series, delivery status and placeholder tokens: no differences.
- Non-EQ date/series observations and interruption interval: no differences. The observed interruption starts 4 August and the first resumed EQ date is 3 November.
- Full Layer 1 payload, replay state and event lists: no differences for the selected date and this engine version. Both event lists are **empty**, so this does not validate interruption of an actual candidate.
- Scratch SQLite integrity check: ok.

## Available legacy database copy

The supplied `vsa_inspect.db` working copy has 188 DIACABS bars through 3 December. Its 23 dates overlapping the EQ pilot agree on the eight numeric fields. It has no series column, so its other rows cannot be assumed EQ and a like-for-like EQ replay was not performed. It contains 0 stored DIACABS `state_events_v3` rows and 0 DIACABS `reports` rows through that date. Thus this copy provides neither a stored lifecycle to compare nor evidence that an earlier DIACABS story was saved. This copy is not asserted to be the user's live database.

## Availability and the short-baseline boundary

The exact keys `baseline_unreliable`, `delivery_unavailable` and `week_complete` are absent from `compute_layer1()`. Layer 1 does expose `baseline_sessions_used`, `baseline_delivery_sessions_used`, `delivery_complete`, `delivery_metrics_meaningful`, `week_partial`, `week_data_complete`, `week_status`, and weekly baseline fields. Separate daily and weekly gates supply eligibility and reasons. These are related values, not necessarily interchangeable flags. In particular `week_data_complete=true` on 3 December accompanies `week_partial=true`: it is not a completed weekly candle.

On 3 December, the daily gate permits price/volume and delivery; 20 baseline and delivery observations are reported. The weekly gate withholds comparison because the week is in progress and the prior comparable weekly baseline is insufficient.

On 16 November, Layer 1 reports **8** prior sessions and returns NULL for spread and volume ratios. The story says the comparison is unavailable and emits no ratio. It does **not** yet say `8 of 20`; surfacing the count from Layer 1 and providing the agreed explicit availability contract remain work for the next story-wiring step.

## Verification and limits

Run from the repository root:

```sh
python isolated_story_path/compare_diacabs_reconstruction.py --legacy /path/to/vsa_inspect.db
python -m unittest discover -s isolated_story_path -p 'test_diacabs_comparison.py' -v
```

The comparison uses temporary journal and reconstruction files; the legacy copy is queried with SQLite read-only mode. The pilot metrics and replay functions use ordinary SQLite connections but the tested paths do not intentionally write. The negative-control test changes 3 December close in a disposable copy and confirms that the comparison reports changed bar and metric data. It also checks that the eight-session story withholds a ratio. The initial test assertion incorrectly searched for `unavailable` in a sentence that said `not yet available`; it was corrected to check the reader's actual unavailability wording.

This is the requested diagnostic step, not the late-observation/correction acceptance test, a historical point-in-time publication, proof of old-story retention, or a full project-suite run. The versioned event store was not used. Main application and real database were not changed.
