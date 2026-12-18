# BarAnalysis Operational Design, Revision 3.11 (Focused, EQ-Only Primary Scope)

Status: **for review. Not authorised for the real database.** Supersedes revision 3.10 where they differ.
Scope: first milestone. Changes the primary analysis scope from "all observed series" to "EQ primary, with recorded interruptions".

## 1. Scope

- The primary analysis history contains **EQ rows only**.
- Non-EQ observations are not written to the primary bars table. They are used only to record **interruptions**, and the original source files are retained.
- PGINVIT and other IV or non-equity instruments remain outside this scope. IV support is a separate future decision.
- A stock's Market Story **pauses** while it trades under another series. The pause is shown, not hidden or bridged.

## 2. Interruptions

An **interruption** is recorded only when a source file establishes that the security traded under a non-EQ series on the session in question.

`series_interruptions` (new):

| Column | Meaning |
|---|---|
| `symbol` | Instrument symbol (identity is symbol-level; see section 9) |
| `observed_series` | Non-EQ series observed in the source (for example BE) |
| `first_non_eq_session` | First session the source shows under the non-EQ series |
| `last_eq_before` | Last EQ session before the interruption, if stored |
| `first_eq_after` | First EQ session after the interruption, NULL while open |
| `cause` | `observed_non_eq_series:<series>` |
| `source_run_id` | The ingest run that showed the observation |
| `status` | `open` (no EQ resumption yet) or `closed` |

An interruption is **not** a holiday, a suspension, or missing data. The story reports only what the source shows.

### 2.1 Interruption versus missing data

| Observation | Classification |
|---|---|
| Source shows a non-EQ series for the session | Interruption (`observed_non_eq_series:<series>`) |
| No EQ row, and no non-EQ row, for an expected session | **Unexplained gap.** Cause unknown. Could be a source gap, suspension, no-trade session or identity issue. |
| No EQ row, but a non-EQ row exists | Interruption, and the cause is still the observed series. |

An absent EQ row alone never creates an interruption. Unexplained gaps withhold every dependent output, as they do now.

## 3. Baselines after interruption

- Pre-interruption EQ history is kept for context only.
- Comparable baselines **restart when EQ resumes** (`first_eq_after`). No baseline, ratio or percentile may span an interruption.
- Before comparing a metric in the new period, that metric's normal amount of valid post-return history must be present:
  - daily ratios: 20 clean EQ sessions after resumption;
  - weekly ratios: 20 complete EQ weeks after resumption;
  - 250-session percentiles: the existing coverage rule, within post-return history;
  - beta: the existing minimum of 20 valid pairs, within post-return history.
- Until then, the metric is withheld with the reason `post_interruption_history_insufficient`.

## 4. Lifecycle

- A candidate whose tracking spans an interruption receives the terminal status **`INTERRUPTED`**. It keeps its earlier history, and it has **no confirmed or failed outcome**, because the unseen non-EQ trading is not evidence.
- No candidate opens while an interruption is open.
- Replay applies an interruption only when the observation that established it is on or before the replay's `as_of` date (implemented in revision 3.11; section 8).

## 5. Unknown series

- Rows whose series is unknown **remain unknown**. Their series is not inferred.
- A NULL series is **not** treated as EQ. Such rows are excluded from the EQ primary analysis until their provenance is established.

### 5.1 Provenance evidence (checked on the working copy)

- The legacy database contains **88 ETF-like symbols (3,943 rows)**, for example `BANKBEES`, `AUTOBEES` and `BANKBETF`. The legacy import path excludes ETF-like names by its `is_equity` rule.
- Those rows therefore did not all come through that path, or the rule was not applied uniformly. The legacy rows cannot be shown to share one origin.
- **Decision:** no bulk EQ backfill. Rows are backfilled only with per-row evidence, labelled `inferred_from_ingest_filter` or `source_file`. Other rows stay unknown.

## 6. Same-day alternate series records

- Where one symbol has more than one series record on one session (the IIFL 16 September 2026 case, with EQ and T0), the EQ record is the **primary** bar.
- The other record is preserved as a **same-day alternate observation** in a separate table. It is not merged into the bar.
- The session is **under review**. Dependent outputs for that symbol and session are withheld until the primary series is decided, from the source and the intended analysis. Revising the key is a separate decision.

`same_day_alternate_observations` (new): `symbol`, `date`, `series`, `source_run_id`, raw values and tokens, `status` (`under_review`).

## 7. Application path

- The migrated database must be written **only** by the milestone ingestion module.
- The legacy `app.py` ingest must not run against either the migrated or the unmigrated database until it is replaced or verified:
  - on the unmigrated database it overwrites stored values (`ON CONFLICT ... DO UPDATE`);
  - on the migrated database a positional insert should fail, which must be tested rather than assumed.
- The operational workflow will state which ingestion path is used, and the test set includes a check that the legacy path cannot write to a migrated database.

## 8. As-of rule (implemented)

- Interruptions and series boundaries are applied to a replay only when they are known by its `as_of`, meaning the observation that revealed them is on or before `as_of`.
- Tests: a boundary revealed after `as_of` does not change an earlier replay; a boundary revealed before `as_of` applies.
- Limit: the as-of rule uses data dates. Ingestion-time look-ahead, where a series value is filled after the fact, is not yet covered. Recording an import timestamp per source row would close that gap; it is listed as an open item.

## 9. Identity and instrument class

- `series == "EQ"` is a useful filter. It is **not** proof of instrument class or of a complete security identity.
- Identity is symbol-level in this milestone. Ticker changes and the ISIN link are not verified. The limit is surfaced in any story where it matters.
- Instrument class is not inferred from the series field.

## 10. Rules versions

- Stored `state_events_v3` and `outcome_ledger_v2` rows carry rules version **3e**.
- Replays under the current rules carry **3g**.
- The two are kept separate. Replayed history is not treated as equivalent to stored history until a comparison has been reviewed.
- Stories and reports state the rules version that produced them.

## 11. DIACABS acceptance (replaces revision 3.10, section 8)

| Check | Expected result |
|---|---|
| 3 August 2026 | EQ row present in the primary bars |
| 4 August 2026 | Source shows BE. Interruption recorded: `observed_non_eq_series:BE`, `first_non_eq_session` 4 Aug, `last_eq_before` 3 Aug |
| 4 Aug to 2 Nov 2026 | The 62 BE sessions are **not** in the primary bars. They are recognised as the interruption. |
| Interruption status | `open` until 3 November |
| 3 November 2026 | EQ row present. Interruption closed: `first_eq_after` 3 Nov |
| Baselines across the interruption | None. No daily ratio, weekly ratio, percentile or beta spans 3 Aug to 3 Nov. |
| Post-resumption baseline | The first daily ratio that can be computed is for **3 Dec 2026** (section 13.2). Its baseline is the 20 normal EQ sessions 3 Nov to 2 Dec 2026, inclusive of the resumption session. |
| Story | Shows the interruption, its observed series, and the resumption. Does not describe it as a holiday. |
| Lifecycle | Any candidate spanning 4 Aug to 2 Nov carries `INTERRUPTED`, with no outcome. |
| 11 September 2026 | DIACABS has no EQ row that day (BE), so the Delivery quarantine does not apply to DIACABS. The quarantine still applies to every affected EQ observation that day. |
| Limits | Identity is symbol-level. The 3 Nov EQ resumption is established from the source file, not from a circular. |

## 12. Open decisions and tests

Owner decisions:
1. Accept EQ-only as the primary scope, including the pause in Market Stories.
2. Accept the rule that an absent EQ row alone is an unexplained gap, not an interruption.
3. Decide the IIFL primary series, or a revised key, after reviewing the source and intended analysis.
4. Decide how the legacy `app.py` ingest path is retired or constrained.

Tests to add before the dry run is repeated:
- interruption recorded from a non-EQ observation, and not from an absent EQ row;
- BE rows not written to the primary bars table;
- baseline restarts after `first_eq_after`, with the first eligible date computed;
- candidate spanning an interruption gets `INTERRUPTED`, with no outcome;
- no candidate opens during an open interruption;
- same-day alternate observation preserved, not merged, and the session withheld;
- legacy ingest path cannot write to a migrated database (tested, not assumed);
- as-of rule for interruptions (already implemented).

Not done: no real-database change, no migration, no repository change beyond the outputs listed.

## 13. Clarifications before acceptance (rev 3.11 amendments)

These rules take precedence over earlier wording in this document.

### 13.1 Simultaneous series on one session

- A non-EQ row creates an interruption **only when the security has no eligible EQ row for that session.**
- If both an EQ row and a non-EQ row exist for the same session, the **EQ row is the proposed primary observation**. The non-EQ row is preserved as a same-day alternate observation (section 6).
- The session is then **under review**, and the agreed under-review treatment applies: dependent outputs are withheld until the primary series is decided.
- A session therefore cannot be both an EQ bar and an interrupted session. IIFL on 16 September 2026 is an EQ bar under review, not an interruption.

### 13.2 Baseline counting boundary

- A baseline is the **normal sessions immediately before the measured session**, as the engine defines it (`prior = df.iloc[:idx]`, then the clean rows, then the last N).
- The **resumption session counts** as the first valid post-return session. Post-return history starts on `first_eq_after`, inclusive.
- DIACABS: the 20 normal EQ sessions from 3 Nov 2026 inclusive end on **2 Dec 2026**. The first measured session whose 20-session baseline lies entirely after resumption is therefore **3 Dec 2026**.
- Under this rule 2 Dec 2026 is withheld, because its baseline includes sessions from before 3 November. The earliest comparable daily ratio is 3 Dec 2026, not 2 Dec and not 4 Dec.
- The same boundary applies to every metric that uses a count of prior sessions (weekly windows, 250-session coverage and beta pairs are counted from `first_eq_after` in the same way).

### 13.3 Gate implementation status

- The daily gate in the milestone module now follows the engine convention. The measured session must be a clean bar, and the baseline is the N normal sessions before it.
- Three milestone tests were written against the earlier "window ends on the measured session" convention and were corrected to the engine convention. Each keeps its original check.
- These gate tests pass (29 milestone unit tests). The interruption table, EQ-only ingestion and baseline restart are still future work.

### 13.4 Tests still to implement

- DIACABS: first comparable daily ratio on 3 Dec 2026; 2 Dec withheld with a reason naming the interruption.
- Simultaneous series: IIFL 16 Sep 2026 records an EQ primary, an alternate observation, and no interruption.
- Interruption from an observed non-EQ row only; an absent EQ row alone is an unexplained gap.
- BE rows absent from the primary bars table.
- Candidate spanning an interruption is `INTERRUPTED` with no outcome; no candidate opens during an open interruption.
- Legacy ingest path cannot write to a migrated database (tested, not assumed).

Status: design candidate. Not implemented as an EQ-only pipeline. Not authorised for the real database.

### 13.5 Gate boundary and the 3 December condition (working-copy evidence)

- The daily gate checks the **measured session's series** (must be known) and requires every baseline session to share it. A transition that begins
  **on** the measured session is inside the check. Tests: old-series baseline withheld on the first new-series session; resumption session withheld when
  the baseline is the other series; same-series control allowed; unknown measured series withheld.
- DIACABS 3 December 2026, working copy: the 20 baseline sessions (3 Nov to 2 Dec) are all present and clean, but only **3 November** has a known series
  (EQ, from the source file). The other 19 sessions are legacy rows with unknown series. The gate therefore withholds 3 December. The first comparable
  Daily ratio is **conditional** on source evidence for 4 Nov to 2 Dec EQ sessions (source files, or per-row provenance). It is not yet established.
- `acceptance_dec3.py` verifies each condition separately and exits non-zero until the series evidence exists.
- Test set status: 84 tests pass from a clean copy of the outputs folder (milestone, gap, rev-3, gate-boundary, lifecycle replay, milestone 4, state engine,
  calibration). The DIACABS acceptance (synthetic subset, pre-EQ-only scope) passes, exit 0. The interruption table, EQ-only ingestion and post-return baseline
  restart are still future work.
- Commit note: the commit reviewed earlier did not contain the corrected test files. The reviewable files are in `outputs/milestone1/`:
  `milestone1.py`, `test_milestone1.py`, `test_milestone1_gaps.py`, `test_milestone1_rev3.py`, `test_gate_boundary.py`, `test_lifecycle_replay.py`,
  `acceptance_diacabs.py`, `acceptance_dec3.py`, `validate_working.py`; plus `state_engine.py` and `metrics_v2.py` in `outputs/`.

### 13.6 Session type, primary-scope and Delivery rules (rev 3.11, structured gate)

**A. Session type.** The measured bar must be the engine's `normal` session. Every bar used in the ordinary baseline must be `normal`. A special or unresolved
bar that is not used in the baseline (for example 8 Nov 2026, Muhurat, inside the 3 Nov to 2 Dec span) is **kept visible as an observation** and does not withhold
the ordinary ratio. A non-normal measured session withholds the ordinary ratio with reason "measured session is <type>, not an ordinary session".

**B. EQ primary scope (future, with the EQ-only implementation).** The measured bar and every baseline bar must be EQ. Same-series matching alone is not
enough: an entirely BE window would otherwise pass. The gate supports `require_series`; the EQ-only pipeline will set it. Until then the parameter defaults to
no enforcement, and a test documents the current behaviour.

**C. Delivery, independent of OHLCV.** The gate returns separate verdicts. Price/volume withholds for session type, missing, unclean, unknown-series,
transition and series, volume or price conflicts. Delivery withholds additionally for:
- the measured pair not `ok` (placeholder, partial, invalid);
- any active Delivery quarantine in the window or measured session, and any Delivery-field conflict there. These are **integrity** problems: any such session
  withholds the Delivery result with reason `delivery integrity withheld`;
- ordinary Delivery unavailability under the **16-of-20 rule**, computed only when no integrity problem is open in the window. If a Delivery session in
  the window is quarantined or in conflict, the ratio is withheld with reason `delivery integrity withheld` and ordinary coverage is **not computed**. It
  is calculated only after the quarantine is resolved or the session leaves the window. The integrity reason never reduces the ordinary threshold.

The coverage rule that governs ordinary Delivery is therefore the 16-of-20 rule over non-integrity sessions. Integrity problems are a separate reason and
never change the price or volume result.

Tests (test_gate_c.py, 9 tests, each checks the reason): clean but non-normal measured session; non-normal bar in span visible and unused; non-normal measured bar
withheld; all-BE window withheld under EQ scope; same-series allowed when no scope is set; placeholder measured Delivery; invalid measured Delivery; prior session
under quarantine; 16-of-20 boundary (15 usable withheld, 16 allowed).

### 13.7 Delivery dependencies, fail-closed validity, later conflicts and display (rev 3.11, gate v4)

**Dependencies, explicit.** The Delivery verdict depends on: a normal measured and baseline session, known compatible series, valid positive traded volume,
no series or volume conflict, no transition, complete baseline bars, a valid measured Delivery pair, and no open integrity problem. It does **not** depend on
the OHLC `clean` flag, because the Delivery ratio uses Delivery quantity and traded quantity. A price-only defect therefore never withholds Delivery, and a
Delivery-only defect never withholds price or volume. A volume or series conflict withholds both.

**Explicit baseline session type.** Each selected baseline bar's engine `session_type` is checked, not only the measured bar's. A baseline bar classified
non-normal withholds both verdicts, with reason "baseline bar <date> classified <type> by engine".

**Fail closed.** Delivery is usable only with status `ok` and a finite, non-negative quantity and percentage, percentage no greater than 100, a positive
traded quantity, and quantity not above traded quantity. Any other status is unrecognised; an `ok` status with failing values is invalid. Neither is shown.

**Later delivery disagreement.** The importer compares `deliv_qty` and `deliv_pct` independently. A later placeholder or invalid value never erases a stored
numeric value: it is recorded as a conflict and the earlier value is kept for review. A later Delivery-status disagreement is also a conflict. Display is
withheld while the conflict is open, with the reader wording "Delivery is under review: source records disagree."

**Display versus rolling use.** Showing one valid Delivery observation is decided by `delivery_visible`, which ignores OHLC validity. Using Delivery in a rolling
ratio is decided by `gate_daily`, which applies the baseline and coverage rules. The two decisions are separate.

**Tests (test_gate_v4.py).** Baseline bar classified non-normal by the engine; OHLC defect withholds price only; volume conflict and series conflict withhold both;
numeric followed by placeholder keeps the values and withholds display; changed quantity with unchanged percentage is a conflict and withholds; unrecognised status
withheld; `ok` with negative or non-finite fields withheld; display available while rolling follows the gate.

### 13.8 Targeted fixes and the EQ-only flow (rev 3.11)

- **Missing measured bar.** The early return now sets both reason lists before returning, so a withheld verdict always carries its reason. Tested.
- **Delivery percentage consistency.** The importer and validator apply the engine's `DELIVERY_PCT_TOLERANCE` (0.05 pp). The boundary is inclusive: a difference of exactly 0.05 pp is accepted; above it, the observation is `pct_mismatch`. Both source values are preserved; neither field is assumed wrong. A mismatched session in the window is an integrity problem, so the rolling ratio is withheld with the integrity reason. Independently valid price and volume remain available. The 11 September date-wide quarantine is separate and is not cleared by the row-level check.
- **Display versus rolling.** A valid individual Delivery observation displays, while `gate_daily` independently withholds the rolling verdict when baseline history is insufficient (10 of 16 usable). Tested.
- **Changed quantity.** A changed delivered quantity that no longer reconciles with the unchanged percentage is recorded as a Delivery-field conflict, and may also record a Delivery-status disagreement. No price or volume field is involved.
- **Quarantine rule.** Adopted for the working gate: an integrity problem withholds the Delivery ratio, and ordinary coverage is not calculated.

**EQ-only flow acceptance (`acceptance_eq_flow.py`).** Written as an executable specification. Currently 0 of 7 steps pass, because the interruption table, EQ-only ingestion default, interrupted lifecycle status and baseline restart are future work. The flow is the next milestone and will not be claimed as passed until it does.
