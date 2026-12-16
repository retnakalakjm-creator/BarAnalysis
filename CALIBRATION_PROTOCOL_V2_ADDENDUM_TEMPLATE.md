# Calibration Protocol v2: Dated Universe and Split Addendum

**Status: TEMPLATE. Not published. All fields in square brackets are owner decisions and must be completed before
publication. The protocol is not frozen until this addendum is published and the final freeze review is complete.**

Addendum date: [YYYY-MM-DD]
Applies to: CALIBRATION_PROTOCOL_V2.md, revision [4]
Written before: any v2 data collection and any v2 result.

## A1. Universe: owner-selected sample

Selection is manual and fixed before collection. The list may not be changed after results are seen. The analysis engine
does not reject stocks for price, liquidity, series, surveillance or trading category; those attributes are reported as
diagnostics only.

Selection rationale: [owner: state why these stocks were chosen].
Universe list: [owner: list the symbols with ISIN, one row each].
Number of symbols: [N].
Includes stocks that left the market during the period: [yes / no; if yes, list them and their last trading dates].
Ticker changes within the sample: [owner: list each rename and its ISIN, so one security is counted once].

**Scope statement (must appear in every report):** results describe this selected sample only and do not describe the
wider NSE market or any unselected stock.

Survivorship disclosure: [owner: state whether the sample is biased toward stocks that survived the period].

Diagnostics recorded per stock (descriptive, not gating): last close and above-100 flag at T0, 60-session average and median
traded value (approximate until NSE traded value is stored), trading-frequency count, restriction status and circuit-lock
count where reference data is supplied, and the audit coverage fields.

Pre-registered subgroup analyses, if any (price, liquidity, surveillance, circuit status): [owner: list, or "none"].

## A2. Split dates

- `T0` (start of training): [YYYY-MM-DD]
- `T1` (end of training): [YYYY-MM-DD]
- `T2` (last eligible starting date; the last price date must be at least H usable sessions later): [YYYY-MM-DD]
- Horizon H: 10 usable sessions (as in the protocol).

## A3. Per-symbol embargo (operational)

For each symbol `X`:
1. Let `U_X` be the symbol's own usable-session sequence (the protocol's usable-session rule, applied to `X`'s bars).
2. Let `t*_X` be the H-th element of `U_X` strictly after `T1` (the tenth usable session strictly after `T1`, H = 10).
3. Observations of `X` whose starting session lies in `(T1, t*_X]` are excluded from training and validation. They are excluded
   as observation starting points only. They are not deleted from the historical price series, and their bars remain available
   for computing features of later validation decisions.
4. A validation observation of `X` is one whose starting session `s` satisfies `t*_X < s ≤ T2`.
5. A training observation of `X` is one whose starting session is on or after `T0` and on or before `T1`, and whose
   H-session outcome window ends on or before `T1` (the purge). Training observations whose window extends past `T1`
   are excluded, whether confirmation or baseline.

## A4. Symbols listed after T0

[Owner: state, for any symbol not listed for the whole period, its first listing date. Such a symbol contributes only
observations whose windows lie entirely within its listed period. If none, state "none".]

## A5. What this addendum does not change

- The estimand, horizon, labels, outcome measures, baseline definitions and evidence criteria of the protocol.
- The rules version (3g) and the purge and embargo principles.

## A6. Sign-off

Owner: [name]
Date: [YYYY-MM-DD]
Frozen protocol reference: CALIBRATION_PROTOCOL_V2.md revision [4], with this addendum.
