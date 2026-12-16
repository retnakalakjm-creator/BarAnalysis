# Series-Aware Data Model and Migration Design, Revision 3

Status: **design revision 3.8, 16 December 2026. Not frozen.** Revision 3.2 specified the delivery integrity contract (section 15). Revision 3.3 (section 16) clarified it. Revision 3.4 (section 17) followed. Revision 3.5 (section 18) followed. Revision 3.6 (section 19) followed. Revision 3.7 (section 20) followed; revision 3.8 (section 21) overrides section 20 where they differ.
Revision 1 is archived as `SERIES_AWARE_DATA_MODEL_DESIGN_rev1.md` and is **superseded**. Revision 2 is superseded by this
revision; its contradictions are listed in section 0.
No code has changed and the database is unchanged. Freeze happens after review of this revision.

## 0. What changed from revision 2

| Review finding | Revision 3 position |
|---|---|
| Existing rows have NULL ISIN; the conflict rule would flag NULL against a resolved ISIN | Separate **enrichment** (NULL to a verified value, with provenance) from **conflict** (established value differs). Enrichment never overwrites an established value (section 3.3). |
| Reference tables populated after the re-import that needs them | Step order changed: references are built and validated first (section 7). |
| Corroborating files lack a row-level link | New `bar_source_evidence` table keyed by (symbol, date, run) (section 3.4). |
| Blanket 20-session reset does not match the metric windows | Reset rules are per metric, following each metric's existing lookback and coverage requirements (section 4). |
| Layer 2 transition precedence unspecified | Transition processing runs before the usability check and closes every active unconfirmed candidate whose lifecycle crosses it (section 5). |
| `series_transitions` schema and derivation undefined | Specified in section 6. |
| Calibration treatment of transitions not decided | Decided: transition-censored candidates excluded from resolved outcomes and reported separately; baseline observations censored by the same forward-window rule (section 7). |

## 1. Problem (unchanged)

`bars` is keyed by `(symbol, date)` and holds no series or ISIN. `ingest()` keeps only EQ rows. The owner's workflow
discarded DIACABS's 62 BE sessions and PGINVIT's 257 IV sessions. `load_context()` defaults the series to `"EQ"`.

## 2. Requirements (unchanged)

1. Each stored bar records the NSE series it was traded under.
2. Each instrument records its ISIN and instrument class.
3. A selected instrument keeps its history across series and ticker changes, linked by ISIN.
4. Delivery and baseline metrics follow the series and class of each observation.
5. Nothing is backfilled or overwritten silently. Each stored value records how it was established.
6. The migration is backed up, transactional, verified and reversible.

## 3. Keys, enrichment, conflicts and evidence

### 3.1 Key

`bars` keeps `PRIMARY KEY (symbol, date)` for this migration. Changing the key to `(isin, date)` is a later step.

### 3.2 Field-by-field comparison

For each source record with key `(symbol, date)`, compare each field with the existing row (if any). A field is one of:

| Existing value | Source value | Outcome |
|---|---|---|
| NULL | NULL | No change. Not a conflict. |
| NULL | value | **Enrichment** (section 3.3), if the reference and provenance rules are met. Otherwise recorded as an unenriched candidate in `bar_source_evidence`. |
| value | NULL | No change. The source is silent on this field. Recorded as evidence only. |
| value | same value | Corroboration. Recorded in `bar_source_evidence`. No write. |
| value | different value | **Conflict.** Quarantined in `ingest_conflicts`. The existing value is kept. |

A record with no existing row is inserted, with the source value and provenance for each field.

Market fields (prices, volume, delivery) are compared the same way. A price difference is a conflict, not an enrichment.

### 3.3 Enrichment operation (ISIN and series)

Enrichment is a controlled, separately logged operation. It runs only after the reference tables are built and validated (section 7).

Preconditions for enriching `isin` on an existing bar:

1. The bar's `isin` is NULL.
2. Exactly one effective-dated reference mapping applies to `(symbol, date)`.
3. The mapping's `source` is an NSE reference, and its validation status is `verified`.
4. The enrichment does not create a duplicate ISIN for the symbol on that date.

If all four hold, set `isin` and `isin_source = 'reference_effective_dated'`, and write an `enrichment_log` row with the bar key,
old value (NULL), new value, mapping id and operator. An established non-NULL `isin` is never replaced by enrichment. If the
mapping disagrees with an established value, the disagreement goes to `ingest_conflicts`.

Enrichment of `series` follows the same rule. A bar with `series = 'EQ'` and `series_source = 'inferred_from_ingest_filter'`
may have its provenance upgraded to `source_file` when a source file with `SERIES = EQ` for that exact `(symbol, date)` is
matched. The value is unchanged. The upgrade is logged. A source file showing a different series is a conflict.

### 3.4 Row-level source evidence

`bar_source_evidence` (new), one row per source record examined:

| Column | Meaning |
|---|---|
| `evidence_id` | Primary key |
| `run_id` | The `ingest_runs` row (file) that supplied the record |
| `symbol`, `date` | The `(symbol, date)` the record corroborates or conflicts with |
| `source_row_number` | Line number in the source file |
| `source_row_sha256` | Hash of the original row text, so the exact row can be re-identified |
| `source_series`, `source_isin` | Values as read from the file (`source_isin` NULL where the file has no ISIN column) |
| `source_close`, `source_volume`, `source_deliv_qty`, `source_deliv_pct` | Market values as read |
| `match_status` | `inserted`, `corroborated`, `enriched`, `conflict`, `silent_on_field` |
| `bar_rowid` | The `bars` row it refers to, when one exists |

`bars.run_id` records only the run that created the row. All corroborating evidence is held in `bar_source_evidence`, so a
row can be traced to every file that supports it. `ingest_runs` keeps the file-level metadata and counts, which are
derived from this table.

### 3.5 `ingest_conflicts` and `enrichment_log`

`ingest_conflicts`: `conflict_id`, `symbol`, `date`, `field`, `existing_value`, `source_value`, `existing_run_id`,
`source_run_id`, `status` (`open`, `resolved_keep_existing`, `resolved_replace`), `resolved_by`, `resolved_at`.
A conflict is resolved only by an explicit owner action, recorded here. Replacing an existing value is never automatic.

`enrichment_log`: `enrichment_id`, `symbol`, `date`, `field`, `old_value` (NULL), `new_value`, `mapping_id`, `applied_at`,
`applied_by`.

### 3.6 Provenance fields

| Field | Values |
|---|---|
| `series_source` | `source_file`; `inferred_from_ingest_filter` (EQ-only path, provenance only); `unknown` |
| `isin_source` | `source_file`; `reference_effective_dated`; `reference_snapshot` (flagged, not used for enrichment); `unknown` |
| `instrument_class_source` | `reference_circular`; `reference_master`; `inferred_from_series` (flagged); `unknown` |

Each field has its own provenance. A series from a file and an ISIN from a reference can differ, and both are recorded.

## 4. Metric-specific post-transition rules

The transition session itself is **never an ordinary baseline observation** for any metric. It is excluded and flagged
`series_transition_session`, until its handling is recorded.

| Metric | Existing window | Post-transition rule |
|---|---|---|
| Daily ratios (volume, delivery, range) | 20-session baseline | Use only clean, compatible, post-transition sessions. Require the full 20-session baseline. If fewer are available, withhold the ratio and report `insufficient_post_transition_baseline`. |
| Weekly ratios | 20-week baseline | Use only complete, verified, post-transition weeks. The **transition week** (the calendar week containing the transition session) is excluded from every baseline and is reported separately with its own flag. |
| Transition week itself | n/a | Its weekly candle is computed from the sessions on each side. It is labelled `mixed_series_week`. Its ratios are withheld. Its close location and range may be shown descriptively, not as a baseline-compatible measurement. |
| Percentiles | 250-session lookback | Never mix pre-transition observations. Require the applicable post-transition coverage. Otherwise withhold, as the existing coverage rule does. |
| Beta | up to 60 paired observations, at least 20 valid | Use only post-transition paired observations. Keep the minimum of 20 and the maximum of 60 valid pairs. |

These rules replace the blanket 20-session reset in revision 2. Each follows the metric's own lookback and coverage requirement,
which is the corporate-action principle applied per metric.

## 5. Layer 2 (state engine)

### 5.1 Processing order on every session

In `replay`, for each session in order:

1. **Transition processing first.** If the session is a transition session for the instrument's ISIN (section 6), it is processed
   before any other step.
2. **Close crossing candidates.** Every active unconfirmed candidate (status `CANDIDATE` or `CHALLENGED`) whose lifecycle crosses
   the transition is closed with status `SERIES_TRANSITION`. This applies to any candidate opened before the transition and still
   active on it, not only one opened on the preceding session.
3. **Usability check.** Only then, `_usable(d)` is evaluated, and the usual price-action logic runs on usable sessions.

The order matters. In the current `state_engine.py`, replay skips a day when `_usable(d)` is false before candidate states are
processed. A transition-day bar that is itself unusable would therefore leave a candidate open. Under this order the candidate is
closed whether or not the transition-day bar is usable.

### 5.2 Confirmed levels

A confirmed level is not closed by a transition. Its later price events continue to be recorded. Baselines for any new event
follow section 4. No new candidate opens until the post-transition baselines it needs are complete.

### 5.3 Events and history

Events are appended with the `series` and `isin` they were generated under. Event payloads are not rewritten when history is
re-read. Replays read series from `load_bars()`, so a replay gives the same states whether or not the history contains a
transition, given the same bars.

## 6. `series_transitions`

### 6.1 Schema

| Column | Type | Meaning |
|---|---|---|
| `transition_id` | INTEGER PK | |
| `isin` | TEXT NOT NULL | Security identity. Required. |
| `symbol_before`, `symbol_after` | TEXT | Symbols on each side, if the ticker also changed |
| `from_series`, `to_series` | TEXT NOT NULL | Series on each side |
| `last_session_before` | DATE | Last observed session on `from_series` |
| `transition_session` | DATE NOT NULL | First observed session on `to_series`. Unique per ISIN. |
| `intervening_missing_sessions` | INTEGER | Expected sessions with no bar between the two observations |
| `derivation` | TEXT NOT NULL | `observed_in_stored_bars` or `observed_in_source_files` |
| `source_run_id` | INTEGER | The `ingest_runs` row that first showed the change |
| `circular_ref` | TEXT | NSE circular confirming the change, if any |
| `status` | TEXT NOT NULL | `observed_unconfirmed`, `confirmed` |
| `detected_at` | TEXT NOT NULL | |

Key: `UNIQUE (isin, transition_session)`.

### 6.2 Derivation contract

1. Restrict to bars with a non-NULL `isin`. A symbol with no ISIN on its bars is not used for derivation. Such a symbol produces
   no transition row, and its series changes are reported as `series_transition_unresolved_no_isin`.
2. Order each ISIN's observed bars by date. A transition exists where the `series` of consecutive observed bars differs.
3. `transition_session` is the later bar's date. `last_session_before` is the earlier bar's date.
4. `intervening_missing_sessions` counts expected calendar sessions strictly between the two dates with no stored bar. A non-zero
   value is reported. It does not move the transition date.
5. Bars with `series` NULL or `series_source = 'unknown'` do not drive derivation. Where a NULL series sits between two known series,
   the transition is recorded as `observed_unconfirmed` with the gap flagged, not guessed.
6. `status` is `confirmed` only when a circular is recorded in `circular_ref`. Otherwise `observed_unconfirmed`.
   Calibration and downstream uses report the status.

Example: DIACABS, `from_series` EQ, `to_series` BE, `transition_session` 2026-08-04, `last_session_before` 2026-08-03,
`derivation` `observed_in_source_files` once the source rows are re-imported. The return to EQ on 2026-11-03 is a second row,
`status` `observed_unconfirmed` until the 3 November file is checked (see the architecture record, Section 12).

## 7. Application and migration

### 7.1 Application changes

- All `INSERT INTO bars` use named columns. The positional ten-column insert in `app.py` is removed.
- `ingest()` no longer applies the EQ-only filter. Each record goes through the comparison in section 3.2 and writes an
  `ingest_runs` row and `bar_source_evidence` rows.
- `load_context()` no longer defaults the series. Series comes from the bar.
- Replay applies section 5.1's order.

### 7.2 Migration order

Writes are stopped before the backup. Each step runs in an explicit transaction and is verified before the next.

1. **Stop writes and back up** with SQLite's online backup API. Record the backup's SHA-256 and row counts of every table.
2. **Schema version.** Add `schema_version` (current 1; moves to 2 only after all steps pass).
3. **Add columns and tables**: `series`, `isin`, `series_source`, `isin_source`, `run_id` on `bars`; `ingest_runs`,
   `bar_source_evidence`, `ingest_conflicts`, `enrichment_log`, `instruments`, `symbol_aliases`, `series_transitions`.
4. **Backfill with provenance.** Rows whose origin is established as the EQ-only path get `series = 'EQ'` and
   `series_source = 'inferred_from_ingest_filter'`. All other rows keep NULL. No ISIN is written here.
5. **Build and validate the reference tables first.** Populate `instruments` and `symbol_aliases` from effective-dated NSE
   references. Validate each mapping (`verified` status) before it can be used. This precedes any re-import or enrichment.
6. **Re-import the selected 100 instruments** (all series, full available history) through section 3.2. Every record writes
   `bar_source_evidence`. Inserts, corroborations, conflicts and silent fields are counted per run.
7. **Enrich.** Apply section 3.3 to existing rows whose `isin` is NULL, where the verified mapping applies. Log each enrichment.
8. **Derive `series_transitions`** from the reconciled bars (section 6.2). Review each row.
9. **Integrity and reconciliation.** `PRAGMA integrity_check` returns `ok`. Row counts per unselected symbol match the backup.
   Per selected instrument: session counts, series sequence, transitions, missing sessions against the calendar. Conflicts
   are listed, not resolved. Coverage audit re-run.
10. **Retire the old assumption** (the EQ-only filter in `ingest()`) only after steps 1 to 9 pass, with the parser change.

Rollback: restore the backup from step 1 and reset `schema_version`. No column or row is dropped.

## 8. Calibration treatment (proposed for protocol v2)

Owner answer 1, adopted:

- A candidate closed as `SERIES_TRANSITION` is a terminal status with **no confirmed or failed label**. It is excluded from the
  resolved-outcome numerator and denominator, and from the minimum validation sample count (protocol v2, section 10 criterion 1).
- These candidates are kept in the audit data. Their number and percentage of all candidates are reported separately as
  transition-censored.
- **Baseline censoring.** A baseline observation whose 10-usable-session forward window crosses a series transition for its ISIN
  is censored, exactly as a candidate would be. The candidate group and the baseline group are then subject to the same
  forward-horizon rule.

Owner answer 2, adopted: the reset follows each metric's existing window (section 4), not a blanket 20 sessions.

## 9. Field mapping (sec_bhavdata_full)

| Bar field | Source column | Note |
|---|---|---|
| symbol | SYMBOL | |
| series | SERIES | Preserved as supplied, not restricted to EQ |
| date | DATE1 | DD-MMM-YYYY, for example 14-Aug-2026 |
| prev_close | PREV_CLOSE | |
| open | OPEN_PRICE | |
| high | HIGH_PRICE | |
| low | LOW_PRICE | |
| close | CLOSE_PRICE | Not LAST_PRICE or AVG_PRICE |
| volume | TTL_TRD_QNTY | |
| deliv_qty | DELIV_QTY | Raw; stored for every series |
| deliv_pct | DELIV_PER | Raw; stored for every series |
| isin | none in file | From an effective-dated reference (section 3.3). `isin_source` records it. |

## 10. Delivery policy (versioned, amended 16 December 2026 after the DIACABS source check)

| Series | Instrument class | Delivery policy | Baseline group |
|---|---|---|---|
| EQ | ordinary_equity | `meaningful`, subject to the daily integrity check below | `EQ` |
| BE, BZ | ordinary_equity | `not_reported`: the source publishes the placeholder `-` in DELIV_QTY and DELIV_PER | none |
| IV | invit_unit | `separate_baseline` | `IV` |
| other or NULL | any | `unverified` | none |

**Source evidence for BE/BZ.** All 15,236 BE rows and all 1,956 BZ rows store `-` in both delivery fields. The source does not
report delivery for these series. The earlier label `not_comparable` is replaced by `not_reported`.

**Storage.** `not_reported` and placeholder values are stored as NULL with `delivery_status = 'source_placeholder'`. The raw
token is kept in `bar_source_evidence`. A placeholder is never converted to zero.

**Daily delivery integrity check (new).** At ingestion, for each file, recompute `DELIV_QTY / TTL_TRD_QNTY × 100` for numeric
rows and compare with `DELIV_PER`. A file whose disagreement rate exceeds a threshold fixed before implementation is flagged
at file level. Its delivery values carry `delivery_status = 'internally_inconsistent'` and are withheld from every delivery
baseline. In the supplied source, 11 September 2026 is the only file that fails this check. About 95% of its EQ rows disagree
by more than 0.5 percentage point. 98 of the 100 selected names are affected on that date.

Raw delivery fields are stored for every series and never deleted or converted to zero. The policy governs interpretation.

## 11. Owner decisions and pending inputs

Recorded: PGINVIT as `invit_unit`, IV, separate baseline group, descriptive; re-import of the 100 selected instruments; the field
mapping in section 9; transition-censoring in calibration (section 8); metric-specific reset (section 4).

Amended after the DIACABS source check (`DIACABS_SOURCE_CHECK_FINDINGS.md`): BE/BZ delivery is `not_reported` rather than
`not_comparable` (section 10).

Closed by the source check:
1. **DIACABS source rows.** Supplied as `DIACABS_source_check.zip`: 64 original daily files, complete for 3 August to 3 November 2026.
   The delivery checks are recorded in the findings file.
2. **The 3 November 2026 file.** Shows DIACABS as EQ. The return to EQ is confirmed from source.

Still open: the settlement meaning of BE/BZ delivery is not established by the source; the 11 September 2026 delivery values need an
NSE original or independent reference before any delivery baseline uses that date.

## 12. Regression tests

Each test fails against the current code before implementation and passes after.

| # | Test | Required behaviour |
|---|---|---|
| 1 | Series preserved | EQ, BE, IV bars on one day stored with their own series |
| 2 | Enrichment fills NULL | Existing ISIN NULL + verified reference: ISIN set, `isin_source` set, one `enrichment_log` row |
| 3 | Enrichment never overwrites | Existing established ISIN + different reference: value unchanged, conflict recorded |
| 4 | Enrichment needs verified reference | Unverified or ambiguous mapping: no enrichment, evidence row written |
| 5 | Re-import NULL-vs-value is not a conflict | Existing NULL ISIN, source with ISIN: enrichment path, not `ingest_conflicts` |
| 6 | Re-import conflict | Existing value differs from source value: conflict recorded, existing row unchanged |
| 7 | Re-import corroboration | Identical values: `bar_source_evidence` row with `corroborated`; no write |
| 8 | Row-level evidence | Two files supplying one `(symbol, date)` both appear in `bar_source_evidence` with their own row hashes |
| 9 | Series provenance upgrade | `inferred_from_ingest_filter` upgraded to `source_file` on matching `SERIES = EQ`; value unchanged; logged |
| 10 | Delivery policy | EQ `meaningful`; BE/BZ `not_comparable`; IV `separate_baseline`; NULL or unknown `unverified`. No default to EQ |
| 11 | Daily baseline across transition | Pre-transition sessions excluded; ratio withheld when fewer than 20 post-transition clean sessions exist |
| 12 | Weekly transition week | A week containing the transition session is labelled `mixed_series_week`, its ratios withheld, and it is excluded from the 20-week baseline |
| 13 | Weekly candle with midweek transition | Candle computed from both sides; close location and range shown descriptively; not used as baseline |
| 14 | Percentile across transition | 250-session percentile never mixes series; withheld when post-transition coverage is insufficient |
| 15 | Beta across transition | Only post-transition pairs; minimum 20 and maximum 60 valid pairs preserved |
| 16 | Transition session excluded | The transition session is not an ordinary baseline observation for any metric |
| 17 | Transition-day bar unusable | Transition session with `_usable(d)` false: candidate still closed as `SERIES_TRANSITION`; no price-action evaluation on that day |
| 18 | Crossing candidate, not only preceding | A candidate opened several sessions before the transition and still active is closed as `SERIES_TRANSITION` |
| 19 | Transition precedence | With a usable transition-day bar showing a breakout, transition closure takes precedence and no confirmation is recorded |
| 20 | Confirmed level not closed | A confirmed level survives a transition; its later events are recorded with series |
| 21 | `series_transitions` derivation | An EQ-to-BE change derives one row with correct `transition_session`, `last_session_before`, `derivation`; a NULL series between two known series is flagged, not guessed |
| 22 | Transition without ISIN | Series change on a symbol with NULL ISIN produces no row and is reported `series_transition_unresolved_no_isin` |
| 23 | Calibration censoring | A `SERIES_TRANSITION` candidate is excluded from resolved outcomes and the minimum sample count, and reported as transition-censored |
| 24 | Baseline censoring | A baseline observation whose forward window crosses a transition is censored |
| 25 | Upgraded database | A version-1 database migrates to version 2 and named-column inserts succeed on the upgraded copy |
| 26 | Migration counts | Per-symbol counts for unselected symbols unchanged; backfilled rows carry provenance |
| 27 | Idempotence | Running the migration twice changes nothing on the second run |
| 28 | Alias | TATAMOTORS and TMPV rows with one ISIN resolve to one instrument; their histories are not joined |
| 29 | Instrument class | PGINVIT resolves to `invit_unit`, never `ordinary_equity` |
| 30 | Ingestion path | `ingest()` admits EQ, BE and IV rows and writes `ingest_runs` and `bar_source_evidence` |
| 31 | Integrity failure | Migration rolls back when `integrity_check` is not `ok` |

## 13. Sequence

1. Review revision 3. Settle the pending inputs in section 11 (DIACABS rows and the 3 November file).
2. Freeze the design.
3. Inspect the supplied source headers and delivery samples.
4. Write the tests in section 12 and confirm they fail against the current code.
5. Implement schema, comparison, enrichment, evidence, parser, `load_bars()`, per-metric rules and replay order.
6. Dry-run the migration on a backup-API copy of `vsa.db`.
7. Review conflicts; verify counts, coverage, transitions and checksums.
8. Migrate the real database only after the dry run reconciles.
9. Re-run the coverage audit before any Calibration v2 rebuild.

Calibration v2 and the database stay unchanged until step 8 is reconciled.

## 14. Tests added after the source check

| # | Test | Required behaviour |
|---|---|---|
| 32 | Delivery placeholder | A `-` in DELIV_QTY or DELIV_PER is stored as NULL with `delivery_status = 'source_placeholder'`, never as zero, and the raw token is kept in `bar_source_evidence` |
| 33 | Daily delivery integrity | A file whose recomputed delivery ratio disagrees with DELIV_PER beyond the threshold is marked `internally_inconsistent`, and its delivery values are excluded from every baseline; a clean file is unaffected |

## 15. Delivery integrity contract (revision 3.2)

This section specifies the daily delivery integrity check that section 10 introduced. Two thresholds are fixed here, both proposed
before implementation, and both to be confirmed by the owner before freeze.

### 15.1 Eligible rows

A row enters the check only if all of these hold:

- `SERIES` is in the set of series with a numeric delivery field in the file. BE and BZ are excluded by their placeholder, not by
  name. A row whose delivery fields are the placeholder is classed `not_reported`, not compared.
- `TTL_TRD_QNTY` is numeric and strictly positive.
- `DELIV_QTY` and `DELIV_PER` are numeric. `DELIV_QTY` is non-negative and no greater than `TTL_TRD_QNTY`. `DELIV_PER` is in [0, 100].
- The `(SYMBOL, SERIES)` key appears once in the file. A duplicated key excludes every row with that key and marks the file
  `duplicate_key`.

Rows outside these rules are classed `not_comparable_row`, with the reason recorded. They are neither clean nor failed.

### 15.2 Two thresholds

**Row threshold (per-row disagreement).** A comparable row disagrees if
|DELIV_PER − DELIV_QTY / TTL_TRD_QNTY × 100| > **0.5 percentage points**. The source supplies `DELIV_PER` to two decimals, so a
consistent row differs by at most about 0.005 pp of rounding. The 63 files that passed the source check had no EQ rows above 0.5 pp
(section 4 of the findings). The row threshold is therefore supported by the sample but is not calibrated against other markets or
periods.

**File threshold (disagreement rate).** A file is `internally_inconsistent` if the share of its comparable rows that disagree is
**above 1%**. The sample is consistent with this: the 11 September file disagrees on about 95% of rows, and the clean files on none. The
1% value is a proposal. Its sensitivity to other files should be checked when more files are available.

### 15.3 Minimum sample

A file needs at least **500 comparable rows** to receive a verified status. The market files in the sample have about 2,600 EQ rows, so
this is well within normal range. A file below the minimum is `unverified_insufficient_sample`. It is **never** treated as clean because
it had few failures.

### 15.4 File status

| File status | Condition | Effect on delivery |
|---|---|---|
| `verified` | Sample meets the minimum, and disagreement rate is at or below 1% | Delivery usable subject to the row rule |
| `internally_inconsistent` | Disagreement rate above 1% | Withheld for every row in the file (section 15.6) |
| `unverified_insufficient_sample` | Fewer than 500 comparable rows | Withheld |
| `duplicate_key` | Any duplicated `(SYMBOL, SERIES)` | Withheld for the affected rows; file unverified |

### 15.5 Individual bad rows in a verified file

A file can pass the file threshold while still containing rows that disagree. Each such row is **withheld individually** even when the file
is `verified`. The row is classed `row_mismatch`, its delivery-derived fields are withheld, and its raw values are kept in
`bar_source_evidence`. This prevents an isolated bad value from entering a baseline because the file as a whole passed.

### 15.6 Scope of withholding

For a file that is `internally_inconsistent`, or for any row that is `row_mismatch`:

- **Retained as evidence:** `DELIV_QTY`, `DELIV_PER` and `TTL_TRD_QNTY` as supplied, in `bar_source_evidence`.
- **Withheld from use:** both delivery-derived measures, namely the delivery percentage and the delivery quantity ratio, and every
  delivery percentile or baseline statistic that uses them.
- **Still usable:** price (open, high, low, close), volume and range, unless a separate check withholds them. The 11 September
  finding does not show a price or volume problem.

Consequences by output:

| Output | Treatment |
|---|---|
| Daily result for the affected session | Delivery-derived fields shown as withheld, with the reason. Price and volume results remain. |
| Weekly aggregate containing the affected session | Delivery-derived weekly fields withheld. Weekly price and volume aggregates remain, with a flag. |
| Subsequent delivery baselines (20-session ratio, 250-session percentile) | Any window containing the affected session is **withheld, not silently shortened.** Shortening would change the window length without saying so. |
| Volume and range baselines | Unaffected. |

### 15.7 Corrections and replay

A reconciled replacement is never written over the original. The procedure is:

1. **Record the correction** in a `source_corrections` table: `correction_id`, `original_run_id`, `original_file_sha256`, `replacement_file_name`,
   `replacement_sha256`, `reconciliation_reference` (the NSE original or independent reference used), `status`
   (`proposed`, `approved`, `rejected`, `superseded`), `approved_by`, `approved_at`.
2. **Ingest the replacement as a new run** with its own `run_id`. It goes through the same integrity check. A replacement that itself
   fails is not approved.
3. **Approve explicitly.** Only an `approved` correction changes which evidence is active. Approval is an owner action, recorded.
4. **Keep the original.** Original `bar_source_evidence` rows are retained with their hashes. The replacement's evidence is added beside
   them. The active evidence for each affected bar points to the approved run.
5. **Recompute affected outputs** by replay under the approved evidence, recording a new data version. Earlier outputs remain stored
   against their original data version, so the earlier result is traceable and not erased.
6. A correction that is later superseded keeps its `superseded` status and its evidence. Nothing is deleted.

### 15.8 What this contract does not establish

- It does not establish which field is correct for 11 September 2026. That needs the NSE original or an independent reference.
- The placeholder evidence supports `not_reported` for the 64 files supplied. It does not prove that every NSE file, date or product
  always omits delivery for BE or BZ. The policy should be re-verified whenever a new source period is ingested.
- The circular-based `confirmed` status for series transitions is separate from the observed transitions in the supplied files.

### 15.9 Tests added in revision 3.2

| # | Test | Required behaviour |
|---|---|---|
| 34 | Two thresholds distinct | A row at 0.4 pp is not a disagreement; a row at 0.6 pp is. A file at 1% disagreement is verified; at 1.1% it is inconsistent |
| 35 | Insufficient sample | A file with 499 comparable rows is `unverified_insufficient_sample`, never clean, even with zero disagreements |
| 36 | Duplicate key | A duplicated `(SYMBOL, SERIES)` excludes those rows and marks the file `duplicate_key` |
| 37 | Isolated bad row | In a verified file, one row at 2 pp is `row_mismatch`, withheld individually; the other rows remain usable |
| 38 | Withholding scope | On an inconsistent day, price and volume results remain; delivery fields are withheld; a 20-session delivery baseline containing that day is withheld, not shortened; volume baseline unaffected |
| 39 | Correction keeps evidence | An approved replacement adds evidence and leaves the original `bar_source_evidence` rows intact with their hashes |
| 40 | Unapproved replacement inactive | A proposed or failing replacement changes no active evidence and no output |
| 41 | Replay under correction | Recomputed outputs carry a new data version; earlier outputs remain stored against the original version |

### 15.10 Still open before freeze

- The 1% file threshold and the 500-row minimum are proposals. The owner should confirm them, or set others, before implementation.
- Series transitions with an unknown interval, open identity or series conflicts, and the migration failure and recovery contract remain
  open, as recorded in revision 3.1.

## 16. Clarifications before freeze (revision 3.3)

Section 16 overrides section 15 where they differ. The thresholds are provisional operating values (section 16.0), not empirically
calibrated.

### 16.0 Status of the thresholds

- **1% file disagreement rate:** an initial alert boundary for whole-market daily files. It separates the 11 September 2026 file from the
  other 63 files examined. How often a rate near 1% occurs, and whether it signals a file-wide fault, is unknown.
- **500 comparable rows:** adequate for the whole-market files reviewed (about 2,600 comparable EQ rows). A smaller extract stays
  unverified. A different product or a filtered file needs its own validation approach, defined before it is ingested.
- **0.5 pp row threshold:** a conservative mismatch alert. Rounding to two decimals explains about 0.005 pp, so differences between that and
  0.5 pp are not evidence of correctness. The audit records the actual difference for every comparable row (section 16.6), so the threshold
  can be revisited without re-ingesting.

### 16.1 Duplicate keys

A file containing any duplicated `(SYMBOL, SERIES)` key is `duplicate_key`. **All delivery rows in that file are withheld**, not only the
duplicated rows, until the duplicate is resolved. The reason: a duplicate indicates the file is not a reliable one-row-per-instrument
extract, so none of its delivery values can be attributed with confidence. This is consistent with the insufficient-sample rule.

### 16.2 Status precedence

A file can have several conditions at once. The file records **every applicable reason**, and eligibility is the most restrictive outcome:

| Condition | Reason recorded | Eligibility |
|---|---|---|
| Duplicate key | `duplicate_key` | Withheld (all delivery rows) |
| Fewer than 500 comparable rows | `insufficient_sample` | Withheld (all delivery rows) |
| More than 1% of comparable rows disagree | `rate_above_threshold` | Withheld (all delivery rows) |
| Individual row disagrees, file otherwise passes | `row_mismatch` | Withheld for that row only |

The disagreement rate is always computed and reported with its sample size. The 1% alert is evaluated only when the minimum sample is met.
Where the sample is too small, the rate is reported but labelled not evaluable. It does not determine the status. A file below 500 rows
therefore cannot be `verified`, even if its rate is zero.

### 16.3 Field-level handling

Each delivery field is classified separately, for each row:

| Field state | Examples | Row treatment |
|---|---|---|
| `numeric` | `12.5`, `1,234` | Usable for comparison |
| `placeholder` | `-` | Not comparable. Stored as NULL. Token kept. |
| `invalid` | unparseable text, non-finite value | Not comparable. Raw token and reason kept. |
| `negative` | `DELIV_QTY < 0`, `DELIV_PER < 0` | Not comparable. Raw value and reason kept. |
| `out_of_range` | `DELIV_PER > 100` | Not comparable. Raw value and reason kept. |
| `exceeds_volume` | `DELIV_QTY > TTL_TRD_QNTY` | Not comparable. Raw values and reason kept. |

A row enters the consistency check only when **both** delivery fields are `numeric` and the row meets the rules in section 15.1.

**Single placeholder.** If one delivery field is `placeholder` and the other is `numeric`, the row is `partial_placeholder`. The numeric
field is stored as evidence but is **not** used for any delivery-derived measure, because the pair cannot be checked. Test 32 is amended
accordingly: a placeholder in either field stores that field as NULL. The other field's raw value is kept in evidence and is not used.

Only when both fields are placeholders is the row `not_reported`.

### 16.4 Two kinds of delivery unavailability

Two different situations must not share a reason code:

| Kind | Cause | Rule | Reason code |
|---|---|---|---|
| Ordinary unavailability | Source reports no delivery (`not_reported`), or a row is not comparable because of its own field values | The existing coverage rules apply: at least 16 of the 20 baseline sessions carry delivery for a daily ratio, and at least 80% for the 250-session percentile | `delivery_baseline_insufficient` or `delivery_250_insufficient` |
| Integrity withholding | The session's file is `internally_inconsistent`, `duplicate_key` or `insufficient_sample`, or the row is `row_mismatch` | Any delivery window containing an affected session is withheld. This is a provenance exclusion, not a coverage count. | `delivery_integrity_withheld` |

Integrity withholding does not change the coverage rule for ordinary unavailability. An ordinary gap is not treated as an integrity failure, and
an integrity failure is not counted as an ordinary gap.

### 16.5 Atomic correction handoff

A correction moves through these states. Each step is recorded:

1. **Proposed.** The replacement file is ingested as a new run, with its own integrity check and its own `bar_source_evidence`. Nothing active changes.
2. **Reconciled.** A reference independent of the two files is recorded in `reconciliation_reference`: the NSE original or an independent
   source. Agreement between the two fields **within one file is not sufficient** to approve a correction. A replacement that is internally
   consistent but has no independent reference stays `proposed`.
3. **Approved.** The owner approves. Approval is recorded with `approved_by` and `approved_at`.
4. **Activated, in one transaction.** The following happen together, or none happens:
   - the active run for each affected `(symbol, date)` is set to the approved run;
   - `delivery_status` is recomputed for those rows;
   - for each field where the replacement differs from the existing value, an `ingest_conflicts` row is written with status
     `resolved_replace`, referencing the correction. A difference that is not resolved this way blocks the activation;
   - outputs are recomputed under a **new data version**, which is written but not yet made active;
   - when the recomputation completes, the data version pointer moves to the new version.

   The pointer move is the last step. Until it happens, the previous data version remains active, so readers never see a mixed state.
5. **Superseded.** The prior data version is marked `superseded` and kept. Nothing is deleted.

**Which fields change.** A delivery correction changes only the delivery fields and their derived measures. Price or volume fields change
only under a separately approved correction for those fields. A delivery correction does not imply a price correction.

### 16.6 Recorded difference

For every comparable row, `bar_source_evidence` (or a `delivery_check` table linked to it) stores:

- the recomputed delivery percentage, `DELIV_QTY / TTL_TRD_QNTY × 100`, at full precision;
- the stored `DELIV_PER`;
- the signed difference and its absolute value, in percentage points.

This keeps the evidence needed to revisit the 0.5 pp row threshold, or the 1% file threshold, without re-ingesting the files.

### 16.7 Tests added in revision 3.3

| # | Test | Required behaviour |
|---|---|---|
| 32 (amended) | Partial placeholder | A placeholder in one delivery field is stored as NULL; the other field is kept as evidence and not used; the row is `partial_placeholder`, not `not_reported` |
| 42 | Duplicate withholds the whole file | A duplicated key withholds every delivery row in the file, not only the duplicated rows |
| 43 | Status precedence | A file with duplicates, 300 comparable rows and a 5% rate records all three reasons, is withheld, and its rate is labelled not evaluable |
| 44 | Invalid and out-of-range fields | A negative value, a value above 100 and a quantity above volume are each classed correctly, excluded from the check, and their raw values kept |
| 45 | Two kinds of unavailability | Ordinary unavailability produces `delivery_baseline_insufficient` under the 16-of-20 rule; an integrity withholding produces `delivery_integrity_withheld`, not a coverage count |
| 46 | Atomic activation | If one conflict is unresolved, activation fails and the previous data version remains active; no bar changes |
| 47 | Correction requires independent reference | An internally consistent replacement with no `reconciliation_reference` stays `proposed` and changes nothing active |
| 48 | Recorded difference | Every comparable row's signed and absolute difference is stored at full precision |

### 16.8 Still open before freeze

- Transitions with an unknown interval (revision 3.1).
- Open identity or series conflicts, and what they block (revision 3.1).
- The migration failure and recovery contract (revision 3.1).
- Confirmation by the owner of the provisional values in section 16.0.

## 17. Clarifications before freeze (revision 3.4)

Section 17 overrides sections 15 and 16 where they differ.

### 17.1 Rate alert versus sample size (corrects section 16.2 and test 43)

The 1% alert is evaluated only when a file has at least 500 comparable rows. Below that, the rate is **reported but not evaluated**.

A file's reasons are therefore recorded as follows:

- Below 500 comparable rows: record `insufficient_sample` and `rate_not_evaluable`. The observed rate is stored for information. `rate_above_threshold` is **not** recorded, because the alert was not evaluated.
- At or above 500 comparable rows: record `rate_above_threshold` if the rate exceeds 1%, and record no rate reason otherwise.
- Duplicate keys: record `duplicate_key` regardless of sample size, as section 16.1 requires.

Corrected test 43: a file with 300 comparable rows and an observed 5% rate records `insufficient_sample` and `rate_not_evaluable`, stores the observed 5% for information, and does **not** record `rate_above_threshold`. The file is withheld. The same file with 600 rows at 5% records `rate_above_threshold` and is withheld.

### 17.2 Zero comparable rows

A file with zero comparable rows has no defined disagreement rate. The rule:

- `disagreement_rate` is stored as **NULL**, with `comparable_rows = 0` and the reason `no_comparable_rows`.
- The file is withheld as insufficient. This applies regardless of how many rows were not comparable, and regardless of the rate threshold.
- A zero rate is never inferred from an empty sample.

### 17.3 Field-level activation for delivery-only corrections (refines section 16.5)

Every bar's analytical data is grouped into **field groups**, each with its own active source version:

| Field group | Fields | Active source version |
|---|---|---|
| Price | open, high, low, close, prev_close | `price_active_run_id` |
| Volume | traded quantity | `volume_active_run_id` |
| Delivery | deliv_qty, deliv_pct, delivery_status | `delivery_active_run_id` |
| Identity and series | series, isin | `identity_active_run_id` |

A correction names the field groups it changes. Activation changes **only** the active run for those groups. The others keep their current
pointer.

A **delivery-only** correction sets `delivery_active_run_id` and nothing else. Price and volume continue to resolve to their existing runs, even
when the replacement file's price or volume values differ from the original. Such a difference is recorded as evidence and is **not** activated.
A difference in a non-delivery field requires a separate correction for that group, with its own reconciliation and approval.

Recomputed outputs under a delivery-only correction use the unchanged price and volume runs, so they cannot silently switch the price source.

### 17.4 Coexisting reasons: integrity and ordinary coverage (refines sections 16.4 and 16.5)

An integrity-withheld session and an ordinary coverage shortfall can occur in the same window. The rule:

- If **any** session in the window is integrity-withheld, record `delivery_integrity_withheld`. This applies even when the ordinary delivery coverage also falls below 16 of 20.
- If the ordinary coverage also falls below the threshold, **also** record `delivery_baseline_insufficient` (or `delivery_250_insufficient`).
- Both reasons are retained for audit. Neither hides the other.

The output shows the integrity reason first, because it is the reason that governs the withholding.

### 17.5 Post-transition window and delivery coverage (refines section 4 and section 16.4)

Two requirements apply together and are independent:

1. **Time window.** The window must contain the required number of **eligible post-transition sessions**: 20 clean sessions for a daily ratio, as section 4 states. A window that reaches back across the transition does not satisfy it.
2. **Delivery availability within that window.** Of those eligible post-transition sessions, the ordinary delivery coverage rule applies: at least 16 of 20 carry delivery for the daily ratio, and at least 80% for the 250-session percentile.

A daily ratio is published only when **both** hold. Failing either withholds it, with the reason for the failing requirement recorded. The two reasons are:

- `post_transition_window_insufficient` for requirement 1;
- `delivery_baseline_insufficient` for requirement 2.

Both can be recorded together.

### 17.6 Correction workflow: staging and evidence retention

The sequence is:

1. The replacement is ingested as a new run with its own integrity check and evidence. It is **staged**: stored, but not referenced by any active pointer.
2. An independent reconciliation reference is recorded. Internal consistency alone is not sufficient.
3. The owner approves. Approval changes no pointer.
4. Activation sets only the pointers for the field groups named in the correction (section 17.3), together with the new data version, in one transaction.
5. Prior runs, evidence and data versions are retained. Nothing is deleted.

A staged replacement that is never approved leaves every active pointer unchanged.

### 17.7 Tests

Tests 32 to 48 remain as specified in section 16, except as amended below.

| # | Test | Required behaviour |
|---|---|---|
| 43 (corrected) | Rate below sample minimum | 300 comparable rows at 5%: records `insufficient_sample` and `rate_not_evaluable`, stores 5% for information, does **not** record `rate_above_threshold`, is withheld. 600 rows at 5%: records `rate_above_threshold`, withheld |
| 49 | Zero comparable rows | Zero comparable rows: `disagreement_rate` is NULL, `comparable_rows = 0`, reason `no_comparable_rows`, withheld; no zero rate is inferred |
| 50 | Delivery-only activation | A delivery-only correction sets `delivery_active_run_id` only; `price_active_run_id` and `volume_active_run_id` are unchanged |
| 51 | Delivery-only replacement with differing price fields | A replacement whose delivery fields are correct but whose OHLC values differ from the original: the difference is stored as evidence; the active price fields for every bar are unchanged; recomputed price-based outputs are identical to the pre-correction outputs |
| 52 | Coexisting integrity and coverage reasons | A window with one integrity-withheld session and ordinary coverage below 16 of 20 records both `delivery_integrity_withheld` and `delivery_baseline_insufficient`, with the integrity reason listed first |
| 53 | Window and coverage both required | A daily ratio with 20 eligible post-transition sessions and 15 delivery-bearing sessions is withheld with `delivery_baseline_insufficient`; a ratio with 16 delivery-bearing sessions but only 18 eligible post-transition sessions is withheld with `post_transition_window_insufficient` |
| 54 | Staged replacement inert | A staged, unapproved replacement changes no active pointer and no output |

### 17.8 Still open before freeze

- Transitions with an unknown interval (revision 3.1).
- Open identity or series conflicts, and what they block (revision 3.1).
- The migration failure and recovery contract (revision 3.1).
- The owner's confirmation of the provisional values in section 16.0.

## 18. Clarifications before freeze (revision 3.5)

Section 18 overrides earlier sections where they differ.

### 18.1 Activation cross-check against the active volume

A delivery-only correction is evaluated against the **active** traded quantity for each bar, not only the replacement's own volume.
For every bar the correction would change, the activation check computes:

- `active_volume` = the traded quantity resolved through the currently active volume pointer for that `(symbol, date)`;
- `replacement_volume` = the traded quantity in the replacement file;
- `implied_delivery_pct` = `replacement DELIV_QTY ÷ active_volume × 100`;
- the difference between `implied_delivery_pct` and the replacement's stored `DELIV_PER`.

The activation rules are:

1. **Volume equal.** If `replacement_volume = active_volume`, the replacement's own consistency check (section 15) already covers the bar. Activation may proceed for it.
2. **Volume differs.** If `replacement_volume ≠ active_volume`, the delivery-only correction is **blocked for that bar**. The volume difference is a conflict in its own right. Resolving it requires a separate, reconciled volume correction (section 17.3). A delivery-only correction cannot resolve a volume difference.
3. **Incompatible delivery against active volume.** Even if volumes match, a bar whose `implied_delivery_pct` disagrees with the replacement's `DELIV_PER` beyond the row threshold, or whose `replacement DELIV_QTY` exceeds `active_volume`, is blocked for activation.

Any blocked bar blocks the whole correction in this sense: the correction is not activated for the affected field group until every affected bar is
resolved, or the correction is withdrawn and restaged. Partial activation is not allowed, because it would leave delivery values from two volume
bases in one data version.

Each cross-check result is stored per bar, with its values and its reason, whether the bar passes or blocks.

### 18.2 Ordinary coverage counted alongside integrity withholding

Let, for a window of N sessions (N = 20 for a daily ratio, N = 250 for the percentile):

- `k` = the number of sessions in the window that are integrity-withheld (`delivery_integrity_withheld`);
- `usable` = the number of sessions in the window with usable delivery, counting only sessions that are not integrity-withheld;
- `ordinary_population` = N − k, the sessions that are subject to the ordinary rule at all.

The ordinary coverage requirement is 80% of `ordinary_population`, which equals the existing 16-of-20 and 80%-of-250 rules when k = 0.

- `required_usable` = ceil(0.8 × ordinary_population).
- The reason `delivery_baseline_insufficient` (or `delivery_250_insufficient`) is recorded if `usable < required_usable`.
- The reason `delivery_integrity_withheld` is recorded if `k ≥ 1`.

An integrity-withheld session is excluded from both `usable` and `ordinary_population`, so it is never counted as an ordinary gap. The output records
`N`, `k`, `usable`, `ordinary_population` and `required_usable`, so either reason can be reproduced from the stored counts.

This is a provisional counting rule. It keeps the ordinary threshold proportionate to the sessions it actually governs. The owner should confirm it
before freeze.

### 18.3 Data versions retain their pointers

Each data version is an immutable record with:

- `data_version_id`;
- the four field-group pointers it used: `price_active_run_id`, `volume_active_run_id`, `delivery_active_run_id`, `identity_active_run_id`;
- the rules version and the evidence set hash it was computed under;
- its status (`active`, `superseded`);
- a link to the correction, if any, that produced it.

Pointers and evidence are never modified inside a version. A correction creates a new version that records its own pointers. Because the pointers are
copied rather than referenced live, a historical result can always resolve the exact price, volume, delivery and identity sources it used, even after
later corrections.

Historical results store their `data_version_id`. They resolve sources from that version, not from the current active pointers.

### 18.4 Tests added in revision 3.5

| # | Test | Required behaviour |
|---|---|---|
| 55 | Internally consistent, inconsistent against active volume | A replacement whose DELIV_PER agrees with its own volume, but whose DELIV_QTY ÷ active volume disagrees with DELIV_PER beyond the row threshold, is blocked for activation; no pointer moves |
| 56 | Differing volume blocks delivery-only activation | A replacement whose traded quantity differs from the active volume is blocked for that bar, even when its own delivery check passes; a volume correction is required |
| 57 | Partial activation refused | When one bar in the correction is blocked, no bar is activated and no pointer moves; the correction stays staged |
| 58 | Coverage counting with integrity sessions | A window of 20 with k = 2 integrity sessions and 13 usable sessions records `delivery_integrity_withheld` and `delivery_baseline_insufficient`, with ordinary_population 18 and required_usable 15 (ceil(0.8 × 18)); the same counts reproduce both reasons |
| 59 | Pointer retention | A result computed under data version v1 still resolves its original price, volume, delivery and identity runs after a delivery-only correction creates v2 |
| 60 | Pointers immutable within a version | No pointer or evidence row of a data version changes after the version is created |

### 18.5 Still open before freeze

- Transitions with an unknown interval (revision 3.1).
- Open identity or series conflicts, and what they block (revision 3.1).
- The migration failure and recovery contract (revision 3.1).
- The owner's confirmation of the provisional values in section 16.0 and of the provisional counting rule in section 18.2.

## 19. Clarifications before freeze (revision 3.6)

Section 19 overrides earlier sections where they differ.

### 19.1 Per-bar version manifest (refines section 18.3)

A data version does not hold four global pointers. It holds an **immutable manifest with one row per relevant `(symbol, date)`**:

| Column | Meaning |
|---|---|
| `data_version_id` | The version the manifest belongs to |
| `symbol`, `date` | The bar |
| `price_run_id` | Source run for price fields |
| `volume_run_id` | Source run for traded quantity |
| `delivery_run_id` | Source run for delivery fields (may be NULL where delivery is not reported; see section 16.3) |
| `identity_run_id` | Source run for series and ISIN |
| `volume_evidence_hash` | Hash of the volume evidence used, for the activation check in section 19.2 |
| `manifest_row_hash` | Hash of this row, so tampering is detectable |

Rules:

- A manifest is written once, when its data version is created. It is never updated.
- The manifest for a data version contains every `(symbol, date)` that the version's results depend on. A result that spans many bars resolves each bar's
  sources from its manifest rows.
- A data version also stores `manifest_hash`, a hash over all its manifest rows in a fixed order. A result stores `data_version_id`, and a verifier can
  recompute `manifest_hash` to confirm the manifest is unchanged.
- A correction that changes one bar's delivery source creates a new version whose manifest copies all unchanged bars and records the new run only for the
  affected bars. Unchanged bars keep their original run IDs, so the copy is a reference, not a re-ingestion.

Test 59 uses several bars with different source runs. Bars A and B take price from run 1, bar C takes price from run 2, and the delivery correction changes
only bar B. A result computed under version v1 must resolve A, B and C to their v1 runs after v2 is created. A result computed under v2 must resolve B to the
corrected run and A and C to their original runs.

### 19.2 Unavailable active volume blocks activation

The activation cross-check (section 18.1) requires a valid `active_volume`. The implied percentage cannot be computed safely otherwise. A bar whose active
volume is any of the following is **blocked**, with a recorded reason:

| Condition | Reason code |
|---|---|
| Missing (no active volume row) | `active_volume_missing` |
| Non-numeric or unparseable | `active_volume_invalid` |
| Not finite (NaN or infinite) | `active_volume_nonfinite` |
| Zero | `active_volume_zero` |
| Negative | `active_volume_invalid` |

A blocked bar blocks the whole correction (section 19.4). The reason is recorded per bar, and the correction stays staged until the volume source is resolved.

**Version check at activation.** At the cross-check, the active volume is read together with its `volume_evidence_hash`, and that hash is stored in the check
result. The activation transaction re-reads the active volume pointer and its hash for every bar in the correction, inside the same transaction that moves
the pointers. If any hash differs from the stored one, activation aborts, nothing changes, and the cross-check must be run again. This stops a volume
correction landing between the check and the activation from invalidating the check.

### 19.3 Empty ordinary population (refines section 18.2)

When every session in a window is integrity-withheld (k = N):

- `ordinary_population` = 0 and `required_usable` = 0.
- The ordinary-coverage result is recorded as **`not_applicable`**. It is not a pass, and it is not a 0-of-0 success.
- The reason `delivery_baseline_insufficient` is **not** recorded, because no ordinary requirement applies.
- The delivery result is still withheld, with `delivery_integrity_withheld`.

The output records `ordinary_coverage_status` as `evaluated`, `not_applicable` or `not_evaluable` (section 17.1 and 17.2), together with the counts, so a
reader can see that the ordinary rule did not run.

Test 58 remains as written for k = 2. The k = N case is added as test 64 below.

### 19.4 Atomicity: the reason for refusing partial activation

Partial activation is refused because a correction is one reviewed, approved change, and it must be **atomic and reproducible**: either the whole approved
correction becomes a data version, or none of it does. Different bars naturally come from different source runs, and that is expected. The restriction does not
require one run across the window. It requires that the approved correction, with its checks, is applied as a whole.

### 19.5 Tests added in revision 3.6

| # | Test | Required behaviour |
|---|---|---|
| 59 (amended) | Multi-bar, multi-run pointer retention | Bars A and B take price from run 1, bar C from run 2. A correction changes only bar B's delivery. Results under v1 resolve A, B, C to their v1 runs. Results under v2 resolve B to the corrected run and A and C to their originals. No manifest row changes |
| 61 | Missing active volume blocks | A bar with no active volume row blocks activation with `active_volume_missing`; nothing moves |
| 62 | Zero, negative, non-finite active volume block | Each of zero, negative and NaN active volume blocks with its own reason; nothing moves |
| 63 | Volume changed between check and activation | Active volume for one bar changes after the cross-check; the activation transaction detects the changed hash, aborts, moves no pointer, and requires a new check |
| 64 | Empty ordinary population | A window with k = N records `ordinary_coverage_status = not_applicable`, required_usable = 0, no `delivery_baseline_insufficient`, and `delivery_integrity_withheld` |
| 65 | Manifest immutability and hash | Altering any manifest row changes `manifest_hash`, and verification fails for that version |

### 19.6 Still open before freeze

- Transitions with an unknown interval (revision 3.1).
- Open identity or series conflicts, and what they block (revision 3.1).
- The migration failure and recovery contract (revision 3.1).
- The owner's confirmation of the provisional values in section 16.0 and the counting rule in section 18.2.

## 20. Exact evidence references and manifest integrity (revision 3.7)

Section 20 overrides earlier sections where they differ.

### 20.1 Evidence identifier

Every source record examined is stored once in `bar_source_evidence` with a unique `evidence_id`. The key is
`(run_id, source_row_number)`, so two records for the same `(symbol, date)` in one run are distinct rows with distinct IDs. A duplicate-key
file (section 16.1) keeps every record with its own `evidence_id`. The duplicate reason withholds them; it does not merge them.

A run ID plus `(symbol, date)` is **not** sufficient to identify evidence. Every manifest reference is an `evidence_id`.

### 20.2 Manifest fields by field group

Each manifest row points to one evidence record per field group:

| Field group | Reference column | What the reference resolves to |
|---|---|---|
| Price | `price_evidence_id` | The source row supplying OHLC for the bar |
| Volume | `volume_evidence_id` | The source row supplying traded quantity |
| Delivery | `delivery_evidence_id` | The source row supplying delivery fields. Where the source reports `-`, this is the **placeholder evidence row**, which records the token. |
| Identity | `identity_evidence_id` | The source row supplying series and ISIN, or the `enrichment_log` entry that supplied an ISIN, or the reference row used for a series-provenance upgrade |

**NULL is not used as a reference.** A `not_reported` delivery result still has a `delivery_evidence_id`, pointing to the placeholder evidence row.
The reason, the raw token and the source file are therefore traceable from the manifest.

**Enrichment.** An ISIN enriched from a reference (section 3.3 of revision 3) is referenced through its `enrichment_log` entry, which is itself stored
as an evidence record with an `evidence_id`. The enrichment record points to the reference row it used.

**Approved correction.** The replacement's rows have their own `evidence_id`s. A manifest that adopts a corrected field group references the replacement's
`evidence_id`, never the original's. The correction record is referenced from the new data version.

### 20.3 Evidence protection

The evidence table is **append-only**:

- Rows are inserted and never updated or deleted. Database triggers reject `UPDATE` and `DELETE` on it. A correction is a new row, not an edit.
- Each evidence row stores `evidence_content_hash`, the SHA-256 of its canonical content (20.4), computed at insert.
- Each evidence row also stores `prev_evidence_hash`, the content hash of the previous evidence row in `evidence_id` order. This forms a hash chain, so removing or
  reordering a row is detectable even if its own hash is recomputed.

These controls detect later change. They do not prove who wrote the evidence. Authenticity needs write-once or externally signed storage, which is an
owner decision (section 20.7).

### 20.4 Canonical serialization

**Evidence content hash.** The fields, in this fixed order, are serialised as UTF-8 JSON with sorted keys, no insignificant whitespace, and all numbers
written as fixed-precision decimal strings. Missing values are written as `null`. The fields are: `evidence_id`, `run_id`, `source_row_number`, `symbol`,
`date`, `series`, `isin`, `close`, `volume`, `deliv_qty_raw`, `deliv_pct_raw`, `delivery_status`, `source_row_sha256`. The hash is SHA-256 of that string.

**Row hash (manifest row).** The manifest row's fields are serialised the same way: `data_version_id`, `symbol`, `date`, the four `*_evidence_id` values
and the four corresponding `*_evidence_content_hash` values. The hash is SHA-256 of that string.

**Manifest hash.** Manifest rows are ordered by `(symbol, date)` using byte-wise comparison of the UTF-8 strings, then by `data_version_id`. The manifest hash
is SHA-256 over the concatenation of the row hashes in that order, each as lowercase hexadecimal, with no separator. Ordering is therefore independent of
insertion order.

### 20.5 What the manifest hash proves, and how it is verified

The manifest hash is computed over `evidence_content_hash` values, not over bare run IDs. Hashing run IDs alone would not reveal a change to the evidence
they point to. The manifest hash therefore changes whenever any referenced evidence changes.

Verification of a data version recomputes, in order:

1. the `evidence_content_hash` of every referenced evidence row, from its stored fields, and checks that it equals the stored value;
2. the `prev_evidence_hash` chain across the evidence table, at least for the referenced rows and their predecessors;
3. each manifest row hash;
4. the manifest hash, and checks it against the value stored with the data version and the value cited by any result.

Any mismatch fails verification and identifies the first row that differs.

### 20.6 Limits

- The hash chain detects removal, reordering and editing of evidence, under the assumption that the verifier has an uncompromised copy of the latest chain head.
- A result citing a `data_version_id` is only as trustworthy as the stored manifest hash it cites. The manifest hash should be recorded outside the database
  (for example in the ingestion log or a signed record) to resist an attacker who can rewrite the database.
- None of this establishes that a source value is correct. It establishes that the stored value is the one that was ingested and used.

### 20.7 Owner decision needed

Whether to require external signing or write-once storage for the manifest hash and chain head. The design recommends it for any result that is published
or relied on outside the project. It is not required for internal reproducibility.

### 20.8 Tests added in revision 3.7

| # | Test | Required behaviour |
|---|---|---|
| 66 | Duplicates in one run | Two records for the same `(symbol, date)` in one run receive distinct `evidence_id`s; a manifest referencing one resolves to exactly that record |
| 67 | NULL delivery run replaced | A `not_reported` bar's manifest has a `delivery_evidence_id` pointing to the placeholder evidence row, with the raw token; no NULL reference |
| 68 | Enrichment referenced | An ISIN enriched from a reference is referenced through its `enrichment_log` evidence record, which points to the reference row |
| 69 | Tampered evidence detected | Editing any referenced evidence field changes its recomputed `evidence_content_hash`; verification fails and names the row |
| 70 | Deterministic manifest hash | Inserting manifest rows in different orders produces the same manifest hash |
| 71 | Append-only enforcement | An `UPDATE` or `DELETE` on the evidence table is rejected by the database |

### 20.9 Still open before freeze

- Transitions with an unknown interval (revision 3.1).
- Open identity or series conflicts, and what they block (revision 3.1).
- The migration failure and recovery contract (revision 3.1).
- The owner's decisions, all pending: acceptance of the provisional values and counting rule (sections 16.0 and 18.2), which have so far been endorsed
  as review recommendations only, and the external-protection decision in section 21.6. Section 21 overrides section 20 where they differ.

## 21. Corrections to the evidence and manifest contract (revision 3.8)

Section 21 overrides section 20 where they differ.

**Correction to the record.** Revision 3.7 stated that the owner had confirmed the provisional values and counting rule. That was incorrect. They were
endorsed as review recommendations. Their acceptance as owner decisions is pending (section 21.6).

### 21.1 Evidence content covers every protected field

The evidence content hash covers every stored field that any manifest field group uses. The canonical content, with the field list in fixed order, is:

| Field group | Fields in the canonical content |
|---|---|
| Price | `open`, `high`, `low`, `close`, `prev_close` |
| Volume | `ttl_trd_qnty` |
| Delivery | `deliv_qty_raw`, `deliv_pct_raw`, `delivery_status` |
| Series | `series` |
| ISIN | `isin`, `isin_source` |
| Identity | `symbol`, `date`, `run_id`, `source_row_number` |
| Source | `source_row_sha256` (the hash of the original row bytes, see 21.4) |

Any change to any listed field changes `evidence_content_hash`.

### 21.2 Separate series and ISIN references

The single identity reference of revision 3.7 is replaced by two references:

| Column | Points to |
|---|---|
| `series_evidence_id` | The source row supplying `series`, or the placeholder row if the source omits series (not expected for these files, but the contract must cover it) |
| `isin_evidence_id` | The source row supplying `isin`, or the enrichment record if the ISIN was enriched from a reference. If no ISIN is established, this is the evidence row recording the absence, with reason. |

When the ISIN is enriched, the enrichment record is itself an evidence row. It contains:

- `reference_evidence_id`: the effective-dated reference row used;
- `enrichment_decision`: `applied`, `rejected` or `conflict`;
- `decided_by`, `decided_at` and `rule_version`.

So a manifest row can show that the series came from a file row and the ISIN came from a specific reference through a specific decision. Each field keeps its own provenance (revision 3, section 3.6).

### 21.3 External checkpoint

**The initial protection is an external checkpoint**, recorded outside the database. Each checkpoint contains:

- `data_version_id`;
- `manifest_hash` for that version;
- `chain_head_evidence_id` and `chain_head_hash` (21.5);
- a UTC timestamp;
- the checkpoint's own hash, chained to the previous checkpoint.

Checkpoints are written to an append-only file or log outside the database, and a copy is kept in a second location. The project's publishing and operational needs determine where that copy lives. An external checkpoint lets a verifier detect changes against a retained reference. A plain hash does not establish who created the evidence.

**Stronger controls are optional.** Digital signing or write-once storage of the checkpoints can be added later. That decision depends on the project's publishing and operational requirements, and it is recorded as an owner decision (21.6).

### 21.4 Source bytes and decimal normalization

**Source bytes.** For each source file, the SHA-256 of the file's bytes is recorded in `ingest_runs`, and the SHA-256 of each original row's bytes is recorded in `source_row_sha256`. A verifier with the retained file can re-read the row, recompute its bytes' hash, and re-parse the fields. The re-parsed fields must equal the stored fields. This makes the stored values verifiable against the source, not only against themselves.

**Parsing.** Numeric fields are parsed from text with `Decimal`, never with binary floating point. Thousands separators (`,`) and surrounding whitespace are removed first. The header's byte-order mark is removed from the first field name only; it is not applied to any data value.

**Placeholder.** A field whose stripped text is `-` is classed as placeholder, and its canonical value is `null`. The raw token is kept.

**Decimal scale.** Each numeric field is quantised to a fixed scale before serialization:

| Field | Scale | Rounding |
|---|---|---|
| Prices (`open`, `high`, `low`, `close`, `prev_close`) | 2 decimal places | ROUND_HALF_EVEN |
| `ttl_trd_qnty`, `deliv_qty_raw` | 0 decimal places | ROUND_HALF_EVEN |
| `deliv_pct_raw` | 2 decimal places | ROUND_HALF_EVEN |

The two-decimal price scale matches the sample (for example `1,129.80`, `104.45`). It is to be verified on other periods before the contract is relied on
outside the sample.

**Normalization flag.** If quantisation changes the parsed value, a `normalization_applied` flag is stored with the evidence row, along with the original token.
A source value with more precision than its field scale is therefore visible, not silently rounded.

**Canonical number text.** A canonical number is written as the quantised decimal with its fixed scale, no thousands separators, no exponent, and a leading `-` only for negative values.
For example, `1129.80`, `104.45` and `0` are canonical. `1,129.8`, `1.1298E3` and `1129.8` all become `1129.80` after parsing and quantisation.

### 21.5 Canonical serialization

- **Encoding.** UTF-8, no byte-order mark. Strings are Unicode NFC-normalised. Symbols and series are ASCII in practice; the rule applies regardless.
- **Object form.** JSON with object keys sorted in byte order, separators `,` and `:`, no whitespace, `ensure_ascii` enabled.
- **Numbers.** Written as canonical number text (21.4) inside JSON strings, not as JSON numbers. This avoids differences in how parsers render floats.
- **Missing values.** Written as JSON `null`, never as an empty string.

The evidence content hash is SHA-256 over the canonical JSON of the 21.1 fields. The manifest row hash and the manifest hash are defined as in revision 3.7,
section 20.4, using these conventions.

### 21.6 Chain boundary and verification

**Which head belongs to a version.** Each data version records `chain_head_evidence_id` and `chain_head_hash` when it is created. These are the
evidence row with the highest `evidence_id` present at that moment, and its chain hash. The external checkpoint (21.3) records the same pair.

**Referenced evidence must lie within the boundary.** Every `*_evidence_id` in a version's manifest must be less than or equal to that version's
`chain_head_evidence_id`.

**Later appends do not invalidate earlier versions.** Evidence appended after the head is outside that version's boundary. Verification of the version checks:

1. the chain from the first evidence row up to `chain_head_evidence_id` recomputes to `chain_head_hash`;
2. that hash matches the external checkpoint for the version;
3. every referenced evidence row lies within the prefix and matches its content hash;
4. the manifest hash recomputes and matches the checkpoint.

Evidence appended later changes the chain beyond the head, not the prefix. So it does not affect a version's verification, provided the prefix is unchanged.
A change inside the prefix is detected by step 1 or step 2.

### 21.7 Owner decisions (all pending)

1. Acceptance of the provisional thresholds: 1% file disagreement rate and 500 comparable rows (section 16.0).
2. Acceptance of the provisional counting rule for ordinary coverage with integrity-withheld sessions (section 18.2).
3. The external protection regime: whether checkpoints are stored in one additional location or more, and whether digital signing or write-once storage is required,
   depending on the publishing and operational requirements (section 21.3).

### 21.8 Tests

Tests 66 to 71 remain. Test 69 is amended and tests 72 to 77 are added.

| # | Test | Required behaviour |
|---|---|---|
| 69 (amended) | Every protected field | Altering each of `open`, `high`, `low`, `close`, `prev_close`, `ttl_trd_qnty`, `deliv_qty_raw`, `deliv_pct_raw`, `delivery_status`, `series`, `isin`, and `source_row_sha256` changes `evidence_content_hash`; verification fails and names the row and field |
| 72 | Separate series and ISIN references | A bar whose series comes from a file row and whose ISIN comes from an enriched reference shows two references: the file row for series, the enrichment record for ISIN |
| 73 | Enrichment decision recorded | An enrichment record stores its `reference_evidence_id`, `enrichment_decision`, `decided_by`, `decided_at` and `rule_version` |
| 74 | Raw re-parse | Re-reading the retained original row bytes and parsing them reproduces every stored field; a mismatch fails verification |
| 75 | Decimal normalization | `1,129.80`, `1129.8` and `1.1298E3` parse and quantise to the same canonical text `1129.80` / `1129.80`, and the normalization flag is set only where quantisation changed the value |
| 76 | Chain boundary | Appending evidence after a version's head does not change that version's verification result |
| 77 | Checkpoint mismatch | Changing a row inside the chain prefix fails verification at the chain step and at the checkpoint step |

### 21.9 Still open before freeze

- Transitions with an unknown interval (revision 3.1).
- Open identity or series conflicts, and what they block (revision 3.1).
- The migration failure and recovery contract (revision 3.1).
- The owner decisions in 21.7.
