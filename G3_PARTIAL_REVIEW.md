# G3 — PARTIAL REVIEW (G3 OPEN)

**0 of 12 current-application narratives formally reviewed. Two required real-data cases remain BLOCKED.** Ten provisional DIACABS cases have had their evidence screened and their separate, isolated Gate 1 reference prose inspected. The reference reader is not the current Flask/model narrative path; its results are preliminary research findings, not ten G3 passes. The set is provisional and must not be called final until all twelve evidence sources are named.

| Mandatory case | Status and unblock condition |
|---|---|
| Real candidate lifecycle | **BLOCKED:** DIACABS EQ replay through 3 Dec 2026 produced zero events. Admit source-verified EQ history for a selected symbol and bounded range where fresh replay produces at least one candidate lifecycle event; ground and review its story. |
| Real 20-week Weekly comparison | **BLOCKED:** on 3 Dec the pilot has three comparable prior weeks and the measured week is in progress. Admit a selected symbol with at least 20 complete comparable prior EQ weeks after any interruption and a completed measured week for which the Weekly gate allows comparison. |

## Evidence and review boundary

- Review base: branch commit `ae6bfe0baf4226d3a3e524ed2e6bfcae141b099f`; current canonical `metrics_v2.py`, `state_engine.py` and `app.py` structured evidence, EQ scope, rules version `3g`.
- Pilot: `DIACABS_EQ_Pilot_20261203/diacabs_eq_pilot.sqlite`, SHA-256 `8ce17526d122a6bf118aff491a396c11357f814c595b242ec88cf038f7a060ba`. It is a research copy and its hash was unchanged by these checks. It contains 23 EQ bars, 3 Aug–3 Dec 2026, and records the BE interruption from 4 Aug to EQ resumption 3 Nov.
- Provenance: 85 user-supplied NSE-derived daily extracts; `source/diacabs_rows.json` records original supplied GitHub commit, full-file path, Git blob and row number. The extracted one-symbol CSV hash is **not** a full-market-file hash. Source content was reviewed as supplied; direct exchange retrieval and historical arrival times were not independently verified.
- Independently compared the 23 stored EQ bars with the corresponding retained source extracts: date/series and previous close, OHLC, traded volume, Delivery quantity and Delivery percentage matched. This is reconciliation to the supplied extracts, not independent authentication of their NSE origin.
- Each case's current-path structured evidence was computed twice from one read snapshot with the same effective cutoff and compared by `app.evidence_hash`; all ten matched. A separate scratch-copy check removed bars after each cutoff and reproduced each full-snapshot hash. The latter tests later **bars**, not all metadata or historical knowledge time. No live model provider or cached report archive was used.
- Reviewer: assistant self-review against the frozen criteria; not an independent external review. No production stories or provider output were reviewed. The isolated reference uses deterministic templates, has no model prompt version, and is not a reviewed instance of either `daily-prompt-v1` or `weekly-prompt-v1`. The ten exact reference prose instances and structured evidence used for this partial review are retained in `G3_RESEARCH_REFERENCE.json`.

## Provisional cases and preliminary isolated-reference review

All ten have matching current-path structured hashes on repeat and later-bar prefix checks. These checks do not by themselves prove the reference prose is the current application story. The five FAILS below are specific reference-reader findings under the frozen rule: it shows a valid single-session Delivery percentage while its rolling Delivery baseline is unavailable, but does not explicitly name that unavailable Delivery comparison. In cases 01, 02 and 09 the reference also says a prior-period price comparison is unavailable even though the current Layer 1 contract marks close-to-close and gap/intraday comparisons available; that wording can conflate those comparisons with the unavailable prior-20 baseline. No fix was made during this review. “No identified failure” means only the bounded checks in this record, not a formal current-application PASS.

| Case | Effective cutoff | View | Evidence focus | Isolated reference prose | Formal current-app story |
|---|---|---|---|---|---|
| 01 | 2026-11-16 | Daily | 8/20; Delivery observation available | **FAIL:** rolling Delivery comparison omitted | NOT REVIEWED |
| 02 | 2026-12-02 | Daily | 19/20; Delivery observation available | **FAIL:** rolling Delivery comparison omitted | NOT REVIEWED |
| 03 | 2026-12-03 | Daily | 20/20; comparable Daily ratios | No identified failure in bounded checks | NOT REVIEWED |
| 04 | 2026-11-08 | Daily | real Muhurat; ordinary comparison withheld | **FAIL:** rolling Delivery comparison omitted | NOT REVIEWED |
| 05 | 2026-11-08 | Weekly | resumption/mixed week; candle unavailable | No identified failure in bounded checks | NOT REVIEWED |
| 06 | 2026-11-27 | Weekly | completed week; prior-20 Weekly withheld | No identified failure in bounded checks | NOT REVIEWED |
| 07 | 2026-12-03 | Weekly | week-to-date; Weekly comparison withheld | No identified failure in bounded checks | NOT REVIEWED |
| 08 | 2026-11-03 | Daily | first EQ resumption day; baseline reset | **FAIL:** rolling Delivery comparison omitted | NOT REVIEWED |
| 09 | 2026-11-25 | Daily | 14/20; short baseline | **FAIL:** rolling Delivery comparison omitted | NOT REVIEWED |
| 10 | 2026-11-20 | Weekly | completed week; prior-20 Weekly withheld | No identified failure in bounded checks | NOT REVIEWED |

Candidate cases 11 and 12 are the two blocked real-data cases in the table above. No synthetic substitution has been made. A separately reviewed actual application story and its prompt version are required before a current-app story can receive a G3 verdict.

## Evidence hashes and source pointers

The hash column is `app.evidence_hash(facts, view)` for this base code and frozen pilot. Prefix equality means only that deleting later bars on a scratch copy did not change that hash. The source column is the retained row extract; the original full-file commit and blob are recorded in `source/diacabs_rows.json`.

| Case | Structured evidence SHA-256 | Later-bar prefix equal | Cutoff row extract |
|---|---|---|---|
| 01 | `fc63b57f16cede703d2d96e136cc6b8eb72057b5feda8bf4d7ea829980ba30ce` | Yes | `20261116_DIACABS.csv` |
| 02 | `e834302d7ed378e1bbc438dc6d063a37c791ad007b1d86c4485c2fbda505b571` | Yes | `20261202_DIACABS.csv` |
| 03 | `ac036541b4a1bec7c75a7728f67c352eef15927185823fbb9f2f1c80ab713d43` | Yes | `20261203_DIACABS.csv` |
| 04 | `ebe8d24806921573d93c7d265aa231532f8a7970ada183f7036c187c7f4863f2` | Yes | `20261108_DIACABS.csv` |
| 05 | `006587707dd63245fac6586650e14d5555889de80992daaf166d60b4bc175142` | Yes | `20261108_DIACABS.csv` |
| 06 | `37f3b8f88474b6e394d48244514eede0a6b3f86e6059ef0a8b2f54a793d69e1b` | Yes | `20261127_DIACABS.csv` |
| 07 | `f3fe5a639919469b0826ee9a42a6da8901ed35d5608b672cf2a289f71a2e18fe` | Yes | `20261203_DIACABS.csv` |
| 08 | `895f2f7fe5b24c8574b098247d51b29e9b37b3c0b5b75243245fa8fee3bd2a95` | Yes | `20261103_DIACABS.csv` |
| 09 | `9e5f9a202e754a5feed6e4061c90cc4422e9a59ce3036dff5d0bce3690a3c158` | Yes | `20261125_DIACABS.csv` |
| 10 | `5df46bffc802dbd1b29e257d891843b42a6cc69fabe0ac94657118f897a941e7` | Yes | `20261120_DIACABS.csv` |

Each extracted cutoff file is under `DIACABS_EQ_Pilot_20261203/source/`. The original full-file pointers for the 3 Nov cutoff use commit `a00cfd7484cdb0d43376a9586369ea8a54f64d9c`; the other selected cutoffs use `2842b2f959f5b86967dd831da282b5fe083a6356`. The JSON source index identifies the exact original path, blob and row; the selected Weekly cases also depend on the other source rows in their respective weeks.

Independent arithmetic spot checks: on 3 Dec, the prior 20 normal EQ sessions run from 3 Nov through 2 Dec; the measured close is ₹364.00, close-to-close +4.9899%, gap +1.4422%, open-to-close +3.4973%, range ratio 0.7609 and volume ratio 0.8489. Source aggregates for weeks ending 20 Nov and 27 Nov and WTD through 3 Dec match the reference high, low and close. These spot checks do not independently validate every interpretive claim.

## Next review step

Review a real current-application Daily/Weekly narrative instance for each available case, pin its prompt version and evidence snapshot, and record PASS/FAIL against `G3_FROZEN_REVIEW_PROTOCOL.md`. Investigate the isolated reference Delivery-withholding failures before treating that reference as passing; do not assume the current application shares or fixes them without examining its actual output. A prompt change requires regeneration under the recorded new version and re-review. The two required real cases remain blocked until their stated evidence exists or the owner explicitly narrows scope.
