# Series-Aware Data Model and Migration Design, Revision 2

Status: **design revision 2, 16 December 2026. Not frozen.** Revision 1 is kept as `SERIES_AWARE_DATA_MODEL_DESIGN_rev1.md`.
No code has changed and the database is unchanged. The design is frozen only after the review of this revision, and before
the regression tests in section 10 are written.

## 0. Summary of changes from revision 1

| Review point | Revision 2 position |
|---|---|
| Primary key vs re-import matching | Key stays `(symbol, date)`. Re-import looks up by `(symbol, date)`, compares, inserts or reports a conflict. Nothing is overwritten (section 3). |
| Historical series not available to `load_bars()` | Every bar carries its own series and ISIN. Metrics and Layer 2 check compatibility per observation (section 4). |
| Provenance incomplete | Series, ISIN and instrument class each have their own provenance. An ingestion-run table records file name, SHA-256, timestamp and parser version (section 5). |
| Positional inserts in `app.py` | All inserts use named columns. The change ships with an upgraded-database test (section 6). |
| Owner decisions | Recorded (section 8). |
| Source field names | Mapping fixed from the supplied header (section 9). |

## 1. Problem (unchanged)

`bars` is keyed by `(symbol, date)` and holds no series or ISIN. `ingest()` keeps only EQ rows. The owner's workflow
therefore discarded DIACABS's 62 BE sessions and PGINVIT's 257 IV sessions. `load_context()` defaults the series to `"EQ"`.
Removing the filter without a series column would let BE and IV rows be analysed as EQ, and their delivery fields read as EQ.

## 2. Requirements (unchanged)

1. Each stored bar records the NSE series it was traded under.
2. Each instrument records its ISIN and instrument class.
3. A selected instrument keeps its history across series and ticker changes, linked by ISIN.
4. Delivery and baseline metrics follow the series and class of each observation, not of the symbol.
5. Nothing is backfilled silently. Each stored value records how it was established.
6. The migration is backed up, transactional, verified and reversible.

## 3. Keys and re-import conflict handling

### 3.1 Key

`bars` keeps `PRIMARY KEY (symbol, date)` for this migration. A separate `(symbol, date, series)` key would still be
rejected by SQLite whenever the same symbol and date already exist, so it would not express the intended rule. Changing the
key to `(isin, date)` is a later step, after the migration has been verified.

### 3.2 Re-import procedure

For each source record of a selected instrument, with key `(symbol, date)`:

1. **Look up** the existing row by `(symbol, date)`.
2. **No row:** insert it, with `series`, `isin`, provenance and the ingestion-run id.
3. **Row exists and is identical** on series, ISIN and all market values: record the source as corroborating. No write.
4. **Row exists and differs** on any field: write a row in `ingest_conflicts` holding both values and the sources. The existing
   row is not changed. The conflict is reviewed by the owner before any resolution.

Re-import never updates or deletes an existing `bars` row. This applies to the EQ-backfilled rows from step 4 of section 7 as well.

### 3.3 `ingest_conflicts` (new)

`conflict_id`, `symbol`, `date`, `field`, `existing_value`, `source_value`, `existing_run_id`, `source_run_id`,
`status` (`open`, `resolved_keep_existing`, `resolved_replace`), `resolved_by`, `resolved_at`. A conflict can be resolved only
by an explicit owner action recorded here.

## 4. Series on every historical bar

### 4.1 `load_bars()`

`load_bars()` returns, for every historical row, `series`, `isin`, `series_source` and the delivery policy derived from them
(section 4.3). Today `load_context()` returns one series for the requested date, and the daily baseline is built from prior rows
with `prior[(~prior["special"]) & (prior["clean"])].tail(N)`. That construction must become series-aware.

### 4.2 Compatibility of baseline observations

A baseline observation is **compatible** with the current session only if:

- its `series` equals the current session's series, or both belong to the same policy group (section 4.3), and
- its `isin` equals the current session's ISIN, or the ISIN link is established by `symbol_aliases` (section 5.4), and
- no series transition lies between the observation and the current session.

Incompatible observations are excluded from every baseline: volume, delivery, range, percentile and beta. The exclusion is
reported as `baseline_excluded_series_transition` with a count, never silently applied.

### 4.3 Delivery policy (versioned)

| Series | Instrument class | Delivery policy | Baseline group |
|---|---|---|---|
| EQ | ordinary_equity | `meaningful` | `EQ` |
| BE, BZ | ordinary_equity | `not_comparable` | `TFT` (trade-for-trade) |
| IV | invit_unit | `separate_baseline` | `IV` |
| other or NULL | any | `unverified` | none |

Raw delivery fields (`deliv_qty`, `deliv_pct`) are stored for every series and are never deleted or converted to zero. The policy
governs interpretation and comparison only.

### 4.4 Series transitions

A series transition for an ISIN is a break in the baseline, handled like a corporate-action break:

- every baseline (volume, delivery, range, percentile, beta) is reset for the next 20 usable sessions after the transition, and
  the reset is reported;
- no ratio or percentile is computed across the transition;
- the forward price path is not treated as invalid. Prices on both sides describe the same security, but liquidity and delivery
  regimes may differ, so outcome labels that span the transition carry a `series_transition_in_window` flag.

### 4.5 Layer 2 (state engine)

- A **candidate** open on the session before a transition cannot be evaluated across it. It is closed with status
  `SERIES_TRANSITION`, which is neither CONFIRMED nor FAILED, and it yields no label in calibration.
- A candidate **opened** after a transition uses only post-transition baselines. It is not opened until the 20-session reset
  has completed, so its volume and delivery context are compatible with its own baseline.
- Events are appended to the event log with the `series` and `isin` they were generated under. The event payload is not
  rewritten when history is re-read.
- Replays read series from `load_bars()`, so the same replay gives the same states whether or not a transition occurs
  inside the history.

This rule is a working proposal. The owner should confirm that `SERIES_TRANSITION` is the right closing status before the tests
are written (section 11).

## 5. Provenance

### 5.1 Three independent provenance fields

| Field | Records how the value was established |
|---|---|
| `series_source` | `source_file` (read from the file's SERIES column), `inferred_from_ingest_filter` (row came through the EQ-only path and is therefore EQ), or `unknown` |
| `isin_source` | `source_file` (ISIN present in the source row), `reference_effective_dated` (taken from an effective-dated security master for that date), `reference_snapshot` (taken from a non-effective-dated master, flagged), or `unknown` |
| `instrument_class_source` | `reference_circular` (an NSE circular or filing naming the class), `reference_master`, `inferred_from_series` (for example, IV implies InvIT, and is flagged as an inference), or `unknown` |

### 5.2 Backfill rule

A historical row may be backfilled as EQ only if its origin in the EQ-only application path is established. For this
migration, that means rows written by the `ingest()` path in the owner's workflow, and recorded as such in the ingestion-run
table (section 5.3). Rows whose origin is not established keep `series = NULL` and `series_source = 'unknown'`. A NULL series is
never read as EQ.

### 5.3 `ingest_runs` (new)

One row per file ingested: `run_id`, `file_name`, `file_sha256`, `file_bytes`, `trade_date_range`, `source_format`
(`sec_bhavdata_full`, `bhavcopy_zip`), `parser_version`, `ingest_path` (`upload`, `nse_download`, `migration_backfill`,
`migration_reimport`), `imported_at`, `row_count`, `rows_inserted`, `rows_matched`, `rows_conflicting`. Every `bars` row written
after the migration carries `run_id`. Rows written before it carry `run_id = NULL` and `series_source` as in section 5.2.

### 5.4 `symbol_aliases` and ISIN provenance

`symbol_aliases(isin, symbol, valid_from, valid_to, source)`. An ISIN taken from a source row is `isin_source = source_file`.
An ISIN taken from a reference for a symbol with no ISIN in its file is `reference_effective_dated` only when the reference is
effective-dated for that date. A snapshot reference is flagged. Example: TATAMOTORS to TMPV, ISIN INE155A01022, effective
24 October 2025, source CML70875. The alias is for traceability. It does not join pre-demerger and post-demerger prices into one
continuous series.

### 5.5 Instrument class

`instruments(isin, instrument_class, name, instrument_class_source, valid_from, valid_to)`. PGINVIT: `invit_unit`,
ISIN INE0GGX23010, source the NSE-originated filing identified by the owner. Class is never inferred from the symbol alone.

## 6. Application changes

- Every `INSERT INTO bars` in `app.py` and in the ingestion code uses named columns. The positional form
  `INSERT INTO bars VALUES (?,?,?,?,?,?,?,?,?,?)` is removed. Its ten-column assumption breaks when the schema gains columns.
- `ingest()` no longer applies the EQ-only filter. Each row is written with its series, ISIN and provenance, and an
  `ingest_runs` row is written per file.
- `load_context()` no longer defaults the series. The series comes from the bar.
- The delivery and Layer 2 code paths read the policy from section 4.3 and the series from section 4.1.

## 7. Migration

Stop all application writes before the backup. Each step is verified before the next. Every step runs inside an explicit
transaction, and the schema version is recorded.

1. **Stop writes and back up.** Use SQLite's online backup API to a dated file, not a plain file copy. Record the backup's
   SHA-256 and the row counts of every table.
2. **Schema version.** Add a `schema_version` table. The current version is 1. The migration moves it to 2 only after all steps
   pass.
3. **Add columns and tables** (`series`, `isin`, `series_source`, `isin_source`, `run_id`; `ingest_runs`, `ingest_conflicts`,
   `instruments`, `symbol_aliases`, `series_transitions`). Existing rows get NULL.
4. **Backfill with provenance.** Rows whose origin is established as the EQ-only path (section 5.2) get `series = 'EQ'`,
   `series_source = 'inferred_from_ingest_filter'`, and a backfill `run_id`. All other rows stay NULL.
5. **Re-import selected instruments** (decision 3, section 8): read the owner's original files for the 100 selected ISINs, all
   series, through the conflict procedure in section 3.2. Record every run.
6. **Populate reference tables** from effective-dated NSE references, each ISIN reconciled before it is used.
7. **Integrity checks.** `PRAGMA integrity_check` returns `ok`. Foreign references resolve. Row counts per symbol match the
   backup for every unselected symbol, which must be unchanged.
8. **Reconcile.** Per selected instrument: session count, first and last date, series sequence, and missing sessions against
   the expected calendar and the source files. Conflicts are listed, not resolved. Coverage audit re-run.
9. **Retire the old assumption** only after steps 1 to 8 pass. The `"EQ"` default in `load_context()` is removed by section 6.
   The EQ-only filter in `ingest()` is removed with the parser change.

Rollback: restore the backup from step 1 and reset `schema_version`. No column or row is dropped by the migration. Existing
rows for unselected symbols are never modified.

## 8. Owner decisions (recorded)

1. **BE/BZ delivery: `not_comparable`** against the ordinary EQ baseline. Raw delivery fields are kept. Before the policy is
   finalised, the DIACABS source rows must be inspected for `DELIV_QTY`, `DELIV_PER`, `TTL_TRD_QNTY`, and whether `DELIV_PER`
   agrees with `DELIV_QTY / TTL_TRD_QNTY`. The sample validates field quality and observed behaviour. The settlement rules
   establish the interpretation.
2. **PGINVIT retained as `invit_unit`, series IV, separate baseline group.** Its calibration results are reported separately
   from the ordinary-equity aggregate and remain descriptive, because the sample holds one InvIT.
3. **Re-import scope: the 100 selected instruments**, full available source history, all series. Unrelated symbols are preserved.
   The parser is series-aware for every instrument, so future uploads are not limited to the 100.
4. **Source field mapping** (section 9).

## 9. sec_bhavdata_full field mapping

| Bar field | Source column | Note |
|---|---|---|
| symbol | SYMBOL | |
| series | SERIES | Preserved exactly as supplied. Not restricted to EQ. |
| date | DATE1 | Format DD-MMM-YYYY, for example 14-Aug-2026 |
| prev_close | PREV_CLOSE | |
| open | OPEN_PRICE | |
| high | HIGH_PRICE | |
| low | LOW_PRICE | |
| close | CLOSE_PRICE | The bar's close. Not LAST_PRICE or AVG_PRICE. |
| volume | TTL_TRD_QNTY | |
| deliv_qty | DELIV_QTY | Raw, stored for every series |
| deliv_pct | DELIV_PER | Raw, stored for every series |
| (not in file) | none | ISIN and instrument class come from an effective-dated reference (section 5) |

Other columns in the file (LAST_PRICE, AVG_PRICE, TURNOVER_LACS, NO_OF_TRADES) are retained only if the existing schema needs
them. They are not part of this design's bar model.

## 10. Regression tests (required before implementation, written against synthetic data first)

Each test must fail against the current code before the change, then pass after it.

| # | Test | Required behaviour |
|---|---|---|
| 1 | Series preserved | EQ, BE and IV bars on the same day are stored with their own series |
| 2 | Re-import conflict | Same symbol and date with a different series or close: conflict recorded, existing row unchanged |
| 3 | Re-import identical | Same symbol, date and values: corroborated, no write |
| 4 | Transition handled | EQ to BE mid-window: baselines reset for 20 sessions, `baseline_excluded_series_transition` reported, no ratio spans the change |
| 5 | Delivery policy | EQ `meaningful`; BE/BZ `not_comparable`; IV `separate_baseline`; NULL or unknown `unverified`. No path defaults to EQ |
| 6 | Context default removed | `load_context()` and `load_bars()` on a BE bar report BE |
| 7 | Upgraded database | A version-1 database opens, migrates to version 2, and named-column inserts succeed. Tested on an upgraded copy, not a fresh database |
| 8 | Migration counts | Row counts per unselected symbol are unchanged; backfilled rows carry `inferred_from_ingest_filter` and a run id |
| 9 | Provenance independence | Series and ISIN each carry their own source field, which can differ (for example, series from file, ISIN from reference) |
| 10 | Idempotence | Running the migration twice changes nothing on the second run |
| 11 | Alias | TATAMOTORS and TMPV rows with one ISIN resolve to one instrument; their price histories are not joined |
| 12 | Instrument class | PGINVIT resolves to `invit_unit`, never `ordinary_equity` |
| 13 | Ingestion path | `ingest()` admits EQ, BE and IV rows and writes an `ingest_runs` row |
| 14 | Daily metrics across transition | Daily volume, delivery and range ratios exclude pre-transition observations |
| 15 | Weekly metrics across transition | Weekly baseline and week-level delivery ratios respect the same exclusion |
| 16 | Layer 2 replay across transition | A candidate open at a transition closes as `SERIES_TRANSITION`, yields no label, and an event opened after the reset uses only post-transition baselines |
| 17 | Event history stability | Event payloads keep the series they were generated under when history is replayed |
| 18 | Integrity check | Migration fails and rolls back when `integrity_check` is not `ok` |

## 11. Questions the owner should answer before the tests are written

1. Is `SERIES_TRANSITION` the right status for a candidate closed by a transition, and should such candidates be excluded from
   calibration outcome statistics entirely?
2. Is a 20-session baseline reset right for a series transition, or should the reset length follow the corporate-action rule?
3. For the DIACABS rows, may the source rows be shared so that the delivery-field check in decision 1 can be run?

## 12. Sequence

1. Review and accept revision 2, with the answers to section 11.
2. Freeze the design.
3. Inspect the source CSV headers and delivery samples (DIACABS BE rows; a sample of EQ rows for comparison).
4. Write the tests in section 10 against synthetic data and confirm they fail against the current code.
5. Implement the schema, the named-column inserts, the parser, `load_bars()` and the policy.
6. Dry-run the migration on a copy of `vsa.db` taken with the backup API.
7. Review conflicts; verify counts, coverage, transitions and checksums.
8. Migrate the real database only after the dry run passes.
9. Re-run the coverage audit before rebuilding Calibration v2.

The database and the Calibration v2 dataset stay unchanged until step 8 is complete and reconciled.
