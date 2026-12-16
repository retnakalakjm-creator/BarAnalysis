# Calibration v2 addendum draft: review notes (15 December 2026)

Scope: review of the uploaded draft addendum and the 100-name workbook against the newest coverage audit
(audit_2026_bb6c29.json). Not a frozen protocol. No owner decision has been made here.

## Verified against the audit

| Claim in workbook | Result |
|---|---|
| 100 selected names, 100 unique ISINs | Accepted as stated; ISINs not independently verified against the official NSE file |
| 98 names complete (235 stored, 233 usable, zero unclean, 100% delivery, 100% index) | Verified exactly |
| DIACABS: 173 stored, 62 missing, 171 usable | Verified exactly; first stored 1 January, last stored 14 December, no unclean sessions |
| PGINVIT: no audit record | Verified: absent from the newest audit |
| Expected window end 14 December 2026, 235 expected sessions | Verified: 233 normal plus two specials (1 February and 8 November) |

## Corrections required

1. **Source label.** The workbook's Coverage Audit sheet cites `audit_2026(1).json`. The figures match
   `audit_2026_bb6c29.json`. Change the citation.
2. **PGINVIT is an InvIT unit, not an ordinary equity share.** The protocol's earlier scope language refers to ordinary
   equity. The addendum must state the instrument type explicitly, note that its prices, distributions and coverage behave
   differently, and record the owner's decision to keep it. Its ISIN and NSE classification must be verified against the
   official file. It has no coverage evidence yet, so its coverage is unknown, not zero.
3. **TATAMOTORS to TMPV, effective 24 October 2025.** The ISIN is unchanged. Any history before that date must be checked for a
   corporate-action break before it is used, because the protocol excludes observations spanning unadjusted breaks.
   The addendum should state whether T0 precedes that date.
4. **Calendar.** The 15 January 2026 holiday (CMTR72260) must appear in the owner's holidays table and in the engine's
   static list. The workbook is right to exclude it. The engine change is a separate core-engine task.

## Owner decisions still open (no evidence yet)

- **T0, T1, T2.** The 2026 store gives 233 normal sessions. Training, the 10-session embargo, validation and the 10-session
  outcome window all have to fit inside whatever history exists. The window used by the audit starts on 1 January 2026, so run
  coverage for December 2025 before choosing T0. A 2026-only window leaves little room for training.
- **DIACABS.** Its 62 missing sessions cannot yet be classed as no-trade or data gaps. Keep it with UNVERIFIED coverage, or replace it.
- **Survivorship statement.** The workbook's provisional answer (no delisted names found) needs owner confirmation.
- **ISIN verification.** The ISIN mapping comes from a third-party NSE-derived master. Reconcile it against the official NSE
  equity and InvIT reference files before freezing.
- **Subgroups.** Record pre-registered subgroups, or "none".

## Not done here

No engine change, no protocol freeze, no acceptance tests, no data acquisition.

## Addendum to this review: data-path findings (owner-verified, 16 December 2026)

- **DIACABS.** Not an NSE source-feed gap. The original NSE files show series EQ from 28 July to 3 August 2026 and series
  BE from 4 to 14 August 2026. The EQ filter on the legacy `app.py` ingestion path discarded the BE rows. Owner-confirmed: the database was populated through that path. The earlier 62-session "missing" count must be
  read as an ingestion limitation.
- **PGINVIT.** Present in the source feed under series `IV`. The same EQ filter on the legacy `app.py` path, shared by the upload and automatic download routes, discarded it. Owner-confirmed:
  the database was populated through that path. An ingestion limitation, not a source gap.
- **TMPV/TATAMOTORS.** The local `bars` table has no TATAMOTORS rows. TMPV has 257 post-demerger bars from 1 December 2025.
  No pre-/post-demerger splice exists in the stored window. Future pre-demerger history must not be concatenated without a
  separately verified corporate-action treatment.
- **Local holiday table.** The 2026-01-15 row is verified in the local `holidays` table (15 rows; none has a stored bar).

**Consequence for the freeze.** The series filter on the `app.py` ingestion path must be corrected, with series stored per bar, before the
100-instrument calibration dataset is frozen. No code or database change has been made.

## Full reconciliation of DIACABS and PGINVIT (owner-verified, 16 December 2026)

- **DIACABS: 62-date reconciliation complete.** All 62 missing database dates were checked against the original NSE daily
  Security-wise Price Volume files. DIACABS appears in every file under series BE: nine dates from 4 to 14 August and 53 dates
  from 17 August to 2 November 2026. The EQ-only filter on the `app.py` path discarded all 62. No source-feed gap exists among these dates.
  Consistent with the import path, not yet confirmed from the file: the 195 stored sessions imply a return to EQ from 3 November 2026. Checking that day's source file would confirm it directly.
- **PGINVIT: 257-session source coverage complete.** Every expected session from 1 December 2025 to 14 December 2026 appears
  in the source under series IV, with no series change. The EQ-only filter on the `app.py` path discarded all 257 records. The records exist in the source. Their OHLCV values and delivery fields are not yet validated for VSA use.
- **Status.** Both source-feed investigations are closed. The shared defect on that path is that it assumes every instrument has
  series EQ. The next engineering milestone is a series-aware ingestion and instrument-metadata design, with regression tests
  and a controlled re-import. The database and calibration dataset stay unchanged until that is tested.

## Owner-confirmed attribution (16 December 2026)

The owner's workflow populated the database through the legacy `app.py` path: run `app.py`, open the application, upload the
NSE bhavcopy files, which calls `ingest()`. `ingest()` applies `df[df[m["series"]].str.upper() == "EQ"]` before inserting
rows into `bars`. The following are therefore established:

| Finding | Status |
|---|---|
| DIACABS's 62 BE records discarded | Confirmed |
| PGINVIT's 257 IV records discarded | Confirmed |
| `app.py` populated the affected database records | Confirmed by the owner's workflow |
| DIACABS returned to EQ from 3 November 2026 | Consistent with the import path; confirm from that day's source file |

The DIACABS and PGINVIT source and ingestion investigations are closed. The next milestone is the series-aware ingestion
and instrument-metadata correction. The database and the Calibration v2 dataset stay unchanged until that correction and its
regression tests are ready.

