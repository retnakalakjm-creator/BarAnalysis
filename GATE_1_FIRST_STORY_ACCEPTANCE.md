# Gate 1 — DIACABS isolated story path

**Status: isolated mechanism checks passed; not production or historical-publication acceptance.** This record fixes the boundary of the first-story experiment. The original isolated implementation is [e783473](https://github.com/retnakalakjm-creator/BarAnalysis/commit/e7834734d61964916374d57d079894848f80b9c4); this record and the Delivery follow-up reside on the same review branch.

## Claim

For the retained DIACABS range, 3 August–3 December 2026, the isolated Layer 1 story wrapper combines metrics and eligibility in an availability contract. The Daily reader uses the relevant decision and reason: when its price/volume baseline is unreliable, it emits no range or volume ratio. A separately valid individual Delivery observation can still be shown as supporting context without claiming a reliable Delivery baseline.

In an isolated mechanism test, a delayed source, retraction and synthetically corrected source are journaled, reconstructed and read by the existing metrics, replay and story code. Each knowledge cutoff selects the applicable evidence. The retraction-window reconstruction has no 3 December bar and both story views report unavailable. A separately saved temporary first-story file and a rerun at its earlier cutoff remain unchanged. Source dates and displayed event dates are checked against the effective cutoff; the test does not establish historical calendar or rule availability. The corrected close assertion checks the specific synthetic value ₹360.00 against the earlier ₹364.00, not merely that text changed.

A real-clock check records the 85 retained extracts now and confirms that a 3 December knowledge cutoff reconstructs no bars. A synthetic candidate-and-interruption control verifies that the story reports the event list produced by replay. No versioned event store is needed or called in this acceptance path.

## Non-claims

- The availability wrapper is in `isolated_story_path/milestone1.py`, not the main metric engine or application. The review-branch root `state_engine.py` imports `metrics_v2.py`, while root `app.py` defines its own `compute()` and does not import either metrics module or the state engine. Gate 2 must trace the actual running application path instead of assuming that editing `metrics.py` alone integrates the story.
- Replay on the retained DIACABS sample produced no candidate events. The synthetic lifecycle control does not validate a real DIACABS lifecycle.
- Pre-journal source arrival times remain unverified. Synthetic timestamps and the synthetic close are test fixtures, not historical market claims.
- A temporary test-file copy is not an immutable production report archive. No published-story retention guarantee has been established.
- The full project suite was not rerun. Tests exercise isolated code and do not prove production readiness, deployment, complete calendar/rules point-in-time evidence or privileged-operator tamper resistance.

## Evidence

- `isolated_story_path/test_story_acceptance.py`: `test_eight_prior_sessions_has_contract_reason_and_no_ratio`, `test_story_uses_current_gate_reason_not_a_hardcoded_count`, `test_delivery_gate_failure_does_not_suppress_valid_price_ratios`, `test_synthetic_late_source_retraction_and_correction_mechanism`, `test_real_recording_time_does_not_claim_knowledge_on_3_december`, and `test_synthetic_reconstructed_candidate_is_interrupted_and_story_matches`.
- `isolated_story_path/DIACABS_FIRST_STORY_ACCEPTANCE.md`: scenario, date-range and limitations; `isolated_story_path/TEST_RESULTS.md`: exact commands and results.
- The `8 of 20` words come from Layer 1's failing gate, not from a hard-coded reader branch. The test asserts the current reason appears and a negative control changes the reason to detect stale reader text.
- Gate decisions are scoped: a failed weekly or Delivery-baseline gate does not automatically suppress independently allowed price/volume ratios. A measured Muhurat session is different: the existing engine classifies it as non-normal and deliberately suppresses ordinary derived ratios. A Muhurat observation excluded from an ordinary baseline does not by itself invalidate the baseline.

## Next gates

**Gate 2 — main-code integration candidate:** locate the application's active Layer 1 and story entry points, integrate the agreed contract there without changing the real database, and compare its results against Gate 1 on a fresh, source-reconciled database copy. This is a reviewable integration candidate, not a production release. Do not infer EQ series for the legacy database. Any actual deployment or database migration remains separate.

**Gate 3 — real DIACABS lifecycle:** when a verified DIACABS range with a genuine candidate exists, test that lifecycle through correction and replay. The existing synthetic control stays labelled synthetic until then.

Versioned event-store wiring, multi-source synchronization, external anchoring, outcome-ledger calibration, full legacy migration, RAG and whole-market coverage remain outside Gates 1–3 unless a concrete acceptance case requires one.
