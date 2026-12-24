# G3 application review set — frozen before generation

**G3 OPEN — seven eligible story cases frozen; no application narrative has yet been generated or reviewed.** The two required real-data cases remain BLOCKED. The overall twelve-case list remains provisional because the missing real lifecycle and real 20-week Weekly evidence has not been identified. This seven-case selection is fixed before provider calls; a change requires an explicit dated superseding record, not silent replacement.

The seven cases are real DIACABS research-pilot EQ observations, not synthetic controls. Their evidence comes from the retained source extracts and source index in `DIACABS_EQ_Pilot_20261203/source/`, and the research pilot database SHA-256 is `8ce17526d122a6bf118aff491a396c11357f814c595b242ec88cf038f7a060ba`. Original supplied full-file GitHub references are recorded in `diacabs_rows.json`; the one-symbol extracts and the original full files are distinct. Exchange retrieval and historical knowledge times have not been independently verified. The source/evidence branch base is `1fe86efb67d74a60b30ee607de411647d0e1c03e`, EQ scope, rules version `3g`.

| Case | Symbol | Cutoff | View | Expected evidence shape | Frozen evidence hash |
|---|---|---|---|---|---|
| 01 | DIACABS | 2026-11-16 | Daily | 8/20 prior sessions: range, volume and rolling Delivery comparisons withheld; individual Delivery and close-to-close, gap and intraday comparisons available. | `fc63b57f16cede703d2d96e136cc6b8eb72057b5feda8bf4d7ea829980ba30ce` |
| 02 | DIACABS | 2026-12-02 | Daily | 19/20 prior sessions: range, volume and rolling Delivery comparisons withheld; individual Delivery and close-to-close, gap and intraday comparisons available. | `e834302d7ed378e1bbc438dc6d063a37c791ad007b1d86c4485c2fbda505b571` |
| 03 | DIACABS | 2026-12-03 | Daily | 20/20 prior sessions: Daily range, volume and Delivery comparisons available; the current week is incomplete and Weekly comparisons withheld. | `ac036541b4a1bec7c75a7728f67c352eef15927185823fbb9f2f1c80ab713d43` |
| 06 | DIACABS | 2026-11-27 | Weekly | Week 23–27 Nov complete: descriptive Weekly candle available; prior-20 Weekly comparisons withheld. | `37f3b8f88474b6e394d48244514eede0a6b3f86e6059ef0a8b2f54a793d69e1b` |
| 08 | DIACABS | 2026-11-03 | Daily | First EQ return session: 0/20 baseline; individual close and Delivery available; close-to-close/gap across the interruption and ordinary baseline ratios withheld. | `895f2f7fe5b24c8574b098247d51b29e9b37b3c0b5b75243245fa8fee3bd2a95` |
| 09 | DIACABS | 2026-11-25 | Daily | 14/20 prior sessions: range, volume and rolling Delivery comparisons withheld; individual Delivery and close-to-close, gap and intraday comparisons available. | `9e5f9a202e754a5feed6e4061c90cc4422e9a59ce3036dff5d0bce3690a3c158` |
| 10 | DIACABS | 2026-11-20 | Weekly | Week 16–20 Nov complete: descriptive Weekly candle available; prior-20 Weekly comparisons withheld. | `5df46bffc802dbd1b29e257d891843b42a6cc69fabe0ac94657118f897a941e7` |

For Weekly case 06 the calendar week starts 23 Nov; for case 10 it starts 16 Nov. All cutoffs in the table are effective session dates. The expected evidence hash is the frozen current-application `app.evidence_hash` for the specified view. Capture must reproduce it before any provider invocation; stop the affected case if it differs.

## Separate non-generation checks

- **04 — 8 Nov Daily, Muhurat:** special-session explanation; no ordinary derived ratios. Check the real application without substituting a model-generated story.
- **05 — week starting 2 Nov, cutoff 8 Nov:** incomplete/mixed week; Weekly generation disabled and a server-side generation request refused with an explanation.
- **07 — week starting 30 Nov, cutoff 3 Dec:** week in progress; Weekly generation disabled and a server-side generation request refused with an explanation.

Record these as PASS/FAIL for correct non-generation, separately from the seven narrative reviews. The application must not call a provider for them.

## Generation and review contract

Use an isolated application DB copy, never the operational `vsa.db`. Regenerate once per eligible case rather than reuse a cached report. Before each call, capture the exact evidence, effective cutoff, rules version and evidence hash. Retain the stored report's `prompt_version`, `prompt_hash`, `evidence_hash`, creation timestamp, actual reviewed prose, and application DB hash or copy. Prompt hashes identify the actual sent input, not an assumed prompt assembled in advance. The expected current identifiers at freeze are `daily-prompt-v1` and `weekly-prompt-v1`; record the actual identifiers used. No provider-generated output exists yet.

Review each prose instance independently for (1) withheld-comparison omission, (2) suppression/conflation of available close-to-close, gap and intraday comparisons, (3) no-hindsight against the effective cutoff, (4) no invented figures, and (5) no invented lifecycle. Record PASS/FAIL per criterion and identify assistant/self-review. The structured reproducibility result is separate and does not establish prose no-hindsight. If a prompt fix is made, record the failed instance and old prompt version, regenerate under the new version, and re-review it. No hindsight is an effective-date claim, not proof of historical knowledge time.

## Reference-generator classification

The Gate 1 reference reader is a deterministic, template-based research implementation, not an LLM, and is separate from the active Flask/model-provider path. Its pilot and Gate 1 integration preceded the G3 protocol. Gate 1 allowed individually valid Delivery observations as context; G3 subsequently required an applicable withheld comparison to be named. The five findings are therefore failures of the isolated reference template against the frozen G3 contract, not application-story results. In cases 01, 02 and 09 its early return suppresses independently available close-to-close and gap/intraday comparisons and uses broad wording that risks implying those comparisons are unavailable; it does not explicitly label each metric unavailable by name. No structured evidence was changed. Do not repair the reference ahead of the application review.

## Still blocked

Real candidate lifecycle: BLOCKED until source-verified EQ data for a selected symbol and bounded range yields a candidate event in fresh replay. Real 20-week Weekly comparison: BLOCKED until source-verified EQ data supplies 20 complete comparable prior weeks and a completed measured week with an allowed Weekly comparison. No synthetic substitution, data acquisition, production publication or G3 closure is implied.
