# BarAnalysis Calibration Protocol v2: Prospective Test of Confirmations

Protocol version: **v2, revision 4**
Status: **proposed; not frozen.** Revision 4 resolves the reporting and bootstrap-wording points from review of revision 3.
The estimand in section 7 is accepted. Freezing also needs the dated universe and `T0`/`T1`/`T2` addendum, which only the
owner can choose. Written 15 December 2026, before any new data was acquired and before any v2 result exists.
No v2 code exists yet.
Relationship to v1: v1 is an event-conditioned classification and is unchanged. v2 is a separate predictive experiment.
v1 results may not be cited as v2 evidence.

## 1. Question (single estimand throughout)

Does the state known at the close of a **confirmation session** carry information about the price path over the next
ten usable sessions, compared with an **unconditional baseline**: the forward returns from every eligible
non-confirmation session in the same universe and period?

Every later section uses this estimand. Nothing in v2 conditions the baseline on future events.

## 2. What the comparison can establish

- Estimand: `Δ` = median forward return of confirmation decisions minus the baseline statistic (section 7).
- A stable, out-of-sample `Δ` supports a statement that confirmation was followed by a different distribution of
  returns from the unconditional baseline. It does not establish a trading edge, an expected return, or a probability
  for any trade.

## 3. Population and rules

- Rules version: **3g**, frozen. A change to the state rules starts a new protocol.
- Confirmation population: every **CONFIRMED** event the frozen rules generate on the frozen universe. The decision session
  is the session on which the event is emitted.
- One decision per candidate. A candidate confirmed, broken and reclaimed is one decision, counted at its first confirmation.

## 4. Decision point

- The decision is taken at the **close of the confirmation session** `D`.
- Only information available at the close of `D` may be used.

## 5. Features (decision-time only)

Every feature is computed with the as-of date set to `D`. Never read an end-of-dataset state.

| Feature | Source |
|---|---|
| Opening level, and the close's distance from it in ATR units | Layer 1 structure, as of `D` |
| Sessions from opening to `D` (age) | State, as of `D` |
| Tests of the level before `D` (`test_count` at `D`) | State, as of `D` |
| Median volume ratio and close location on `D` | Layer 1, as of `D` |
| Close-to-close return on `D` against the immediately previous trading session | Layer 1, as of `D` |
| Weekly bias at `D` (completed prior week and week-to-date, as published) | Layer 1 weekly, as of `D` |
| Index return on `D`, where available | Layer 1, as of `D` |
| Delivery percentile on `D`, only where coverage is sufficient | Layer 1, as of `D` |

Forbidden as features: any value from a session after `D`; the candidate's final status; the `confirmed_levels` buckets as
they stand at the dataset end; `held_sessions`, `break_count` and `reclaim_count` at the dataset end; any figure computed
with an as-of date later than `D`.

## 6. Outcome and horizon

- Horizon **H = 10 usable sessions**, starting with the **next usable session after the starting session**. For a
  confirmation decision the starting session is `D`; for a baseline observation it is the baseline session `s`.
- **Usable session:** the rule shared by the replay and the harness: a normal session that is clean (valid OHLC, valid
  positive volume, no unexplained price break), on the symbol's own session sequence.
- Primary outcome: `fwd_H` = (close at the H-th usable session after the starting session / close at the starting
  session − 1) × 100.
- Secondary outcomes, descriptive only: maximum adverse and favourable excursion over the window.
- An observation whose window is not fully stored by the data end date is **excluded and counted**.

## 7. Baseline (unconditional, primary)

**Baseline population.** Every usable session `s` of every universe symbol, excluding `s` itself if it is a confirmation
decision, whose H-session outcome window is fully stored. The inclusion rule depends only on `s` and on the stored data
up to the window's end. It does not depend on whether a confirmation occurs inside the window.

**Overlap.** Baseline windows of one symbol overlap, and some contain confirmation decisions. Both are accepted. Their
effect on uncertainty is handled by the symbol-level bootstrap (section 10), which resamples whole symbols and therefore
keeps each symbol's dependence inside its cluster.

**Weighting.** Each symbol contributes equally to the baseline. The baseline statistic is the equal-weight average, across
symbols, of each symbol's median baseline forward return.

**Estimate.** `Δ = median(fwd_H over confirmation decisions) − baseline statistic`.

**Secondary baseline, descriptive only.** The **event-free baseline** keeps only baseline sessions whose window contains
no confirmation decision on the same symbol. It is a selected, event-free comparison, not an unconditional market baseline.
It is reported beside the primary baseline so that the effect of excluding confirmation-containing windows is visible. It is
not the primary comparison and supports no claim by itself. It must never be described as the unconditional baseline.

**Sensitivity, descriptive only.** A non-overlapping subsample of the baseline (greedy selection in date order within each
symbol) is reported as a sensitivity check on dependence. It is not the primary comparison.

## 8. Chronological split, purge and embargo

- Usable-session sequence: each symbol's own. Embargo and purge are counted in that symbol's usable sessions, under the
  same calendar and cleanliness rules as the outcome horizon.
- **Training period:** observations (confirmation decisions and baseline sessions) whose starting session lies in `[T0, T1]`.
- **Purge (both kinds).** Every training observation whose H-session outcome window extends past `T1` is excluded:
  confirmation observations and baseline observations alike. Its window must end on or before `T1`.
- **Embargo and validation period (operational, fixed).** For each symbol `X`, let `t*_X` be its tenth usable session strictly
  after `T1`, counted on `X`'s own usable-session sequence. Validation observations must have a starting session `s` satisfying
  `t*_X < s ≤ T2`. Observations starting in `(T1, t*_X]` are excluded from both training and validation. These are excluded as
  observation starting points only. The historical bars remain available for computing features of later validation decisions.
- **No cross-period price use.** No training outcome, confirmation or baseline, may use a price from the validation period.
  No validation outcome may use a price from before the start of the validation period's embargo-adjusted window.
- `T0`, `T1`, `T2` are fixed in a dated addendum before any data is collected.
- **T2 is the last eligible starting date, not the last price date.** The data must extend H usable sessions beyond `T2`.
  Observations near `T2` without a complete window are excluded and counted.

## 9. Universe and data requirements

- **Universe: an owner-selected sample.** The owner selects the stocks manually before collection, and the list is fixed
  in the dated addendum. The list may not be changed after results are seen. Selection is not a rule-based screen: the
  analysis engine does not reject stocks for price, liquidity, series, surveillance or trading category. Those attributes
  are reported as descriptive diagnostics for each stock (see below).
- **Scope of every v2 conclusion.** Results describe the selected sample only. They do not describe the wider NSE market,
  any other sector, or stocks that were not selected. A statement about the market needs a separately documented population
  design, which is not part of v2.
- **Selection bias.** A hand-picked sample can be biased in ways that a screen would not be. The addendum must record
  the selection rationale and must state whether the sample includes stocks that left the market during the period. A
  sample of currently prominent names is a survivorship-biased sample, and the report must say so.
- **Diagnostics reported per stock (descriptive, not gating):** last close and whether it is above 100, median and average
  traded value over the previous 60 sessions (an approximation until NSE traded value is stored), trading-frequency count,
  restriction status and circuit-lock count where reference data is supplied, and the data-coverage fields of the audit.
  Descriptive covariates may explain results but do not change membership.
- **Subgroup analysis.** Any analysis split by price, liquidity, surveillance or circuit status is secondary and must be
  pre-registered in the addendum. It is not used to select the primary sample.
- Data: bhavcopy OHLCV and delivery, the trading calendar with special sessions, and index closes for the benchmark.
  Each source is recorded with its date and any corrections.
- Survivorship: stocks that left the universe during the period are kept for the periods they were listed.
- Corporate actions: until adjusted prices exist, any observation whose window spans an unadjusted break is excluded and counted.

## 10. Evidence criteria and reporting (fixed in advance)

Primary comparison: `Δ` (section 7) in the validation period, on the selected sample (section 9).
Every reported `Δ` carries the scope statement of section 9.

A **stable difference, out of sample** requires all of:

1. At least **30** validation confirmation decisions, from at least **3** symbols.
2. No single symbol supplies more than **40%** of the validation confirmation decisions.
3. The sign of `Δ` in the validation period equals its sign in the training period.
4. `|Δ|` in the validation period is at least **1.0 percentage point**.
5. One primary comparison. Secondary baselines, sensitivity checks, secondary outcomes and per-label splits are
   descriptive and support no claim alone.
6. A symbol-level bootstrap interval for the validation `Δ`, resampling symbols with replacement and recomputing both
   statistics (section 7) for each resample, excludes zero. Resamples: 2,000. Seed: 20261215.

**Mandatory reporting.** Every v2 report states, for the validation period:
- per symbol: the confirmation decision count and its percentage of all confirmation decisions;
- per symbol: the median forward return of its confirmation decisions;
- per symbol: the baseline observation count;
- the pooled confirmation median, and the **leave-one-symbol-out pooled median**: the pooled median recomputed with each
  symbol omitted in turn, so the influence of each symbol on the pooled result is visible;
- the baseline statistic, with each symbol's median baseline forward return;
- the number of symbols, and the bootstrap interval in full;
- the primary baseline and the secondary event-free baseline side by side.

A median is not additive, so no symbol is assigned a share of the pooled median. Concentration and influence are shown by
the counts, the per-symbol medians and the leave-one-out medians.

**Independence.** Greedy non-overlapping selection (section 7, sensitivity) prevents overlapping outcome windows within a
symbol and reduces mechanical dependence. It does **not** guarantee statistical independence. Returns remain dependent
through market-wide movements, volatility regimes and serial correlation. Inference relies on the symbol-level bootstrap,
and its limits are stated in section 12.

**What the symbol bootstrap captures.** Resampling whole symbols preserves within-symbol dependence, including overlapping
windows and serial dependence inside a symbol. It does **not** preserve common shocks on the same date across different
symbols, such as market-wide moves. Cross-symbol dependence is therefore not fully accounted for, and the interval may be
too narrow. A date-block or two-way symbol-and-date resampling method may be considered in a future methodological revision.
That would be a different inference method and must be fixed in writing before use. It is not adopted here.

**Interpretation limits.** Three symbols are very few clusters for a bootstrap. An interval that excludes zero, with few
symbols, is weak evidence and must not be described as strong statistical proof. Criterion 6 is one of six.

Outcomes are reported as **stable difference, out of sample** (all six met), **inconclusive** (some met), or
**no detected difference** (none met). No result is reported as a probability or a forecast.

## 11. Acceptance tests required before the protocol is executed

Design requirements for the implementation, to be written before any v2 result exists:

- **Leakage:** features for decision `D` are unchanged when bars after `D` are appended to the store.
- **Purge (confirmation and baseline):** no training observation's outcome window, of either kind, overlaps the validation period.
- **Embargo boundary (off-by-one guard), tested separately per symbol and for symbols with different usable-session calendars:**
  no observation whose starting session lies in `(T1, t*_X]` enters validation. The first eligible validation starting session
  is the first usable session of `X` strictly after `t*_X`. A test with a symbol whose calendar has a holiday or special session
  inside the window must confirm that `t*_X` is the tenth usable session, not the tenth calendar session.
- **Retained history (embargo bars are excluded as starting points, not deleted).** Construct a validation decision `D` after `t*_X` whose historical feature calculation requires a bar from the embargo interval `(T1, t*_X]`. Verify that: (a) the embargo-period bar is still present in the historical data; (b) the validation feature for `D` uses that bar; (c) no observation starting in `(T1, t*_X]` enters the validation population. This guards against an implementation that deletes embargo bars instead of merely excluding them as starting points.
- **Baseline population:** the primary baseline includes a non-confirmation session whose window contains a confirmation,
  and excludes confirmation decisions as starting points.
- **Event-free baseline:** the secondary baseline excludes every session whose window contains a confirmation, and is never
  used as the primary comparison.
- **Sensitivity sampling:** selected sensitivity windows of one symbol do not overlap.
- **Baseline weighting:** each symbol carries equal weight in the primary baseline statistic.
- **Reporting:** per-symbol decision counts and shares, per-symbol medians, the pooled median and the leave-one-symbol-out medians are present in every report.
- **Version:** v2 refuses any store holding a rules version other than 3g.
- **Single count:** a candidate confirmed once contributes exactly one decision.
- **Horizon completeness:** an observation whose window is not fully stored is excluded and counted, never silently kept.

## 12. Known limitations accepted in advance

- Confirmation is rare under the current rules. The threshold in section 10 may need many symbols and years.
- The universe is one market over one regime. A result may not transfer.
- Confirmation depends on the rule as defined. A different confirmation rule is a different experiment.
- Delivery and index features depend on coverage the early history may lack. Missing coverage is a missing feature, not zero.
- Returns are dependent beyond the symbol level and beyond overlapping windows. The symbol-level bootstrap approximates this
  dependence only roughly, especially with few symbols.

## 13. Revision record

- **Revision 1 (15 December 2026):** initial design.
- **Revision 2:** purge extended to baseline observations; no cross-period price use; baseline eligibility by whole window;
  non-overlapping baseline sampling; equal symbol weighting; per-symbol embargo; T2 as the last eligible starting date;
  interval interpretation limits.
- **Revision 4 (proposed):** the per-symbol "share of the pooled confirmation statistic" is replaced by per-symbol decision
  counts and shares, per-symbol medians, the pooled median and leave-one-symbol-out pooled medians, because a median has no
  additive symbol contributions. The bootstrap section states explicitly that it does not capture cross-symbol common shocks.
  The event-free baseline is labelled a selected, event-free comparison throughout.
- **Revision 3 (accepted estimand):** the baseline is unconditional (primary). Revision 2's whole-window exclusion of
  confirmation-containing windows is retained only as a named secondary **event-free baseline**, because it estimates a
  different question. Non-overlapping selection is a sensitivity check, not the primary definition. Independence wording
  corrected. Confirmation-side per-symbol reporting made mandatory. The estimand was pending owner confirmation at revision 3 and was accepted before revision 4.

## 14. What is not decided here

- The universe list and the dates `T0`, `T1`, `T2`: fixed in a dated addendum before any data is collected.
- Adjusted-price methodology for corporate actions.
- Any use of v2 for trading decisions. v2 cannot make that claim by itself.
