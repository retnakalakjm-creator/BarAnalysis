# Isolated interruption pilot — review only

Base: BarAnalysis commit 168a3d9ef44bd2707d1152146504b23144f9ef64, `repo_snapshot/src`. No repository or real database changes have been made. The diff is a pilot, not an authorized production migration.

## Changes

* Bound the current-week interruption query by the requested session date.
* Give interrupted candidates the first non-EQ session as the event date; do not attach an EQ candle from another date as its payload. Keep resumption in the interruption record.
* Use pilot rules version `3g-interruption-pilot-v1`. Reject persistence when the current active event history has a different rules version. This is a guard, not a migration strategy.
* Update the former test expecting the resumption date. Add six regression tests including DIACABS-shaped dates, event identity, persistence, date cutoff, and version isolation.

## Validation and limits

The focused command `python -m unittest -v test_interruption_contract test_eq_enforcement test_gate_weekly test_state_run_contract` passed 21 tests. The correction/retraction test exercises persistence by changing event inputs directly; it does not test source-file correction or retraction end to end.

The cutoff handles effective session dates only. Existing derived interruption data and bars do not preserve enough historical, immutable knowledge-time information to reconstruct what was actually ingested by an arbitrary prior cutoff. A late-entered, backdated observation or a later correction may still change an earlier reading. No observed_at or full point-in-time input versioning has been implemented. Historical as-of results must not be described as verified knowledge-time results. Full source correction/retraction and end-to-end publication behavior remain to be implemented and tested.

Full unittest discovery ran 359 tests: four errors and two skips. Two test_review_followups errors arise because mocks do not accept the current primary_scope keyword; both errors also occur against the unmodified base. Two test_migration errors are caused by the new rules-version guard: those existing tests expect legacy histories to migrate automatically, but this pilot refuses to mix versions. The interaction needs a proper isolated migration or version-partitioned persistence design before acceptance. No changes to those tests were made here.

Apply the patch only to a separate checkout of the stated base, and copy the accompanying regression test into repo_snapshot/src before running. No patch is intended for the real database or production workflow.
