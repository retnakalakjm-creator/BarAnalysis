# BarAnalysis Layer 2 Calibration Protocol

Protocol version: **v1** (estimand clarified in section 13; rules unchanged)
Written: 14 December 2026, before any calibration result was computed.
Status: frozen. Changes require a new version and a written reason. Results may not be used to change v1.

## 1. Purpose

Establish whether Layer 2 candidate states carry predictive information about the subsequent
price path, and under what conditions. Until this protocol is satisfied, Layer 2 states are
**descriptive**: they describe what the rules detected, not what is likely to happen.

## 2. Unit of analysis

- A **candidate** is one hypothesis opened by the state engine on one stock on one session.
- A candidate is identified by `(symbol, candidate_id)`. `candidate_id` is `<opening date>-heavy-down-weak-close`.
- A candidate is counted **once**, regardless of how many times the replay that produced it has run,
  and regardless of how many events it generated.
- Each candidate is evaluated at the **dataset end date** only. No candidate is evaluated at an earlier as-of date.

## 3. Rules-version isolation

- Every candidate is tagged with the exact state rules version that generated it (`RULES["version"]`).
- Outcomes are reported per rules version. Candidates from different versions are never pooled.
- A pooled figure may be reported only if every contributing version is identical.

## 4. Horizon

- **Horizon H = 10 usable sessions** after the opening session.
- A session is usable if it is a clean, non-special normal session (the same rule the replay uses).
- A candidate is **evaluable** only if the horizon session is stored and no later than the dataset end date.
  Candidates whose horizon is not observable are **excluded and counted** (never silently dropped).

## 5. Labels

Each evaluable candidate receives exactly one label, determined by the state events dated on or
before the horizon session:

| Label | Rule |
|---|---|
| `CONFIRMED` | A CONFIRMED event occurs within the horizon. (Confirmation before failure takes precedence if both occur; the label records the first terminal-type event.) |
| `FAILED` | A FAILED event occurs within the horizon and no CONFIRMED event does. |
| `CHALLENGED_UNRESOLVED` | No CONFIRMED or FAILED event within the horizon, and at least one CHALLENGED event. |
| `NO_RESOLUTION` | No CONFIRMED, FAILED or CHALLENGED event within the horizon. |

Notes on labels:
- A `CONFIRMED` candidate later broken (`BROKEN_AFTER_CONFIRMATION`) keeps the `CONFIRMED` label. The
  break is recorded as a separate flag, `broken_within_horizon`, and is not a label.
- `EXPIRED` and `RETEST` events do not alter the label by themselves.
- `UNRESOLVED` is not a label. A candidate whose horizon is not observable is excluded (section 4).

## 6. Outcome measures

Measured at the horizon session H, relative to the candidate level (the opening session's low):

- **Primary outcome:** `fwd_close_pct` = (close at H / level − 1) × 100.
- **Secondary outcome:** `max_adverse_pct` = (lowest low over sessions 1..H / level − 1) × 100.
- **Secondary outcome:** `max_favourable_pct` = (highest high over sessions 1..H / level − 1) × 100.

No other horizon is used for the calibration decision. Horizons 1, 3 and 5 from the ledger are
descriptive only.

## 7. Data split

- **Training (in-sample) period:** candidates opened on or before **2026-08-31**.
- **Validation (out-of-sample) period:** candidates opened after **2026-08-31**, with an evaluable horizon.
- The split date is fixed in this protocol. It is not chosen from the data.
- A candidate's label and outcomes are computed from its own horizon only. No candidate spans the split
  in a way that uses validation-period data to label a training-period candidate beyond its horizon.

## 8. What calibration may do

In-sample (training period only):
- Count candidates by label, per rules version, and per symbol.
- Report the distribution of primary and secondary outcomes by label.
- Report whether any label separates the primary outcome from the others.

Calibration may **not**:
- change the horizon, the labels, the outcome measures, or the split date after seeing results;
- drop candidates after seeing results (exclusions are defined in section 4 only);
- add or remove states or thresholds in response to in-sample results.

## 9. Out-of-sample validation

A state's descriptive claim may be upgraded to a **validated** claim only if, on the validation
period, all of the following hold:

1. At least **30** evaluable candidates carry the label.
2. Candidates come from at least **3** distinct symbols.
3. The direction of the primary-outcome difference (label versus all other labels) is the same as in
   the training period.
4. The difference in median primary outcome is at least **1.0 percentage point** in that direction.

These thresholds are fixed here. A state that does not meet them stays **descriptive**.

## 10. Evidence status

Every reported state carries one of three statuses:

- `descriptive`: the rule detects the state; no predictive claim is made. This is the default.
- `in-sample signal`: a difference appears in the training period only. Not evidence.
- `validated (event-conditioned)`: section 9 is satisfied for the same rules version. Under v1 this is a statement about candidates classified by their own horizon, not a predictive claim (section 13).

No status may be reported as a probability. No narrative may describe a descriptive state as likely.

## 11. Reporting

Every calibration report states: protocol version, rules version, dataset (symbols and date range),
number of candidates, number excluded and why, number per label per split, and the evidence status.

## 12. Known limitations accepted in advance

- Thresholds in `RULES` are defaults. The calibration tests them; it does not retune them.
- Adjusted prices (splits and bonuses) are not yet applied. Candidates whose baseline spans a
  corporate-action break are handled by the engine's existing suppression rules.
- Outcomes use the stored bars. Gaps in stored data reduce the evaluable sample and are counted.

## 13. Estimand clarification (added after the v1 pilot review; v1 rules unchanged)

v1 measures the **event-conditioned outcome** of each opening candidate: its label uses the state
events inside its own ten-session horizon, and its primary outcome is measured at the end of that
same horizon. This answers: *how did candidates that confirmed, failed or stayed unresolved perform
by the end of their own window?* It does not answer: *could the state known at a decision point predict
the next ten sessions?*

Consequences for v1:
- `predictive_claims_supported` is `false` in every v1 report.
- Under v1 a result may be reported as `validated (event-conditioned)`. It may not be reported as a
  predictive validation, a probability, or a trading signal.
- The v1 pilot (SBIN and SFL, 11 candidates) is kept for audit as a historical v1 result.

A predictive question needs a separately versioned protocol (v2, to be written before data collection)
with these features, which are not in v1:
- decision points defined from information available at that point only (for example, the close of the
  session on which a candidate confirms);
- an outcome window that starts after the decision point, not inside the window that produced the label;
- the same unit, horizon, split and evidence discipline as v1, fixed before results are seen.

Until v2 exists, every Layer 2 state is descriptive, and no calibration result supports a claim about
future price behaviour.

## 14. Reporting additions (v1, from the review)

Reports now include the dataset block (per symbol: usable sessions, first and last usable session, the
as-of date), the estimand and `predictive_claims_supported`, and a per-symbol breakdown of labels so that
concentration in one stock stays visible. A result concentrated in one or two symbols is not a
cross-symbol result, however many candidates it contains.
