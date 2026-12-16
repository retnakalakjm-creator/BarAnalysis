# DIACABS Source Check: Findings

Date of check: 16 December 2026. Input: `DIACABS_source_check.zip`, 64 original `sec_bhavdata_full_DDMMYYYY.csv` files.
No repository or database change was made. All figures below were computed from the supplied files.

## 1. Coverage

- The ZIP contains 64 daily files, dated 3 August to 3 November 2026.
- The expected trading sessions in that window are 64 (weekdays, less 14 September, 2 October and 20 October 2026).
- Files present: 64. Expected sessions missing from the ZIP: none. Extra dates: none.
- Every file contains exactly one DIACABS row, so no DIACABS session is missing from the source window.

## 2. Series transitions (confirmed from source)

| Date | Series | Count |
|---|---|---|
| 3 August 2026 | EQ | 1 |
| 4 August to 2 November 2026 | BE | 62 |
| 3 November 2026 | EQ | 1 |

- Transition 1: EQ to BE, `transition_session` 4 August 2026, `last_session_before` 3 August 2026, zero intervening missing sessions.
- Transition 2: BE to EQ, `transition_session` 3 November 2026, `last_session_before` 2 November 2026, zero intervening missing sessions.
- The 3 November return to EQ is confirmed by the 3 November source file. It is no longer an inference from the database.
- Both transitions are `observed_in_source_files`. Neither has a circular in the record. Their status is `observed_unconfirmed`
  under the revision 3 contract, until an NSE circular is recorded for each.

## 3. Delivery fields: BE placeholder, not zero and not a ratio

- Every BE row (15,236 market-wide, including all 62 DIACABS rows) and every BZ row (1,956) stores `DELIV_QTY` and `DELIV_PER`
  as the literal placeholder `-`.
- Smaller counts of the same placeholder occur in SM (15), ST (4), GB (2) and EQ (1: GSEC10ABSL, 11 September 2026).
- The source therefore does not report delivery for BE or BZ. The earlier working label `not_comparable` is replaced by
  **`not_reported`**: delivery is absent from the source for these series.
- Stored value: NULL, with `delivery_status = 'source_placeholder'`. The placeholder token is kept in `bar_source_evidence`.
  It is never converted to zero, because zero would be read as a measured delivery of nothing.

## 4. Delivery consistency: EQ rows

- For EQ rows where both fields are numeric and volume is positive, `DELIV_PER` agrees with `DELIV_QTY / TTL_TRD_QNTY × 100`
  to within 0.5 percentage point in every file except one.
- Across 168,315 EQ rows, 2,513 disagree by more than 0.5 percentage point. All 2,513 lie in one file: 11 September 2026.
- The other 63 files show no such disagreement. The EQ rows in those files agree with the recomputed ratio to within
  0.01 percentage point for about 98% of rows.

## 5. The 11 September 2026 delivery inconsistency

- On 11 September 2026, stored `DELIV_PER` is systematically above the recomputed ratio. Median stored-to-recomputed ratio
  is 1.12. Median difference is +5.9 percentage points. About 95% of the 2,636 EQ rows with both fields differ by more than
  0.5 percentage point.
- The offset is systematic, not random noise. This pattern is consistent with a different denominator or a restated field in
  that file. The supplied data cannot say which field is wrong.
- Scope: 98 of the 100 selected calibration names have rows that disagree on 11 September 2026.
- Consequence: delivery percentages for 11 September 2026 are unreliable for the affected names. Delivery-based metrics for that
  session, and any baseline that includes it, must be withheld until the source is re-checked.

## 6. Implications for the design (revision 3.1)

1. BE/BZ delivery policy: `not_reported` (not `not_comparable`). Stored as NULL with `delivery_status = 'source_placeholder'`.
   BE/BZ volume, close, range and price-action metrics are unaffected and remain usable.
2. Add a daily delivery integrity check at ingestion: for each file, recompute `DELIV_QTY / TTL_TRD_QNTY × 100` for numeric rows
   and compare with `DELIV_PER`. A file whose disagreement rate exceeds a pre-set threshold is flagged at file level, and its
   delivery values carry `delivery_status = 'internally_inconsistent'`. They are withheld from delivery baselines. The threshold
   must be fixed before the check is implemented. This check would have caught 11 September 2026.
3. The series transitions in section 2 are now derivable from source. Their status stays `observed_unconfirmed` until circulars
   are recorded.
4. The DIACABS source check closes the pending input from revision 3, section 11, item 1, and the 3 November item, item 2.

## 7. What this check does not establish

- It does not establish which field is correct on 11 September 2026. That needs the NSE original for that date, or an
  independent reference.
- It does not establish the settlement meaning of BE/BZ delivery. It establishes only that the source does not report it.
- It does not validate OHLCV values against any external reference.
- The series transitions are supported by source files, not yet by circulars.
