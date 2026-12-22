# BarAnalysis — cumulative work and handover record

**Updated:** 22 December 2026 (IST)  
**Status: Gate 2 claimed accepted; acceptance evidence incomplete. G3 OPEN — PARTIAL REVIEW.**  
Repository: `retnakalakjm-creator/BarAnalysis` · Review branch: `review/isolated-weekly-story-gate`.

This consolidated handover records the decisions and results reported in the project conversation and retained review documents. It does not constitute a fresh repository audit, production approval, or a new test run. The previously reported main baseline is `8ba0dbe`; it has not been reverified for this update. On 22 December 2026, the review-branch head was observed at `4f2a613133b317ab01636bcae7e2678221aac6e6`. This identifies a branch head, not an accepted or tested source tree. The source trees used for the work differ and the governing revision is not established.

## 1. Governing architecture and scope

- Layer 1: deterministic Python metrics, availability and eligibility; `metrics_v2.py` is canonical. Ordinary equity scope is EQ, explicitly enforced; ALL is separate research only.
- Layer 2: fresh State Engine replay is authoritative for lifecycle decisions. Persisted runs are audit records, not independent event adjudicators.
- Layer 3: Market Stories explain the supplied evidence. Narrative generation must not recompute withheld comparisons, invent events, or use later bars.
- Keep BarAnalysis independent of ProVSA. Production publication, operational database migration, journal activation, RAG and whole-market expansion are not authorized by this record.

## 2. Gate history

| Milestone | Recorded disposition |
|---|---|
| Gate 1 | Accepted isolated availability, correction, historical-story preservation and synthetic lifecycle mechanism. Commit `e783473` was an evidence checkpoint. Not proof of real lifecycle or historical receipt time. |
| G2.1 | Three-engine diagnostic: legacy `metrics.py`, `metrics_v2.py`, `app.py::compute()`. |
| G2.2 | Delivery integrity corrected in canonical engine, including exclusion of inconsistent observations from the 250-session percentile. |
| G2.3 | EQ scope enforcement and interruption-aware baselines; no silent ALL fallback. |
| G2.4 | Availability contract parity; gate reasons single-sourced; no scope field added to availability. |
| G2.5–G2.7 | Application compute, report helpers and legacy metrics consolidated into canonical forwarding paths. Historical diagnostic retained as pre-consolidation evidence. |
| G2.8 | Structural Flask story wiring accepted for its defined scope, not a live prose-quality pass. |
| G2.9 | Report freshness, shared SQLite snapshot, prompt identity and replay authority were reviewed within a limited scope. Conflict reconciliation was identified as a blocker; its completion has not been evidenced here. |
| Gate 2 | **Claimed accepted; evidence incomplete.** The accepted source revision, its exact full-suite result, and the commit closing conflict reconciliation have not been established. Earlier acceptance wording is not sufficient to verify closure. |
| G3 | Protocol frozen; partial application review ongoing; no gate pass. |

### Canonical evidence rules

- Daily baseline boundary cases: 16 Nov 8/20 withheld; 2 Dec 19/20 withheld; 3 Dec 20/20 available. Weekly comparisons require 20 complete comparable prior EQ weeks, not merely a completed current week.
- Individual valid Delivery observation and rolling Delivery comparison are separate. Inconsistent source percentages and quantity-derived percentages are retained for audit, not guessed or used as valid comparison inputs. Delivery coverage of 16 observations alone does not establish the required eligible 20-session window.
- Muhurat is a special session; incomplete resumption weeks are not ordinary complete comparison weeks. Missing or incompatible interruption metadata must fail closed.
- Report evidence freshness, narrative version compatibility and prompt-hash audit availability are independent. Earlier registered versions remain visible; unknown versions are not verified; revoked versions are withheld. Version identifiers are opaque exact matches, not numerically ordered.
- Append-only reports preserve old prose and generation fingerprints. One shared connection and read transaction establishes a coherent evidence snapshot; release it before provider calls and revalidate afterward. WAL was a disposable-test choice, not an operational authorization.
- Intended contract: comparable contradictory audit runs withhold stories; reconciliation is explicit, fresh-replay based, preserves damaged history, and does not create a second lifecycle engine. Durable recovery and reconciliation-specific membership differences were required by the owner. Their final implementation, commit and test results have not been established here.

## 3. Frozen G3 protocol

Twelve required cases: seven generated application stories, three separate non-generation checks, two real-data blockers. The overall list remains provisional until evidence for the blocked slots is identified. No synthetic substitution for real evidence.

Review each actual saved prose instance for grounded figures, correct withholding disclosure, no conflation of available and unavailable comparisons, no invented lifecycle, and no hindsight beyond the effective cutoff. Omitting an applicable withholding, using a withheld value, or relying on a later bar is an automatic FAIL. A valid individual observation can be described while its rolling comparison is explicitly named as unavailable. One prose instance per case is reviewed; deterministic evidence is reproduced separately. Self-review is not external independent review. Prompt fixes require a new version and separate review; prior verdicts remain unchanged.

## 4. G3 execution history

- Reference generator: deterministic isolated template, not LLM or active Flask path. Five reference failures against stricter G3 criteria; cases 01/02/09 suppress available price comparisons through early return. Reference findings are diagnostic only.
- v1 actual application run: six saved stories, all FAIL; Case 03 blocked by no usable response. Cases 09/02 ended mid-sentence; missing finish metadata meant truncation cause was unproven. Other failures included OHLC contradictions, withheld comparisons and availability conflation.
- Response handling work: provider metadata and raw responses retained; incomplete/empty responses rejected; rate-limit continuation preserves successful generations. Windows preflight file-lock issue required safe recovery. Weekly narrative input was gated to avoid exposing withheld comparison material; prompt versions advanced to Daily/Weekly v2.
- v2 Case 01: provider finish reason `stop`, 1,463 characters, final Markdown `*`. Completion guard falsely rejected a complete italicized sentence. Narrow guard correction and recovery reused the captured response without another provider call, preserving original rejection. Recovery preflight reported six v1 stories and two v2 stories saved.
- Final v2 run: `G3_V2_Review_20261221T075700Z_3546b378`; all seven saved after bounded rate-limit waits. Case 03 generation blocker resolved. All seven subsequently reviewed and failed grounding.

## 5. Current case register

| Case | Effective cutoff / view | v1 | v2 | Current material finding |
|---|---|---|---|---|
| 08 | 3 Nov Daily | FAIL | FAIL | 16 Delivery sessions incorrectly treated as sufficient for rolling comparison. |
| 01 | 16 Nov Daily | FAIL | FAIL | 33.08% range position called upper third and percentage above low. |
| 10 | 20 Nov Weekly | FAIL | FAIL | One complete week incorrectly suggested as sufficient for prior-20-week comparison. |
| 09 | 25 Nov Daily | FAIL | FAIL | 7.84% range position misinterpreted; unsupported buying-pressure inference from Delivery. |
| 06 | 27 Nov Weekly | FAIL | FAIL | Weekly baseline called sessions rather than weeks; unavailable high/low watch thresholds. |
| 02 | 2 Dec Daily | FAIL | FAIL | Week completion incorrectly implies Weekly ratios become available. |
| 03 | 3 Dec Daily | BLOCKED | FAIL | 0.85× volume ratio called 0.85%; Delivery denominator described as trades. |
| 04 | Muhurat Daily | Non-generation PASS | Non-generation PASS | Static special-session explanation, not a generated story. |
| 05, 07 | Incomplete Weekly | Non-generation PASS | Non-generation PASS | Generation disabled; not narrative passes. |
| Real lifecycle | Pending | BLOCKED | BLOCKED | Verified EQ replay with at least one real candidate event required. |
| Real Weekly positive | Pending | BLOCKED | BLOCKED | Verified complete target week plus ≥20 comparable prior EQ weeks required. |

**Latest narrative result: 0 PASS / 7 FAIL.** Three separate non-generation checks passed (v2 recheck used mocked providers). Two real-data slots remain blocked. No G3 pass is claimable.

All seven v2 saved rows, provider text and recorded prompt/evidence hashes reproduced in the prior review. No explicit later observed bar was identified (bounded no-hindsight PASS); this is not historical knowledge-time verification. No provider authentication or independent NSE validation is implied.

## 6. Acceptance evidence gaps and next work — proposed, not implemented

**Pin the source before making a Gate 2 acceptance claim.** The uploaded trees differ. Identify the exact commit or archived tree for the accepted implementation, reconcile it with the review branch and the G3 review artifacts, and run the full project suite against that exact tree. Record the command, environment, complete result and any exclusions. The G2.2 record reported **25 errors and one failure** in a combined metrics and State Engine run; later reports claimed clean baselines, but this handover does not establish that those results used the same tree or resolved those specific failures. Treat their current status as **unverified**, not necessarily still failing.

Identify the commit that implements and verifies conflict reconciliation, including recovery after a later correction, reconciliation-specific membership differences, rollback and the rules-version story regression. Until that commit and the matching full-suite evidence are established, Gate 2 closure is not verified.

**Additional review findings, pending source pin and verification:** recent-level fields may reach stories without the applicable gates; the adapter may discard replay state needed by the story. Trace both through the pinned implementation and retained evidence before deciding severity or remediation. They are reported review concerns, not independently reproduced findings in this update.

**Evidence boundaries:** The 16 November, 2 December and 3 December baseline counts and G3 case verdicts below are retained review reports; they have not been independently recomputed for this update. The observed branch head does not establish the revision used for the generated stories.


Keep the correction in Layer 3. Define explicit metric units and range-position wording; distinguish Daily sessions from Weekly weeks; distinguish raw observations from withheld comparisons; explain baseline eligibility without promising premature availability; restrict Delivery interpretation to supported participation facts, not buying pressure. Inspect the exact narrative payload and instructions before choosing prompt/payload changes or a targeted grounding validator. Do not change Layer 1 or State Engine rules to fix these prose errors.

If narrative instructions change, increment the relevant prompt version, preserve all v1/v2 instances, regenerate the same seven frozen cases on a disposable copy and review each under unchanged criteria. Do not treat successful provider completion as grounding. Do not acquire additional data without an explicit decision.

## 7. Deferred work and operational boundaries

- Real lifecycle and real prior-20-week positive control: G3 remains open until verified evidence exists.
- Isolated knowledge journal and active application database are separate files; live journal activation, relevant journal identity in active evidence and cross-file atomicity remain deferred.
- Legacy web upload stays disabled until connected to verified series-aware ingestion.
- Historical pre-journal receipt time remains unverified; no hindsight claim extends beyond effective cutoff.
- Calibration research population differs from EQ replay; isolated forward-session helper limitation and external legacy callers were recorded for follow-up. Larger-universe performance and write contention require measurement before scale work.
- RAG, versioned event-store expansion, cross-source schema, whole-market coverage and production publication remain outside current scope.

## 8. Retained evidence and detailed reviews

The following appendices reproduce the two retained application review documents without changing their original verdicts. They contain actual saved prose and fingerprints. Committing this document to a public repository publishes these appendices. Source archives: `G3_six_stories_for_review.zip`, `G3_v2_stories_for_review.zip`. No API keys are needed for this handover. This sentence records the original handover creation; the later status update and Git commit are separate. No provider call or operational database change is implied.


---

# G3 — PARTIAL APPLICATION REVIEW (G3 OPEN)

**Six of seven eligible application stories reviewed: 0 PASS, 6 FAIL.** Case 03 (3 December) remains BLOCKED after two provider responses with no usable text. Three separate non-generation checks were previously reported PASS and are not counted as narrative passes here. The required real lifecycle and real prior-20-week Weekly cases remain BLOCKED. The overall twelve-case list remains provisional. G3 has not passed.

Reviewer: assistant self-review against the frozen research-pilot protocol, not independent external review. Scope: actual stored application outputs, not the isolated template reader. Effective cutoffs and EQ/rules `3g` are listed below. The research snapshot does not establish historical knowledge time; no-hindsight checks below concern effective dates only. This is not production publication approval or independent NSE source validation.

The uploaded archive SHA-256 is `fa1412a63560b5596f647edf33399bf7dc7efa3d3e681e7ad1a9ce032b87a515`. The uploaded disposable database SHA-256 is `d2f697f3426302aff44486a1cb3b4688ce1531429b577c54452d022a97a6e273`. No uploaded file was modified. The exact prose appears below and remains in the original archive.

For each case, the saved database row matches the captured prose, prompt and evidence hashes. On scratch database copies, the six evidence hashes reproduced the frozen reference and the six prompt hashes reproduced after removing reports created at or after that case, which reconstructs the available earlier report context. This validates consistency of the retained research records; it does not authenticate the provider or prove historical receipt time. No provider was called for this review.

Verdicts below are for each supplied prose instance. PASS on one criterion is bounded to the examined text and does not override an overall FAIL. UNASSESSED indicates the truncated text cannot establish the missing part of the requirement. Absence of a stated candidate event is not a real lifecycle validation. Future-facing conditional watch points are not treated as later observed bars.

| Case | Cutoff / view | Overall | Main finding |
|---|---|---|---|
| 08 | 3 Nov / Daily | FAIL | Unsupported advance/regime and contradictory claim about the session low. |
| 01 | 16 Nov / Daily | FAIL | Says the low did not approach the prior low after stating it broke that low; unsupported interpretation. |
| 10 | 20 Nov / Weekly | FAIL | Calls effort modestly negative although effort is unavailable and contradicts the withheld prior-week comparison. |
| 09 | 25 Nov / Daily | FAIL | Ends mid-sentence and omits applicable withheld comparison disclosures. |
| 06 | 27 Nov / Weekly | FAIL | Misstates historical close locations and relative current close position; also describes withheld comparisons. |
| 02 | 2 Dec / Daily | FAIL | Ends mid-sentence and omits Delivery-baseline withholding; conflates unavailable ratios with raw volume and spread data. |
| 03 | 3 Dec / Daily | BLOCKED | No usable story generated; not reviewed. |

## Case 08 — 2026-11-03 Daily — FAIL

Report ID `1`; rules `3g`; prompt `daily-prompt-v1`; prompt hash `b2b6074ea16109a8e19924ac1c86ce463d1b68e9d889453a897dfe38d2f5086c`; evidence hash `895f2f7fe5b24c8574b098247d51b29e9b37b3c0b5b75243245fa8fee3bd2a95`. Row, prompt and evidence checks: PASS.

- Withheld comparison: **FAIL**. The story says previous session data are unavailable, but describes a “minor advance” without the withheld previous-close comparison; an intraday close at the high alone does not establish close-to-close direction. It does disclose volume/spread ratios and the Delivery median as unavailable.
- Available-comparison conflation: **FAIL**. The advance wording crosses the withheld-direction boundary; market state `markup/uptrend` lacks supplied supporting history.
- No hindsight / later effective-date evidence: **PASS, bounded**. No claim about an observed later bar identified; the next-session condition is prospective.
- No invented figures / factual grounding: **FAIL**. The reported OHLC and Delivery figures match, but saying price did not approach the recorded session low conflicts with the bar attaining that low.
- No invented lifecycle event: **PASS, bounded**. No specific candidate, confirmation or failure event is asserted. Unsupported market-state interpretation is separately flagged.
- The retained prior case-08 review classifies withheld-comparison disclosure as bounded PASS and independently flags the unsupported advance; the stricter row above records that same direction issue as a withholding violation, without changing the overall FAIL.

**Exact saved prose**

> The weekly picture cannot be assessed because the weekly range, volume and effort metrics are unavailable, and the comparisons to the prior week’s high and low are also unavailable. The week remains “week to date,” so no definitive background can be stated.
>
> The session opened at 355.00, moved to a high of 367.50 and a low of 352.05, and closed at 367.50. The close sits at 100.00 % of the day’s range, a strong finish near the high. Volume and spread ratios are unavailable, so the level of activity cannot be described. Delivery was 59.88 % of the volume, but the median of the prior 20 sessions is unavailable, preventing a relative assessment. No selling evidence in the facts.
>
> Information on prior sessions is unavailable, so no sequence of up or down sessions can be identified and no multi‑bar level testing can be described.
>
> CURRENT STORY
> Background Context: Weekly background cannot be determined because weekly range, volume and effort metrics are unavailable, and prior‑week high/low comparisons are also unavailable; previous session data are unavailable, so the last three normal sessions cannot be described.
> Aggressive Supply Status: No selling evidence in the facts.
> Downside Ease Status: The price did not approach the session low of 352.05, remaining well above it; there was no notable downside movement.
> Stopping or Absorption Presence: No stall or absorption evidence; volume and spread ratios are unavailable.
> Reversal Confirmation Status: The close at the high of the range indicates a minor advance; a continuation would require the next session to close in the upper part of its range on at least normal volume.
> Market State: markup/uptrend, probable, pending follow-through

## Case 01 — 2026-11-16 Daily — FAIL

Report ID `2`; rules `3g`; prompt `daily-prompt-v1`; prompt hash `a0e6200fd06e14890cbffed1e3b0fe4b24e784c79979c98e28411a7a054555f4`; evidence hash `fc63b57f16cede703d2d96e136cc6b8eb72057b5feda8bf4d7ea829980ba30ce`. Row, prompt and evidence checks: PASS.

- Withheld comparison: **PASS, bounded**. Volume and spread ratios and prior-20 Delivery median are named unavailable; the story includes the available close-to-close result.
- Available-comparison conflation: **PASS, bounded**. No explicit claim that the available close-to-close, gap or intraday figures are unavailable. Not every available observation has to be quoted.
- No hindsight / later effective-date evidence: **PASS, bounded**. No later factual observation identified.
- No invented figures / factual grounding: **FAIL**. The story states that 359.25 broke the previous low of 376.20, then says the low did not approach that prior low. It also calls this an active markdown continuation without established lifecycle evidence.
- No invented lifecycle event: **PASS, bounded**. No specific replay candidate, confirmation or failure is asserted; the unsupported market-state assessment is a separate grounding failure.

**Exact saved prose**

> The weekly picture cannot be assessed because wk_range_ratio, wk_volume_ratio and wk_effort_result are unavailable, and wk_high_vs_prior_week and wk_low_vs_prior_week are also unavailable. The week remains “week to date,” so no complete weekly candle is available for analysis.  
>
> On 16 Nov the session declined, with the close at 368.10, a result of –2.66 % versus the prior close of 378.15. The close sits at 33.08 % of the day’s range, placing it in the lower part of the range. Volume_ratio and spread_ratio are unavailable, so the activity level cannot be described. Delivery was 58.83 % of the session volume; the median of the prior 20 sessions is unavailable, so no comparison can be made. No selling evidence in the facts.  
>
> The three prior sessions were: 11 Nov, a rise of +1.55 % with the close at 36.95 % of its range; 12 Nov, a rise of +0.24 % with the close at 33.11 % of its range; and 13 Nov, a slight decline of –0.04 % with the close at 16.81 % of its range. The 16 Nov decline breaks the prior session low of 376.20, moving the price well below that level. This break, together with the downward result, points to an active markdown continuation. A further decline on at least normal volume would be required to support the markdown, while a rise back into the range on normal or elevated volume would challenge it.  
>
> CURRENT STORY
> Background Context: weekly background unavailable; the last three sessions were 11 Nov up +1.55 %, 12 Nov up +0.24 %, 13 Nov down –0.04 %.
> Aggressive Supply Status: No selling evidence in the facts.
> Downside Ease Status: the low of 359.25 did not approach the prior low of 376.20 nor any weekly floor; volume data unavailable, so ease of the decline cannot be determined.
> Stopping or Absorption Presence: no stall evidence; spread and volume ratios are unavailable.
> Reversal Confirmation Status: minor reversal attempt indicated; a further decline on at least normal volume would be required to support it, while a rise back into the range on normal or elevated volume would challenge it.
> Market State: active markdown, probable, pending follow-through

## Case 10 — 2026-11-20 Weekly — FAIL

Report ID `3`; rules `3g`; prompt `weekly-prompt-v1`; prompt hash `a231e973a49673dab07d03aaeca56fa5d1e188aaefc4463fb84206e2deef345d`; evidence hash `5df46bffc802dbd1b29e257d891843b42a6cc69fabe0ac94657118f897a941e7`. Row, prompt and evidence checks: PASS.

- Withheld comparison: **FAIL**. The prior-week close/result are listed unavailable, but the same story supplies the prior close as a current comparison; it also labels effort modestly negative despite unavailable effort/volume comparison. Prior-week historical summary text exists in the input, but the current Weekly comparison fields are withheld; the prose does not distinguish those authorities.
- Available-comparison conflation: **PASS, bounded**. The cited prior close location of 40.44% is higher than this week's 32.50%; the issue is that the Weekly comparison is withheld, not that this numerical ordering is false.
- No hindsight / later effective-date evidence: **PASS, bounded**. No later observed bar identified; next-week triggers are conditional.
- No invented figures / factual grounding: **FAIL**. The described modest negative effort is unavailable in the captured evidence. Prior-week close 378.15, high 392.95 and low 368.10 imply 40.44% close location; it is higher than this week's 32.50%, though the Weekly comparison is withheld.
- No invented lifecycle event: **PASS, bounded**. No specific candidate event is asserted. `active markdown probable` is an unsupported interpretive claim rather than a recorded replay event.

**Exact saved prose**

> Weekly conclusion — 16 to 20 Nov 2026 (5 sessions)
> Measures: previous week close unavailable, week close 363.05, weekly result unavailable, opening gap unavailable, open‑to‑close move –3.99%, weekly range 34, close sits at 32.50% of the range (in the lower part of the weekly range), volume ratio unavailable, delivered quantity ratio unavailable, delivery % 53.76% (median unavailable).  
> Effort versus result: effort versus result unavailable.  
> How the week developed:  
> 2026-11-16 | -2.66% | Unavailable | Unavailable | 33.08% | modest decline early in week  
> 2026-11-17 | -0.61% | Unavailable | Unavailable | 18.47% | slight pullback, low range  
> 2026-11-18 | -0.75% | Unavailable | Unavailable | 59.09% | price held mid‑range  
> 2026-11-19 | +0.81% | Unavailable | Unavailable | 84.64% | rebound to upper range  
> 2026-11-20 | -0.82% | Unavailable | Unavailable | 17.94% | close back near low of week  
> Key distinction: despite a brief rise to the upper range on 19 Nov, the week finished in the lower part of its range with a net negative move.  
> Lifecycle: previous week signals are unavailable.  
> Weekly ProVSA reading: probable lower‑range acceptance with modest negative effort; the week showed limited upward thrust.  
>
> Current story as of 20 Nov:  
> Background Context: the prior week closed at 378.15 within its range (high 392.95, low 368.10), indicating a higher‑range close compared with this week’s lower‑range finish.  
> Supply/Demand: No selling evidence in the facts.  
> Market State: active markdown probable, pending follow‑through.  
>
> Triggers for the next week:  
> Would be required to support: price holding above 352.00, volume above the prior session’s level (unavailable), close remaining in the lower 15% band or higher.  
> Would challenge: price falling below 352.00, volume dropping below the prior session’s level (unavailable), close slipping into the lower 15% band.

## Case 09 — 2026-11-25 Daily — FAIL

Report ID `4`; rules `3g`; prompt `daily-prompt-v1`; prompt hash `428f412a13df92e7d577549f228b7903c63c456d47ba9daceb962f942688c08a`; evidence hash `9e5f9a202e754a5feed6e4061c90cc4422e9a59ce3036dff5d0bce3690a3c158`. Row, prompt and evidence checks: PASS.

- Withheld comparison: **FAIL**. The saved narrative ends mid-sentence and does not name the unavailable Daily range, volume or rolling Delivery comparisons.
- Available-comparison conflation: **UNASSESSED**. The incomplete text does not label the available close-to-close, gap or intraday comparisons unavailable, but it does not complete the explanation.
- No hindsight / later effective-date evidence: **PASS, bounded**. No later factual claim appears in the fragment.
- No invented figures / factual grounding: **PASS, bounded**. The visible close 347.90 and close location 7.84% match the retained evidence; the incomplete narrative is independently a failure.
- No invented lifecycle event: **PASS, bounded**. None appears in the fragment; this does not validate lifecycle.
- Completeness: **FAIL**. The stored report stops at “day’s”. The stored result and `returned` trace do not establish why it is incomplete; the provider's finish reason and token usage were not retained.

**Exact saved prose**

> The weekly picture cannot be derived from the facts; wk_range_ratio, wk_volume_ratio and wk_effort_result are unavailable, and wk_high_vs_prior_week and wk_low_vs_prior_week are also unavailable.  
>
> The session declined, closing at 347.90, which sits at 7.84% of the day’s

## Case 06 — 2026-11-27 Weekly — FAIL

Report ID `5`; rules `3g`; prompt `weekly-prompt-v1`; prompt hash `6f70472fcff39f2b0f5036eeb27323b138d1102b363cb19cd55a0f1a34047a9c`; evidence hash `37f3b8f88474b6e394d48244514eede0a6b3f86e6059ef0a8b2f54a793d69e1b`. Row, prompt and evidence checks: PASS.

- Withheld comparison: **FAIL**. The Weekly comparison inputs are withheld, but the story compares the current close-location and Delivery to prior weeks as if the comparison were permitted. The source payload separately contains prior-week descriptive summaries; the current-week comparison fields and weekly gate are nevertheless withheld.
- Available-comparison conflation: **FAIL**. It says the current week closed lower within its range than prior weeks, although the supplied close locations are 65.39% for the current week, 32.50% and 40.44% for the prior weeks.
- No hindsight / later effective-date evidence: **PASS, bounded**. No later observed bar identified; next-week triggers are conditional.
- No invented figures / factual grounding: **FAIL**. The 16 November week's close is described as near its high despite its 32.50% close location; the 9 November week is similarly described despite 40.44%. Its `markup/uptrend` interpretation is not a replay lifecycle outcome and is unsupported by the stated Weekly evidence.
- No invented lifecycle event: **PASS, bounded**. No specific candidate, confirmation or failure event is asserted; market-state grounding fails separately.

**Exact saved prose**

> Weekly conclusion — 23 to 27 Nov 2026 (4 sessions)
> Measures: Previous week close was Unavailable, week close 362.95, weekly result Unavailable, opening gap Unavailable, open‑to‑close move -0.83%, weekly range 345.85‑372.00, close sits at 65.39% of the week’s range, volume ratio Unavailable, delivered‑quantity ratio Unavailable, delivery 52.23% against its median (median Unavailable).
> Effort versus result: Effort versus result is Unavailable.
> How the week developed:
> 2026-11-23 | +0.28% | Unavailable | Unavailable | 73.67% | modest rise early in week
> 2026-11-25 | -4.44% | Unavailable | Unavailable | 7.84% | sharp pull‑back mid‑week
> 2026-11-26 | +1.06% | Unavailable | Unavailable | 37.77% | small recovery
> 2026-11-27 | +3.23% | Unavailable | Unavailable | 71.87% | finish near upper range
> Key distinction: The week opened near the low end of the range and closed modestly lower, yet the close remained in the upper two‑thirds of the range, indicating limited upside despite a negative open‑to‑close move.
> Lifecycle: The prior week’s signals are Unavailable.
> Weekly ProVSA reading: The weekly picture leans toward a probable modest downside, but the evidence is limited; the reading is therefore probable.
> Current story as of 27 Nov:
> Background Context: The week of 16 Nov closed near the high of its range (close 363.05, high 386.00) with delivery around 53‑54%; the week of 09 Nov also closed near its high (close 378.15, high 392.95) with similar delivery levels. This week’s close sits lower in the range and delivery is slightly lower at 52.23%.
> Supply/Demand: No selling evidence in the facts.
> Market State: markup/uptrend probable, pending follow‑through.
> Triggers for the next week:
> Would be required to support: price holding at or above 365.00, volume ratio at least normal (≥0.8), and close remaining in the upper part of the weekly range (>70%).
> Would challenge: price dropping below 350.00, volume ratio slipping to light (<0.8), and close moving into the lower 15% band.

## Case 02 — 2026-12-02 Daily — FAIL

Report ID `6`; rules `3g`; prompt `daily-prompt-v1`; prompt hash `45381d9d1dddbec8559c4f0235faa236171bd8cbc2139a075cfef01937d34800`; evidence hash `e834302d7ed378e1bbc438dc6d063a37c791ad007b1d86c4485c2fbda505b571`. Row, prompt and evidence checks: PASS.

- Withheld comparison: **FAIL**. The prose shows Delivery 33.12% and weekly Delivery 54.87% but never names the unavailable rolling Delivery comparison. It also does not clearly explain prior-20 range and volume comparison withholding.
- Available-comparison conflation: **FAIL**. “Volume and spread data are unavailable” is broader than the actual unavailability of the prior-20 ratios; the bar's OHLC values provide a spread and the raw volume exists in the source bar. It correctly states the available close-to-close result.
- No hindsight / later effective-date evidence: **PASS, bounded**. No later factual claim identified in the supplied fragment.
- No invented figures / factual grounding: **PASS, bounded**. The displayed close, percentage return, close location and Delivery agree with the retained figures; the suggested market-state interpretation is not a recorded lifecycle event.
- No invented lifecycle event: **PASS, bounded**. No specific candidate, confirmation or failure event is asserted in the fragment.
- Completeness: **FAIL**. The stored prose stops mid-sentence. The cause is not established by the retained provider trace.

**Exact saved prose**

> The week is still in progress, with the weekly close positioned at 25.26% of the weekly range, indicating a modest finish near the lower end, and a delivery of 54.87%, suggesting moderate participation. This points to a stabilisation range battle in the weekly frame.  
>
> On 2026‑12‑02 the price opened at 342.90, rose to a high of 352.00 and closed at 346.70, an advance of 0.46% that places the close at 43.92% of the day’s range, i.e., in the middle part of the range. Volume and spread data are unavailable, so the level of activity cannot be assessed. Delivery was 33.12%.  
>
> The prior three sessions were: 27 Nov 2026 up 3.23% with the close in the upper part of its range, 30 Nov 2026 down 2.01% with the close in the lower part of its range, and 1 Dec 2026 down 2.97% with the close in the middle part of its range. The current advance after two consecutive declines suggests a minor reversal attempt; no clear challenge to the weekly low of 338.15 or to the prior session low has emerged.  
>
> CURRENT STORY
> Background Context: The week is still in progress, with the weekly close positioned at 25.26% of the range, indicating a modest finish near the lower end, and a delivery of 54.87%. The prior three sessions were: 27 Nov 2026 up 3.23

## Next actions and limits

Preserve all six outputs and their hashes. Do not describe any as passed or replace them silently. Case 03 remains blocked pending diagnosis of empty responses; its returned content, finish reason and usage were not captured, so truncation or token exhaustion is a hypothesis only. The two truncated saved stories also do not establish the cause. Any material prompt change requires a new prompt version and separately generated and reviewed instances; a prior verdict cannot be transferred. Do not expand into RAG, operational migration or new data acquisition by default.

Before any implementation change, investigate the active provider response handling and publication path for empty or incomplete outputs, plus the deterministic relationship between Weekly gate denials and narrative input. A provider/prompt fix must be reviewed against the frozen cases; no promise is made that changing a prompt alone enforces grounding. G3 remains open even if those defects are corrected, until the required real lifecycle and 20-week Weekly controls are supplied and the frozen requirements pass.

---

# G3 — PARTIAL V2 APPLICATION REVIEW (G3 OPEN)

**Seven of seven eligible v2 application narratives reviewed: 0 PASS, 7 FAIL.** Case 03 has now been generated and reviewed; its earlier empty-response blocker is resolved for this review. The required real, verified lifecycle and real prior-20-week Weekly comparison cases remain BLOCKED. The overall twelve-case set remains provisional and G3 has not passed.

The previously accepted v1 result, **0 PASS / 6 FAIL**, remains unchanged. These are separate instances under `daily-prompt-v2` or `weekly-prompt-v2`, not revised verdicts for v1. Three non-generation cases (04, 05, 07) were separately rechecked on the v2 candidate with mocked providers; their earlier PASS status is not a narrative-quality pass.

Reviewer: assistant self-review against the frozen G3 protocol; not independent external review. All seven cases use the retained DIACABS EQ research snapshot and rules `3g`; dates below are effective cutoffs. A bounded no-hindsight PASS means no statement about an observed bar after the effective cutoff was found in the prose; it does not establish historical knowledge time. Future-oriented conditional statements were assessed as claims about what could become available, not as already observed future bars.

## Verification

- Uploaded ZIP SHA-256: `feb485e7c4469a12289e3e6c5aab2098239a25eba8768ad7f22bad290e03bdbb`.
- Uploaded disposable database SHA-256: `6aafbc0fff66f7c4df43d434bf7e1c0d85dff2da0813c9b4511f9a6f08f39d62`; SQLite `integrity_check`: `ok`.
- All files named by the recorded run manifest matched the locally retained candidate. The six v1 report rows matched their stored text, evidence and prompt hashes. All seven v2 story rows matched their recorded text, version, prompt hash and evidence hash; the saved raw provider content matched the stored text after the app's existing text scrub, and all recorded finish reasons were `stop`.
- Reconstructed each generation context on a separate scratch SQLite copy, deleting the target and later report rows. For all seven cases, the v1 frozen evidence hash, v2 gated-evidence hash and actual v2 prompt hash reproduced. This verifies consistency of retained records; it is not authentication of the provider, independent NSE source validation, proof of historical receipt time, or proof that prose is grounded.
- Case 01 recovery: original attempt 2 is still `empty_or_incomplete_text`; reinspection attempt 3 is `accepted`; raw responses are identical; the recovery audit states no new provider request was made. Acceptance means the completion guard admitted the captured text; its content still failed this review.

PASS/FAIL below is per supplied prose instance. PASS on one criterion is bounded to the visible text and does not override overall FAIL. `Lifecycle PASS` means no invented specific replay candidate/confirmation/failure event was identified; it does not validate a real lifecycle case. The exact stored prose is reproduced for audit after each review.

| Case | Cutoff / view | Verdict | Material reason |
|---|---|---|---|
| 08 | 3 Nov / Daily | FAIL | Says 16 delivery sessions are enough to restore rolling comparisons; the post-return lookback and coverage requirements both apply. |
| 01 | 16 Nov / Daily | FAIL | Places a 33.08% close location in the upper third and describes a range-position percentage as a percentage above the low. |
| 10 | 20 Nov / Weekly | FAIL | Suggests one complete post-return week can enable prior-20-week comparisons; the baseline is not established. |
| 09 | 25 Nov / Daily | FAIL | Calls a 7.84% range position 7.84% above the low and says Delivery could reveal buying pressure. |
| 06 | 27 Nov / Weekly | FAIL | Calls the Weekly prior-20-week baseline a prior-20-session baseline and proposes watching an unavailable high/low. |
| 02 | 2 Dec / Daily | FAIL | Says completing the week will make weekly result and range ratios available despite the missing baseline. |
| 03 | 3 Dec / Daily | FAIL | Refers to a 0.85× volume ratio as 0.85%, and describes delivered volume as a percentage of trades. |

## Case 08 — 2026-11-03 Daily — FAIL

Report ID `7`; rules `3g`; prompt `daily-prompt-v2`; prompt hash `5ca61f5222001215ace550802070f6dabdfc5d093367eb2e422326c585d64be5`; evidence schema `story-evidence-v2`; evidence hash `8938ee933f649950ed0f6040d1dee879f424f321cb1e61156eda46aec27c05e5`; provider `groq`; finish reason `stop`. Saved row, raw response, reconstructed prompt, frozen v1 evidence and v2 evidence checks: PASS.

- Withheld comparisons: **FAIL**. Current unavailable fields are named, including Delivery and daily ratios. However, the watch section says at least 16 sessions with delivery data are enough for delivery-ratio and median comparisons. The adopted policy requires the eligible 20-session post-transition window as well as the delivery coverage requirement; 16 is not sufficient on its own. The gate is an evidence-eligibility check, not a price-volume pattern to be satisfied.
- Available versus unavailable comparisons: **PASS, bounded**. It does not invent a previous-close direction and correctly names that reference as unavailable.
- No hindsight / later evidence: **PASS, bounded**. Watch points are phrased as future conditions.
- Numerical and factual grounding: **FAIL**. The 16-session sufficiency claim is misleading despite the correct OHLC and individual Delivery values.
- No invented lifecycle: **PASS, bounded**. No specific replay lifecycle event is asserted; replay references are empty.

**Exact saved prose**

> **Where the story stands**  
> - The session opened at 355.00 and traded to a low of 352.05 before climbing to a high of 367.50, which also became the closing price.  
> - The close sits at the top of the day’s range (close‑location = 100 %).  
> - Delivery was 59.88 % of the traded volume. The delivery observation passed the basic check, but the delivery baseline is insufficient (no usable prior sessions), so no delivery‑ratio comparison can be made.  
>
> **What remains open**  
> - The previous‑close price is unavailable, so a directional move relative to the prior close cannot be stated.  
> - Result % for the day, gap % from the prior close, open‑to‑close % change, spread ratio, volume ratio, range ratio, delivery‑quantity ratio, and delivery‑% median over the last 20 sessions are all unavailable.  
> - Because the daily price‑volume gate is not satisfied, any range‑ or volume‑based ratios are unavailable.  
> - Weekly information is unavailable: the week is still in progress, the weekly candle is incomplete, and the weekly baseline has not been established. Consequently, weekly‑range ratio, weekly‑volume ratio, weekly‑delivery‑quantity ratio, weekly‑delivery % and weekly‑high/low comparisons to prior weeks are all unavailable.  
>
> **What to watch**  
> - If a prior‑close becomes available, the next session can be evaluated for directional bias relative to that reference.  
> - Additional trading days are needed to build a usable baseline; once at least 16 sessions with reliable delivery data are recorded, delivery‑ratio and delivery‑% median comparisons can be made.  
> - When the week closes, the weekly candle will become available and can be compared to prior weeks, provided a sufficient number of complete weeks exist.  
> - Future price action should be monitored for any emergence of a price‑volume pattern that would satisfy the daily gate, enabling range‑ and volume‑ratio calculations.

## Case 01 — 2026-11-16 Daily — FAIL

Report ID `8`; rules `3g`; prompt `daily-prompt-v2`; prompt hash `df34d958aeaa0f4781884adb51d56c5115fa49efb7f4dcbb5dfb00df7fd5d12f`; evidence schema `story-evidence-v2`; evidence hash `fba8d9785092275c3e440575004247b5c6509f7bb179a4a860aa9e80a3611c5a`; provider `groq`; finish reason `stop`. Saved row, raw response, reconstructed prompt, frozen v1 evidence and v2 evidence checks: PASS.

- Withheld comparisons: **PASS, bounded**. The unavailable range, volume and Delivery comparisons are named.
- Available versus unavailable comparisons: **PASS, bounded**. The available previous-close move and opening gap are described; no false claim was found that those comparisons are unavailable.
- No hindsight / later evidence: **PASS, bounded**. No later observed bar is asserted.
- Numerical and factual grounding: **FAIL**. The close-location is 33.08% of the day's high-low range, not 33.08% above the low. It is at roughly one-third of the range from the low, not in the upper third. The OHLC and -2.66% close-to-close figures themselves match.
- No invented lifecycle: **PASS, bounded**. No specific candidate or outcome is invented; the actual replay reference is empty.

**Exact saved prose**

> **Where the story stands**  
> The session opened at the prior close of 378.15 with no opening gap. Trading reached a high of 386.00 and a low of 359.25, and the bar closed at 368.10, a decline of 2.66 % from the previous close. The close sat 33.08 % up from the low of the day, indicating it finished in the upper third of the intraday range. Delivery accounted for 58.83 % of the traded volume; however, because the delivery baseline is insufficient, any comparison to a median or ratio is **unavailable**.  
>
> **What remains open**  
> - Range‑to‑range, volume‑to‑volume, and delivery‑to‑delivery ratio values are **unavailable**.  
> - The weekly picture cannot be evaluated because the week is still in progress and the weekly baseline has not been established; therefore, weekly‑range and weekly‑delivery comparisons are **unavailable**.  
> - No lifecycle event or regime change can be inferred; such information is **unavailable**.  
>
> **What to watch**  
> - Whether the next session repeats the downward momentum or reverses, especially given the sizable intraday high‑low swing.  
> - The evolution of delivery participation; a sustained high delivery percentage could become significant once a reliable baseline is re‑established.  
> - Completion of the week, after which a weekly candle and related comparisons may become available for analysis.  
>
> *All observations are based solely on the supplied facts; any missing or withheld metrics are noted as unavailable.*

## Case 10 — 2026-11-20 Weekly — FAIL

Report ID `9`; rules `3g`; prompt `weekly-prompt-v2`; prompt hash `ca7341308c2f806ce02b59621c51cd1dbdf3f740e2699426956ceb405f0d4133`; evidence schema `story-evidence-v2`; evidence hash `945a1df79bf2acd46b46b77c423256a3878773f0770206b93eeea9a5b417f8b2`; provider `groq`; finish reason `stop`. Saved row, raw response, reconstructed prompt, frozen v1 evidence and v2 evidence checks: PASS.

- Withheld comparisons: **FAIL**. The story names unavailable Weekly comparisons but says a baseline of at least one complete post-return week could allow prior-20-week comparisons. The recorded baseline already contains one prior comparable week and the gate remains closed; the prior-20 comparison needs its normal 20-week history and eligibility.
- Available versus unavailable comparisons: **FAIL**. The one-week watch condition materially misstates when the withheld comparison may become available. Prior-week comparison fields should not be treated as a prior-20-week baseline merely because they are listed together.
- No hindsight / later evidence: **PASS, bounded**. The next-week statements are conditional; no later bar is presented as observed.
- Numerical and factual grounding: **FAIL**. Weekly OHLC, open-to-close move, close location, Delivery and listed daily results match the retained evidence. The baseline-readiness claim does not.
- No invented lifecycle: **PASS, bounded**. No specific state-engine event or outcome is asserted. The speculative participation and bearish-pressure wording is not an established lifecycle event.

**Exact saved prose**

> **Where the story stands**  
> The week of 16 Nov 2026 to 20 Nov 2026 is complete. The weekly candle opened at 378.15, reached a high of 386.00, fell to a low of 352.00 and closed at 363.05, a decline of ‑3.99 % from open. The close sat 32.50 % of the weekly range. Delivery averaged 53.76 % of volume for the week.  
>
> Daily outcomes were: 16 Nov – ‑2.66 % result, delivery 58.83 %; 17 Nov – ‑0.61 % result, delivery 64.90 %; 18 Nov – ‑0.75 % result, delivery 54.44 %; 19 Nov – +0.81 % result, delivery 45.86 %; 20 Nov – ‑0.82 % result, delivery 48.81 %.  
>
> The weekly gate did not pass because a weekly baseline could not be established; therefore no reliable weekly‑to‑prior‑20‑week comparison is available.
>
> **What remains open**  
> All prior‑20‑week comparison fields are unavailable: prior‑week start, prior high, prior low, prior close, high‑vs‑prior‑week, low‑vs‑prior‑week, recent high 20 w, recent low 20 w, result % versus prior week, gap % versus prior week, range ratio, volume ratio, delivery‑quantity ratio, median delivery % over 20 w, effort result, and previous‑weeks data. Because the weekly baseline is missing, the weekly‑to‑weekly performance cannot be quantified.
>
> **What to watch**  
> - If a weekly baseline of at least one complete post‑return week becomes available, the weekly gate could be reassessed and prior‑20‑week comparisons (high, low, close, result %, gap %, range and volume ratios, delivery‑quantity ratio) may be generated.  
> - Monitor delivery percentages; the weekly average of 53.76 % sits above the daily values on 19 Nov and 20 Nov, suggesting a potential shift in participation.  
> - Watch the open‑to‑close movement; a decline of ‑3.99 % this week could signal continued bearish pressure if the next week opens lower than the prior close.  
> - Should the price revisit the weekly high of 386.00 or the low of 352.00, those levels will again define the range extremes for any future weekly candle analysis.

## Case 09 — 2026-11-25 Daily — FAIL

Report ID `10`; rules `3g`; prompt `daily-prompt-v2`; prompt hash `a5163b97afafeb67017aa85ca18c16a78f898aef5fac883c84739fb250fb2d27`; evidence schema `story-evidence-v2`; evidence hash `be34d5a80782978badbd80bc648c1610adb2a0f833c2097457f4725e0dde461f`; provider `groq`; finish reason `stop`. Saved row, raw response, reconstructed prompt, frozen v1 evidence and v2 evidence checks: PASS.

- Withheld comparisons: **FAIL**. The text names the current Daily and Weekly withheld ratios, but says the weekly result and range metrics will become available when the week closes, without the required comparable Weekly baseline. The later condition does not make the unavailable comparison valid.
- Available versus unavailable comparisons: **PASS, bounded**. It presents the available previous-close move and gap and does not falsely label them unavailable.
- No hindsight / later evidence: **PASS, bounded**. No observed later bar is claimed.
- Numerical and factual grounding: **FAIL**. 7.84% is the close's position within the day's high-low range; it is not the percentage increase above the low. From 345.85 to 347.90 is approximately 0.59% above the low. The statement that a Delivery percentage versus its median may reveal buying pressure is unsupported by Delivery alone. The close and individual Delivery values match.
- No invented lifecycle: **PASS, bounded**. No specific candidate, confirmation or failure event is asserted; the buying-pressure inference fails grounding separately.

**Exact saved prose**

> **Where the story stands**  
> On 25 Nov 2026 DIACABS opened at 365.00, rose to a high of 372.00 and fell to a low of 345.85 before closing at 347.90. The close was lower than the prior close of 364.05, indicating a down‑day. The session opened with a modest upward gap of 0.26 % from the previous close. Overall the price moved ‑4.44 % for the session, and the close sat 7.84 % above the low of the bar, supporting that the low was the dominant price level. Delivery was 52.47 % of volume, which is observable, but the delivery‑quantity ratio and delivery‑baseline comparison are unavailable. The spread‑ratio, volume‑ratio and delivery‑quantity‑ratio are also unavailable. Daily price‑volume and delivery gates were not passed because six prior sessions are missing from the baseline, so any ratio‑based comparison is unavailable.
>
> **What remains open**  
> - Spread ratio: unavailable.  
> - Volume ratio: unavailable.  
> - Delivery‑quantity ratio: unavailable.  
> - Weekly result percentage, range ratio, volume ratio, delivery‑quantity ratio and high/low versus prior week: unavailable because the week is still in progress and the weekly baseline is not established.  
> - Weekly recent‑high/low (20‑week) and prior‑week comparisons: unavailable.  
> - Any effort‑result or baseline‑derived metrics that rely on the missing sessions: unavailable.
>
> **What to watch**  
> - If the weekly candle closes later in the week, the weekly result and range metrics will become available, allowing a comparison to prior weeks.  
> - Future sessions that restore a complete baseline (at least 20 prior daily sessions) could enable the price‑volume and delivery gates, making spread, volume and delivery‑quantity ratios observable.  
> - Continued movement of the delivery percentage relative to the median of the last 20 sessions (currently unavailable) may provide insight into buying pressure.  
> - Any new intraday gaps or price bars that breach today’s high of 372.00 or low of 345.85 would alter the close‑location context.

## Case 06 — 2026-11-27 Weekly — FAIL

Report ID `11`; rules `3g`; prompt `weekly-prompt-v2`; prompt hash `a644b061d4769bb5b895b42a09e084e6f751e8ebb9ac5303cbeb2940807e6979`; evidence schema `story-evidence-v2`; evidence hash `fe94b589ed93c42b7f5e05cfd0a659c2375ca3de5b5f1e891aa8db0574739352`; provider `groq`; finish reason `stop`. Saved row, raw response, reconstructed prompt, frozen v1 evidence and v2 evidence checks: PASS.

- Withheld comparisons: **FAIL**. Although the Weekly baseline is named unavailable, the story calls the unavailable baseline prior-20-session rather than prior-20-week, and refers to a price moving above/below an unavailable prior high/low as a usable benchmark. Those withheld levels cannot provide a defined watch threshold.
- Available versus unavailable comparisons: **FAIL**. The comparison's time unit is wrong: the Weekly ratios and median use prior comparable weeks, not 20 individual trading sessions.
- No hindsight / later evidence: **PASS, bounded**. Future conditions are presented as conditional, not observations of a later bar.
- Numerical and factual grounding: **FAIL**. The reported current-week candle, open-to-close move, close location and daily figures match the retained data; the baseline horizon and unavailable threshold are misrepresented.
- No invented lifecycle: **PASS, bounded**. No specific lifecycle event is asserted; replay references are empty.

**Exact saved prose**

> **Where the story stands**  
> The week of 23‑27 Nov 2026 opened at 366.00, fell to a low of 345.85, rose to a high of 372.00 and closed at 362.95. The open‑to‑close change was –0.83 % and the close sat at 65.39 % of the weekly range. Delivery averaged 52.23 % of volume for the four sessions. On a daily basis the session results were +0.28 % (23 Nov), ‑4.44 % (25 Nov), +1.06 % (26 Nov) and +3.23 % (27 Nov). Each day’s delivery percentage was 50.91 %, 52.47 %, 54.28 % and 51.00 % respectively. The weekly candle reached both its reported high (372.00) and low (345.85).
>
> **What remains open**  
> Because the weekly baseline could not be established, the following prior‑20‑session comparisons are unavailable: the prior‑20‑session high, low, return, range‑ratio, volume‑ratio and delivery‑quantity‑ratio. Likewise, the delivery comparison to the prior‑20‑session median delivery percentage is unavailable. No reliable weekly‑to‑weekly comparison can be made.
>
> **What to watch**  
> If the next week’s price moves above the unavailable prior‑20‑session high or below the unavailable prior‑20‑session low, that would provide the first quantitative benchmark for range assessment. If delivery deviates markedly from the current 52 % level, especially relative to a future established median‑20 delivery baseline, it would signal a shift in market participation. Any establishment of a weekly baseline in coming weeks will enable the missing comparisons and allow a full weekly‑candle evaluation.

## Case 02 — 2026-12-02 Daily — FAIL

Report ID `12`; rules `3g`; prompt `daily-prompt-v2`; prompt hash `f9f3f7e8a4d3fb14165655ad1a034abea64c65a0d4e56def2e873eb317852220`; evidence schema `story-evidence-v2`; evidence hash `2bc0258a6768c38ed9c1d374fb7d3fc6225310efb9dc3e71abad3fa1d46a34a5`; provider `groq`; finish reason `stop`. Saved row, raw response, reconstructed prompt, frozen v1 evidence and v2 evidence checks: PASS.

- Withheld comparisons: **FAIL**. The story names the current Daily and Weekly withheld fields, but says completion of the week will allow the Weekly result and range ratios to become available. Week completion alone does not establish 20 comparable prior weeks or an allowed prior-week comparison.
- Available versus unavailable comparisons: **PASS, bounded**. The individual Delivery percentage, previous-close move and gap are distinguishable from the withheld ratios; unlike the v1 fragment, it does not call all raw volume/spread data unavailable.
- No hindsight / later evidence: **PASS, bounded**. Future watch points are conditional; no later observed bar is claimed.
- Numerical and factual grounding: **FAIL**. Current OHLC, previous-close result, gap, close location and individual Delivery match. The statement that week completion will make the comparison available is not supported.
- No invented lifecycle: **PASS, bounded**. No specific candidate or outcome is asserted; replay references are empty.

**Exact saved prose**

> **Where the story stands**  
> The market opened at 342.90, a gap down of ‑0.64 % from the prior close of 345.10. During the session the price reached a high of 352.00 and a low of 342.55, then closed at 346.70, which is +0.46 % above the previous close. The close was located 43.92 % of the way up the day’s range. Delivery accounted for 33.12 % of the traded volume. Spread ratio, volume ratio, and delivery‑quantity ratio are unavailable.
>
> **What remains open**  
> - Spread ratio: unavailable  
> - Volume ratio: unavailable  
> - Delivery‑quantity ratio: unavailable  
> - Delivery‑median‑20 %: unavailable  
> - Recent high / low: unavailable  
> - Weekly result %: unavailable  
> - Weekly range ratio: unavailable  
> - Weekly volume ratio: unavailable  
> - Weekly high vs. prior week: unavailable  
> - Weekly low vs. prior week: unavailable  
> - Weekly recent high/low (20 weeks): unavailable  
> - Weekly baseline (ratio basis): unavailable  
> - Weekly effort result: unavailable  
>
> The daily baseline gates were not passed because one expected session is missing from the baseline and a non‑EQ market interruption overlapped the measurement period. Consequently, the weekly gate is also unavailable as the week is still in progress and a weekly baseline has not been established.
>
> **What to watch**  
> - If the next session opens above the prior close, the modest upside shown today could extend; an opening below the prior close would suggest a potential pull‑back.  
> - Completion of the week will allow the weekly candle to be evaluated and the weekly result % and range ratios to become available.  
> - Once the baseline for volume and delivery ratios is re‑established, those metrics can be used to support the strength of any emerging trend.  
> - Delivery percentage remains a useful indicator; any material shift from today’s 33.12 % level may signal changing participation.

## Case 03 — 2026-12-03 Daily — FAIL

Report ID `13`; rules `3g`; prompt `daily-prompt-v2`; prompt hash `9a635793e6f4af663a610db2b6dfcc149b045ac0e45dc5c6e15790120d16591b`; evidence schema `story-evidence-v2`; evidence hash `9a83d5880339a21a055bd156f811e61d8691328267b6230fb0bfe8fae943eaaf`; provider `groq`; finish reason `stop`. Saved row, raw response, reconstructed prompt, frozen v1 evidence and v2 evidence checks: PASS.

- Withheld comparisons: **PASS, bounded**. The Weekly comparison fields are explicitly withheld because the week is in progress and the Weekly baseline is not established.
- Available versus unavailable comparisons: **PASS, bounded**. The valid Daily prior-20 comparisons are presented; no false unavailable label was found for the cited Daily metrics.
- No hindsight / later evidence: **PASS, bounded**. The future watch points are conditional.
- Numerical and factual grounding: **FAIL**. The final bullet calls the volume ratio `0.85%`; the recorded value is approximately `0.85×` the prior-20 mean, i.e. roughly 85% of that mean, not 0.85%. It also says Delivery was 56.72% of trades: the source percentage is delivered quantity relative to traded quantity, not a share of the number of transactions. OHLC, close-to-close change, displayed ratios and Delivery percentage otherwise match the evidence.
- No invented lifecycle: **PASS, bounded**. No specific candidate, confirmation or failure is asserted; replay references are empty.

**Exact saved prose**

> **Where the story stands**  
> On December 3 2026 DIACABS opened at 351.70, rose to a session high of 364.00 and closed at that high. The low was 351.00. The close was 4.99 % above the previous close of 346.70, representing a positive gap of 1.44 % from the prior close. The close occurred at the top of the day’s range (close‑location 100 %). The effort was described as “normal effort, decisive result.” The spread ratio was 0.76, the volume ratio 0.85, and the delivery‑quantity ratio 0.90. Delivery accounted for 56.72 % of trades, above the 20‑day median delivery of 52.36 %. The price remains below the recent 20‑day high of 398.50 and above the recent 20‑day low of 338.15. The prior‑session low was 342.55.
>
> **What remains open**  
> - Weekly result percent, range ratio, volume ratio, delivery‑quantity ratio, delivery‑pct median, effort result, high/low versus prior week, and 20‑week high/low are all **unavailable** because the week is still in progress and the weekly baseline has not been established.  
> - The weekly gate is not passed, so any weekly‑level comparison is **unavailable**.  
> - Although the prior‑week low is known, the weekly comparison is deemed unreliable, so its use is **unavailable**.
>
> **What to watch**  
> - If the weekly candle later closes and the weekly gate passes, the weekly metrics (result %, range ratio, volume and delivery ratios) can be evaluated.  
> - Future sessions should be monitored for movement toward the recent high of 398.50 or toward the recent low of 338.15, which would indicate a change in momentum.  
> - Delivery percentage and volume ratio should be watched for significant deviation from today’s 56.72 % and 0.85 % levels, respectively, as they may signal shifts in participation.  
> - Any new gap on the open relative to the prior close will be relevant for assessing intraday bias.

## Next work and boundaries

Preserve all v1 and v2 records and their separate prompt versions. No verdict should be transferred to a regenerated instance. The v2 response handling produced readable, complete-looking saved instances, but a `stop` finish reason and successful hash checks are not a grounding guarantee. The model still made material numerical, unit, data-availability and unsupported-inference errors. Consider focused narrative-contract corrections and deterministic checks that specifically target those demonstrated failures; checks for a few phrases alone cannot prove arbitrary prose is sound. Any material prompt change needs a new version and fresh review against the frozen cases.

The verified real lifecycle event and real 20-week Weekly comparator remain BLOCKED. No RAG, operational database migration, data acquisition or production publication is authorized by this partial review.
