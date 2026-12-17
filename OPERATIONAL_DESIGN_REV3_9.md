# BarAnalysis Operational Design, Revision 3.9 (First Milestone)

Status: **for review; not yet authorised for implementation.**
Scope: the first milestone only. Its goal is trustworthy Daily and Weekly market stories, and it does not build evidence infrastructure for its own sake.

## 1. Scope

In scope:

1. Series-aware ingestion. Each imported bar keeps the NSE series it was traded under.
2. Identity and provenance for each bar's ISIN, with enough source information to explain how it was established.
3. Delivery handling: missing values, source placeholders, and a quarantine for known inconsistent source data.
4. Recording conflicts without silently choosing a disputed value.
5. Metrics that do not compare incompatible periods across a series transition.
6. A copy-based migration with recovery by restoring an untouched backup.
7. Acceptance on DIACABS.

Out of scope for this milestone (deferred, section 6): hash chains and manifests, external signing, the per-field correction and activation machinery,
and automated file-integrity thresholds.

## 2. Agreed decisions

### 2.1 Series

- The importer stores every series it reads. It does not filter to EQ.
- The series on each bar is the series the source file reports for that session.

### 2.2 Series transitions with uncertain boundaries

- A transition is bounded by two verified observations: the **last verified observation on the old series** and the **first verified observation on the new series**.
- If sessions with no stored bar lie between those observations, the transition is recorded as an **uncertainty interval** from the last old-series
  observation to the first new-series observation. The exact effective date is not invented.
- Verified bars are preserved as they are. Nothing is interpolated.
- No Daily or Weekly ratio, baseline or percentile is computed across an uncertainty interval. Each side is kept as a separate period.

### 2.3 Identity and conflicts

- The ISIN is stored with a label saying how it was established: from the source file, or from a reference. The label is required.
- A conflict between a stored value and a newly read value (series, ISIN or a market field) is recorded with both values and their sources.
- The existing value is retained. Neither value is silently overwritten. Resolution is an explicit owner action.
- Any conclusion that depends on an unresolved conflict is withheld. A story states the conflict when it affects the interpretation.

### 2.4 Delivery

- A source placeholder (`-`) is stored as **missing**, never as zero. The raw token is kept for audit.
- BE and BZ sessions carry placeholders in the sample reviewed (all 15,236 BE rows and all 1,956 BZ rows of the 64-file sample). Their Delivery is
  missing. This is a recorded observation for the sample, not a proof that every file always omits it.
- The known 11 September 2026 file is **quarantined for Delivery only**: its Delivery observations are withheld pending reconciliation against an NSE
  original. Its price and volume remain available where they are independently valid.
- The 1% file-level rate and 500-row minimum are **not adopted as general automated rules** in this milestone. They remain provisional proposals.
  The quarantine above is a specific, named exception, not a generic rule. The per-row difference is stored for later review.

### 2.5 Ratios and transitions

- A Daily ratio needs the required clean sessions on the same series, with no uncertainty interval inside its window. Otherwise it is withheld.
- The transition week is labelled as a mixed-series week. Its weekly ratios are withheld. It is not used as an ordinary baseline week.
- Where a transition falls on the first trading session of a week, the week holds only the new series. It is labelled by its actual composition, not as mixed.

### 2.6 Lifecycle

- A candidate whose evaluation crosses an unresolved transition has no confirmed or failed outcome. It is shown as interrupted, with its history
  visible.
- The lifecycle rules remain descriptive. No probability is attached to them.

### 2.7 How missing or withheld data appears to a reader

Stories and reports use fixed wording, so that a missing value is never implied to be a neutral one:

| Situation | Reader wording |
|---|---|
| Delivery not reported by source | "Delivery is not reported for this series." |
| Delivery quarantined | "Delivery data is unavailable for this session pending reconciliation." |
| Series transition | "Series changed from EQ to BE. Last EQ session 3 Aug 2026; first BE session 4 Aug 2026." |
| Uncertain transition | "Series change between 14 Aug and 17 Aug 2026 could not be pinned to a session. Comparisons across it are not shown." |
| Identity conflict | "Source records disagree on this instrument's identity. The stored value is shown; the conflict is under review." |
| Interrupted candidate | "Tracking of this level was interrupted by a series change on 4 Aug 2026 and no outcome is recorded." |

No story may present a Delivery conclusion where the Delivery data is missing, quarantined or not reported.

## 3. Data model (minimal)

- `bars`: existing columns, plus `series`, `isin`, `isin_source`, `delivery_status` (`ok`, `placeholder`, `quarantined`), and `run_id`.
- `series_transitions`: `isin`, `from_series`, `to_series`, `last_old_session`, `first_new_session`, `missing_sessions_between`, `status`
  (`exact`, `uncertain`), `source_run_id`.
- `conflicts`: `symbol`, `date`, `field`, `stored_value`, `new_value`, `sources`, `status` (`open`, `resolved`), `resolution_note`.
- `ingest_runs`: `run_id`, `file_name`, `file_sha256`, `imported_at`, `row_count`, `parser_version`.
- `quarantine`: `run_id`, `field_group`, `reason`, `reviewer_note`. The 11 September 2026 Delivery quarantine is the first entry.

This is the whole first-milestone data model. Row-level evidence IDs, per-field pointers and manifests are deferred.

## 4. Migration and recovery

1. Stop application writes.
2. Take an online SQLite backup of `vsa.db` using the backup API.
3. Compute and record the backup's SHA-256 and the row count of each table.
4. Leave the backup untouched. It is the recovery point.
5. Copy the backup to a **working copy**. All migration and testing happen on the working copy only.
6. Run the migration on the working copy, then run the checks in section 5.
7. If any step or check fails, discard the working copy and restore a fresh copy from the backup. Do not attempt a repair on the failed copy.
8. The real database is changed only after a separate review decision (section 5, step 6 of the sequence).

The migration keeps all existing rows for unselected instruments unchanged. It adds columns and tables and backfills only the values the existing rules can
establish. Rows whose origin is unclear keep NULL series.

## 5. Checks on the working copy

- Focused regression tests (section 7).
- `PRAGMA integrity_check` returns `ok`.
- Row counts per symbol match the backup for every unselected symbol.
- Reconciliation of the selected instruments against the supplied source files: session counts, series sequence and the 3 August to 3 November 2026
  DIACABS window.
- A short report listing every conflict, quarantine and uncertainty interval, for review.

## 6. Deferred (not part of milestone 1)

- Hash chains, manifest hashing, evidence IDs for every field group, and canonical serialization rules.
- External checkpoints and digital signing or write-once storage.
- Per-field correction, staging and activation machinery, and version pointers.
- Automated file-integrity thresholds (1% rate, 500-row minimum) as general rules.
- Product-specific validation for filtered extracts or other products.

These may be revisited once the first milestone is accepted and real correction needs are known. Until then, a correction is handled by a
replacement backup and a documented manual decision.

## 7. Narrowed test set

Earlier revisions specified 77 tests. Only the following are prerequisites for milestone 1. The others remain as reference for later milestones.

| # | Test | Required behaviour |
|---|---|---|
| 1 | Series preserved | EQ, BE and IV bars on one day keep their own series |
| 2 | No EQ-only filter | A BE session is stored, not discarded |
| 3 | Uncertain transition | A series change with missing sessions between observations records an uncertainty interval; no exact date is invented |
| 4 | Exact transition | A series change with no gap is recorded as exact |
| 5 | No cross-transition ratio | A Daily ratio whose window spans an uncertainty interval or transition is withheld |
| 6 | Transition week | The week containing a transition is labelled by its composition and excluded from ordinary baselines |
| 7 | Series conflict | A stored series that differs from a newly read one is recorded in `conflicts`; the stored value is kept |
| 8 | Delivery-only conflict | A conflict in a Delivery field alone does not change price or volume |
| 9 | Placeholder is missing | A `-` is stored as missing, never zero, and the raw token is kept |
| 10 | 11 September quarantine | Delivery for that session is quarantined; its price and volume remain available |
| 11 | Lifecycle across transition | A candidate whose evaluation crosses an unresolved transition has no confirmed or failed outcome, and its history stays visible |
| 12 | Failed migration on copy | A failed migration on a working copy is discarded; the backup is unchanged; a fresh copy restores cleanly |
| 13 | DIACABS acceptance | The checks in section 8 pass on the working copy |

## 8. Acceptance: DIACABS

| Check | Expected result |
|---|---|
| 3 August 2026 | Observed as EQ |
| 4 August transition | EQ to BE, from the supplied source observations; exact, since no session is missing between 3 and 4 August |
| BE history | All 62 BE sessions, 4 August to 2 November 2026, retained |
| BE Delivery | Placeholders shown as missing; never zero |
| 2 and 3 November transition | BE on 2 November, EQ on 3 November, from the supplied files; exact |
| Circular status | Shown as observed in source files. No circular-based confirmation is claimed. |
| Daily ratios | None compares a period across either transition |
| Weekly metrics | Transition weeks labelled and excluded from ordinary baselines |
| 11 September Delivery | Quarantined |
| 11 September price and volume | Available |

The acceptance report states what was checked and any limitation. It does not imply circular confirmation where only daily source observations exist.

## 9. Sequence

1. Review this revision and agree its scope and acceptance criteria.
2. Explicit authorisation to implement.
3. Implement the first-milestone rules and the narrowed tests, test-first, against a working copy.
4. Run the migration on a working copy and the checks in section 5.
5. Complete DIACABS acceptance on the working copy.
6. Review the working-copy result: backup readiness, counts, DIACABS, impact on other instruments, and stability of the metrics.
7. Only then a separate decision on the real database.
8. Return to Daily and Weekly stories. Story generation takes numbers from the engine only. Narrative explains the numbers and keeps stated uncertainty. It does not
   invent a Delivery conclusion or present a provisional lifecycle label as a proven reversal.

Calibration v2 and the real database remain unchanged until step 7 is complete.

## 10. Relationship to earlier revisions

Revisions 1 to 3.8 of `SERIES_AWARE_DATA_MODEL_DESIGN.md` remain as reference. Where they conflict with this document, this document governs the first
milestone. The earlier provenance, manifest, hash-chain and correction contracts are not required for milestone 1 and are deferred as described in section 6.
